"""结构化抽取的字段校验与服务层测试。"""

import json

import pytest
from pydantic import ValidationError
from sqlalchemy.orm import sessionmaker

from app.core.llm import LLMError, LLMMessage, LLMResponse
from app.models.document import Document
from app.schemas.extraction import validate_extraction
from app.services.extraction import (
    ExtractionError,
    ExtractionNotReadyError,
    UnsupportedDocTypeError,
    extract_document,
    parse_json_object,
)


def invoice_payload(**field_overrides):
    fields = {
        "invoice_code": "031002400111",
        "invoice_number": 25880001,
        "invoice_date": "2026年11月18日",
        "buyer_name": "星河科技有限公司",
        "buyer_tax_id": "91310000MA1TEST01X",
        "seller_name": "沪上办公用品有限公司",
        "seller_tax_id": "91310000MA1TEST02Y",
        "items": [
            {
                "name": "办公耗材",
                "quantity": "10",
                "unit_price": "¥100.00",
                "amount": "1,000.00",
                "tax_rate": 0.13,
                "tax_amount": 130,
            }
        ],
        "amount_excluding_tax": "¥1,000.00",
        "tax_amount": "130.00",
        "total_amount": "¥1,130.00",
        "total_amount_cn": "壹仟壹佰叁拾元整",
        "remark": "合成样例",
    }
    fields.update(field_overrides)
    return {
        "fields": fields,
        "confidence": 0.95,
        "field_confidence": {"invoice_number": 0.99, "total_amount": 0.98},
        "missing_fields": [],
        "notes": [],
    }


def valid_invoice_json() -> str:
    return json.dumps(invoice_payload(), ensure_ascii=False)


class SequenceLLM:
    """按顺序返回预设响应或抛出异常的测试客户端。"""

    def __init__(self, responses):
        self.responses = list(responses)
        self.calls: list[dict] = []

    def chat(self, messages: list[LLMMessage], *, temperature: float = 0.0, response_format=None) -> LLMResponse:
        self.calls.append(
            {
                "messages": list(messages),
                "temperature": temperature,
                "response_format": response_format,
            }
        )
        item = self.responses.pop(0) if len(self.responses) > 1 else self.responses[0]
        if isinstance(item, Exception):
            raise item
        return LLMResponse(
            content=item,
            model="fake-model",
            prompt_tokens=10,
            completion_tokens=5,
            latency_ms=100,
        )


def make_document(db, **overrides) -> Document:
    values = {
        "doc_type": "invoice",
        "original_filename": "发票_normal.pdf",
        "stored_path": "demo.pdf",
        "file_ext": ".pdf",
        "file_size": 128,
        "sha256": "a" * 64,
        "status": "parsed",
        "parse_result": {"text": "增值税发票 发票号码 25880001 价税合计 1130.00"},
    }
    values.update(overrides)
    document = Document(**values)
    db.add(document)
    db.commit()
    db.refresh(document)
    return document


def test_validate_invoice_normalizes_values() -> None:
    result = validate_extraction("invoice", invoice_payload())

    assert result["fields"]["invoice_number"] == "25880001"
    assert result["fields"]["invoice_date"] == "2026-11-18"
    assert result["fields"]["total_amount"] == "1130.00"
    assert result["fields"]["amount_excluding_tax"] == "1000.00"
    assert result["fields"]["items"][0]["amount"] == "1000.00"
    assert result["fields"]["items"][0]["tax_rate"] == "13%"
    assert result["confidence"] == 0.95
    assert result["field_confidence"]["total_amount"] == 0.98
    assert result["missing_fields"] == []


def test_validate_rejects_invalid_date() -> None:
    with pytest.raises(ValidationError):
        validate_extraction("invoice", invoice_payload(invoice_date="2026-13-99"))


def test_validate_contract_payment_fields() -> None:
    payload = {
        "fields": {
            "contract_number": "HT-2026-0012",
            "party_a": "星河科技有限公司",
            "party_b": "沪上办公用品有限公司",
            "contract_amount": "￥120,000.00",
            "payment_terms": "预付 30%，验收后 60%，质保金 10%",
            "contract_start_date": "2026/01/01",
            "contract_end_date": "2026年12月31日",
            "paid_amount": "72000.00",
            "current_payment_amount": "63000.00",
            "cumulative_payment_amount": "135000.00",
        },
        "confidence": 88,
        "field_confidence": {},
        "missing_fields": [],
        "notes": "累计付款超过合同金额",
    }

    result = validate_extraction("contract_payment", payload)

    assert result["fields"]["contract_amount"] == "120000.00"
    assert result["fields"]["contract_start_date"] == "2026-01-01"
    assert result["fields"]["contract_end_date"] == "2026-12-31"
    assert result["confidence"] == 0.88
    assert result["fields"]["paid_amount"] == "72000.00"
    assert result["notes"] == ["累计付款超过合同金额"]


def test_parse_json_object_accepts_code_fence_and_surrounding_text() -> None:
    fenced = '```json\n{"fields": {"a": 1}}\n```'
    prefixed = '抽取结果如下：{"fields": {"a": 2}} 完毕'

    assert parse_json_object(fenced) == {"fields": {"a": 1}}
    assert parse_json_object(prefixed) == {"fields": {"a": 2}}
    with pytest.raises(ValueError, match="JSON"):
        parse_json_object("不是 JSON")
    with pytest.raises(ValueError, match="JSON 对象"):
        parse_json_object("[1, 2, 3]")


def test_extract_document_succeeds_and_persists_result(db_engine) -> None:
    session_factory = sessionmaker(bind=db_engine, autoflush=False, expire_on_commit=False)
    llm = SequenceLLM([valid_invoice_json()])
    with session_factory() as db:
        document = make_document(db)

        result = extract_document(db, document, llm)

        assert result.extraction_status == "succeeded"
        assert result.extracted_fields["invoice_number"] == "25880001"
        assert result.extracted_fields["total_amount"] == "1130.00"
        assert result.extraction_confidence == 0.95
        assert result.extraction_error is None
        assert result.extraction_meta["model"] == "fake-model"
        assert result.extraction_meta["attempts"] == 1
        assert result.extraction_meta["prompt_tokens"] == 10
        assert result.extraction_meta["completion_tokens"] == 5
        assert result.extraction_meta["notes"] == []
    assert llm.calls[0]["response_format"] == {"type": "json_object"}
    persisted = document.id
    with session_factory() as db:
        stored = db.get(Document, persisted)
        assert stored is not None
        assert stored.extraction_status == "succeeded"
        assert stored.extracted_fields["total_amount"] == "1130.00"


def test_extract_document_repairs_invalid_json_with_second_attempt(db_engine) -> None:
    session_factory = sessionmaker(bind=db_engine, autoflush=False, expire_on_commit=False)
    llm = SequenceLLM(["这是无法解析的输出", valid_invoice_json()])
    with session_factory() as db:
        document = make_document(db)

        result = extract_document(db, document, llm)

        assert result.extraction_status == "succeeded"
        assert result.extraction_meta["attempts"] == 2
        assert result.extraction_meta["prompt_tokens"] == 20
    assert len(llm.calls) == 2
    repair_messages = llm.calls[1]["messages"]
    assert repair_messages[-1].role == "user"
    assert "无法通过校验" in repair_messages[-1].content
    assert repair_messages[-2].role == "assistant"
    assert repair_messages[-2].content == "这是无法解析的输出"


def test_extract_document_marks_failed_after_validation_exhausted(db_engine) -> None:
    session_factory = sessionmaker(bind=db_engine, autoflush=False, expire_on_commit=False)
    llm = SequenceLLM(["仍然不是 JSON"])
    with session_factory() as db:
        document = make_document(db)

        with pytest.raises(ExtractionError, match="校验失败"):
            extract_document(db, document, llm)

        db.refresh(document)
        assert document.extraction_status == "failed"
        assert document.extracted_fields is None
        assert "校验失败" in document.extraction_error
        assert document.extraction_meta["attempts"] == 2


def test_extract_document_marks_failed_when_llm_raises(db_engine) -> None:
    session_factory = sessionmaker(bind=db_engine, autoflush=False, expire_on_commit=False)
    llm = SequenceLLM([LLMError("HTTP 401：invalid api key")])
    with session_factory() as db:
        document = make_document(db)

        with pytest.raises(ExtractionError, match="HTTP 401"):
            extract_document(db, document, llm)

        db.refresh(document)
        assert document.extraction_status == "failed"
        assert "invalid api key" in document.extraction_error
        assert document.extraction_meta["model"] == ""
        assert document.extraction_meta["attempts"] == 1


def test_extract_document_rejects_unparsed_and_unknown_type(db_engine) -> None:
    session_factory = sessionmaker(bind=db_engine, autoflush=False, expire_on_commit=False)
    llm = SequenceLLM([valid_invoice_json()])
    with session_factory() as db:
        failed_parse = make_document(db, status="parse_failed", parse_result=None)
        with pytest.raises(ExtractionNotReadyError, match="尚未成功解析"):
            extract_document(db, failed_parse, llm)

        unknown = make_document(db, doc_type="unknown")
        with pytest.raises(UnsupportedDocTypeError, match="不支持抽取的单据类型"):
            extract_document(db, unknown, llm)

    assert llm.calls == []


def test_extract_document_truncates_oversized_text(db_engine) -> None:
    session_factory = sessionmaker(bind=db_engine, autoflush=False, expire_on_commit=False)
    llm = SequenceLLM([valid_invoice_json()])
    long_text = "发票信息" + "A" * 13000
    with session_factory() as db:
        document = make_document(db, parse_result={"text": long_text})

        result = extract_document(db, document, llm)

        assert result.extraction_meta["text_truncated"] is True
    user_content = llm.calls[0]["messages"][1].content
    assert "A" * 12001 not in user_content
