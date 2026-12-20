"""规则引擎与 10 条审核规则测试。"""

from __future__ import annotations

import uuid
from datetime import date
from decimal import Decimal

import pytest
from sqlalchemy.orm import sessionmaker

from app.models.document import Document
from app.models.rule import AuditRule
from app.rules.cny import parse_cny_upper
from app.rules.defaults import DEFAULT_RULE_CONFIGS
from app.rules.engine import (
    DECISION_AUTO_APPROVED,
    DECISION_NEEDS_MANUAL_REVIEW,
    DECISION_REJECTED,
    evaluate_document,
)

AS_OF_DATE = date(2026, 12, 21)


def make_rules() -> list[AuditRule]:
    return [AuditRule(**{"enabled": True, **config}) for config in DEFAULT_RULE_CONFIGS]


def invoice_normal_fields() -> dict:
    return {
        "invoice_code": "031002400111",
        "invoice_number": "25880001",
        "invoice_date": "2026-11-18",
        "buyer_name": "星河科技有限公司",
        "buyer_tax_id": "91310000MA1TEST01X",
        "seller_name": "沪上办公用品有限公司",
        "seller_tax_id": "91310000MA1TEST02Y",
        "items": [
            {
                "name": "办公耗材",
                "quantity": "10",
                "unit_price": "100.0",
                "amount": "1000.0",
                "tax_rate": "13%",
                "tax_amount": "130.0",
            }
        ],
        "amount_excluding_tax": "1000.0",
        "tax_amount": "130.0",
        "total_amount": "1130.0",
        "total_amount_cn": "壹仟壹佰叁拾元整",
        "remark": "合成样例，非真实发票",
    }


def invoice_anomaly_fields() -> dict:
    fields = invoice_normal_fields()
    fields.update({"invoice_number": "25880002", "total_amount": "1350.0"})
    return fields


def expense_normal_fields() -> dict:
    return {
        "report_number": "BX-2026-0001",
        "applicant": "张伟",
        "department": "市场部",
        "submit_date": "2026-11-18",
        "items": [
            {
                "expense_type": "差旅住宿",
                "occurred_date": "2026-11-05",
                "amount": "480",
                "description": "上海出差 1 晚",
                "invoice_number": "031002400111",
            },
            {
                "expense_type": "市内交通",
                "occurred_date": "2026-11-05",
                "amount": "86.5",
                "description": "机场到酒店",
                "invoice_number": "031002400112",
            },
            {
                "expense_type": "业务招待",
                "occurred_date": "2026-11-06",
                "amount": "320",
                "description": "客户工作餐",
                "invoice_number": "031002400113",
            },
        ],
        "total_amount": "886.5",
        "remark": "",
    }


def expense_anomaly_fields() -> dict:
    return {
        "report_number": "BX-2026-0002",
        "applicant": "李娜",
        "department": "销售部",
        "submit_date": "2026-11-20",
        "items": [
            {
                "expense_type": "差旅住宿",
                "occurred_date": "2026-11-12",
                "amount": "820",
                "description": "上海出差 1 晚，超过住宿标准",
                "invoice_number": "031002400121",
            },
            {
                "expense_type": "市内交通",
                "occurred_date": "2026-11-12",
                "amount": "95",
                "description": "高铁站到酒店",
                "invoice_number": "031002400122",
            },
        ],
        "total_amount": "915",
        "remark": "",
    }


def contract_normal_fields() -> dict:
    return {
        "contract_number": "HT-2026-0012",
        "party_a": "星河科技有限公司",
        "party_b": "沪上办公用品有限公司",
        "contract_amount": "120000.0",
        "payment_terms": "预付款 30%，验收合格后支付 60%，质保金 10%",
        "contract_start_date": "2026-01-01",
        "contract_end_date": "2026-12-31",
        "paid_amount": None,
        "current_payment_amount": "36000.0",
        "cumulative_payment_amount": None,
        "remark": "合成样例，非真实合同",
    }


def contract_anomaly_fields() -> dict:
    return {
        "contract_number": "HT-2026-0012",
        "party_a": "星河科技有限公司",
        "party_b": "沪上办公用品有限公司",
        "contract_amount": "120000.0",
        "paid_amount": "72000.0",
        "current_payment_amount": "63000.0",
        "cumulative_payment_amount": "135000.0",
        "remark": "合成异常样例，累计付款超过合同金额",
    }


def make_document(
    doc_type: str,
    fields: dict,
    *,
    confidence: float | None = 0.98,
    field_confidence: dict | None = None,
    doc_id: str | None = None,
) -> Document:
    return Document(
        id=doc_id or str(uuid.uuid4()),
        doc_type=doc_type,
        original_filename=f"{doc_type}.pdf",
        stored_path="demo.pdf",
        file_ext=".pdf",
        file_size=128,
        sha256="a" * 64,
        status="parsed",
        parse_result={"text": "测试单据"},
        extraction_status="succeeded",
        extracted_fields=fields,
        extraction_confidence=confidence,
        extraction_meta={
            "field_confidence": field_confidence if field_confidence is not None else {"total_amount": 0.99},
            "missing_fields": [],
            "notes": [],
        },
    )


def evaluate(db, document: Document, rules=None):
    db.add(document)
    db.commit()
    return evaluate_document(document, rules or make_rules(), db=db, as_of_date=AS_OF_DATE)


def failed_codes(evaluation) -> list[str]:
    return [item["rule_code"] for item in evaluation.rule_results if item["status"] == "failed"]


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("壹仟壹佰叁拾元整", "1130.00"),
        ("人民币壹万贰仟元整", "12000.00"),
        ("壹拾万元整", "100000.00"),
        ("壹佰零伍元伍角陆分", "105.56"),
        ("玖仟玖佰玖拾玖万玖仟玖佰玖拾玖元整", "99999999.00"),
        ("零元整", "0.00"),
    ],
)
def test_parse_cny_upper(text: str, expected: str) -> None:
    assert parse_cny_upper(text) == Decimal(expected)


@pytest.mark.parametrize("text", ["", "人民币", "壹佰元abc", "壹佰元伍", "壹佰元角"])
def test_parse_cny_upper_rejects_invalid_text(text: str) -> None:
    with pytest.raises(ValueError):
        parse_cny_upper(text)


def test_normal_samples_auto_approved(db_engine) -> None:
    session_factory = sessionmaker(bind=db_engine, autoflush=False, expire_on_commit=False)
    samples = [
        ("invoice", invoice_normal_fields()),
        ("expense_report", expense_normal_fields()),
        ("contract_payment", contract_normal_fields()),
    ]
    with session_factory() as db:
        for doc_type, fields in samples:
            evaluation = evaluate(db, make_document(doc_type, fields))
            assert evaluation.decision == DECISION_AUTO_APPROVED, (doc_type, evaluation.rule_results)
            assert evaluation.failed_count == 0
            assert len(evaluation.rule_results) == 10
            assert len(evaluation.rules_snapshot) == 10


def test_anomaly_invoice_rejected_by_amount_rules(db_engine) -> None:
    session_factory = sessionmaker(bind=db_engine, autoflush=False, expire_on_commit=False)
    with session_factory() as db:
        evaluation = evaluate(db, make_document("invoice", invoice_anomaly_fields()))

    assert evaluation.decision == DECISION_REJECTED
    assert failed_codes(evaluation) == ["R05", "R06"]
    messages = {item["rule_code"]: item["message"] for item in evaluation.rule_results if item["status"] == "failed"}
    assert "不一致" in messages["R05"]
    assert "壹仟壹佰叁拾元整" in messages["R06"]


def test_anomaly_expense_needs_manual_review(db_engine) -> None:
    session_factory = sessionmaker(bind=db_engine, autoflush=False, expire_on_commit=False)
    with session_factory() as db:
        evaluation = evaluate(db, make_document("expense_report", expense_anomaly_fields()))

    assert evaluation.decision == DECISION_NEEDS_MANUAL_REVIEW
    assert failed_codes(evaluation) == ["R08"]
    message = next(item["message"] for item in evaluation.rule_results if item["rule_code"] == "R08")
    assert "820" in message and "500" in message


def test_anomaly_contract_rejected_by_payment_control(db_engine) -> None:
    session_factory = sessionmaker(bind=db_engine, autoflush=False, expire_on_commit=False)
    with session_factory() as db:
        evaluation = evaluate(db, make_document("contract_payment", contract_anomaly_fields()))

    assert evaluation.decision == DECISION_REJECTED
    assert failed_codes(evaluation) == ["R10"]
    message = next(item["message"] for item in evaluation.rule_results if item["rule_code"] == "R10")
    assert "135000" in message and "120000" in message and "15000" in message


def test_duplicate_invoice_rejected(db_engine) -> None:
    session_factory = sessionmaker(bind=db_engine, autoflush=False, expire_on_commit=False)
    existing_id = str(uuid.uuid4())
    with session_factory() as db:
        existing = make_document("invoice", invoice_normal_fields(), doc_id=existing_id)
        db.add(existing)
        db.commit()

        evaluation = evaluate(db, make_document("invoice", invoice_normal_fields()))

    assert evaluation.decision == DECISION_REJECTED
    assert failed_codes(evaluation) == ["R03"]
    rule = next(item for item in evaluation.rule_results if item["rule_code"] == "R03")
    assert rule["details"]["duplicate_document_ids"] == [existing_id]


def test_duplicate_invoice_with_different_code_is_not_duplicate(db_engine) -> None:
    session_factory = sessionmaker(bind=db_engine, autoflush=False, expire_on_commit=False)
    with session_factory() as db:
        existing = make_document("invoice", invoice_normal_fields(), doc_id=str(uuid.uuid4()))
        db.add(existing)
        db.commit()

        fields = invoice_normal_fields()
        fields["invoice_code"] = "031002400112"
        evaluation = evaluate(db, make_document("invoice", fields))

    assert evaluation.decision == DECISION_AUTO_APPROVED
    assert failed_codes(evaluation) == []


def test_disabled_rule_is_skipped_and_does_not_block(db_engine) -> None:
    session_factory = sessionmaker(bind=db_engine, autoflush=False, expire_on_commit=False)
    rules = make_rules()
    for rule in rules:
        if rule.rule_code == "R10":
            rule.enabled = False
    with session_factory() as db:
        evaluation = evaluate(db, make_document("contract_payment", contract_anomaly_fields()), rules=rules)

    assert evaluation.decision == DECISION_AUTO_APPROVED
    r10 = next(item for item in evaluation.rule_results if item["rule_code"] == "R10")
    assert r10["status"] == "skipped"
    assert "停用" in r10["message"]
    snapshot = next(item for item in evaluation.rules_snapshot if item["rule_code"] == "R10")
    assert snapshot["enabled"] is False


def test_rule_r01_r02_r04_r07_r09_failures(db_engine) -> None:
    session_factory = sessionmaker(bind=db_engine, autoflush=False, expire_on_commit=False)
    all_rules = make_rules()
    by_code = {rule.rule_code: rule for rule in all_rules}
    with session_factory() as db:
        fields = invoice_normal_fields()
        fields.pop("seller_tax_id")
        doc = make_document("invoice", fields, doc_id=str(uuid.uuid4()))
        db.add(doc)
        db.commit()
        r01 = evaluate_document(doc, [by_code["R01"]], db=db, as_of_date=AS_OF_DATE)
        assert failed_codes(r01) == ["R01"]
        assert "销售方税号" in r01.rule_results[0]["message"]

        low_conf_doc = make_document(
            "invoice",
            invoice_normal_fields(),
            confidence=0.5,
            field_confidence={"total_amount": 0.2},
        )
        db.add(low_conf_doc)
        db.commit()
        r02 = evaluate_document(low_conf_doc, [by_code["R02"]], db=db, as_of_date=AS_OF_DATE)
        assert failed_codes(r02) == ["R02"]
        assert "整体置信度" in r02.rule_results[0]["message"]
        assert "字段置信度" in r02.rule_results[0]["message"]

        # 原文未出现的可选字段即使置信度为 0，也不应触发低置信度告警
        optional_missing_doc = make_document(
            "contract_payment",
            contract_normal_fields(),
            confidence=0.97,
            field_confidence={"current_payment_amount": 0.99, "paid_amount": 0.0, "cumulative_payment_amount": 0.0},
        )
        db.add(optional_missing_doc)
        db.commit()
        r02_optional = evaluate_document(optional_missing_doc, [by_code["R02"]], db=db, as_of_date=AS_OF_DATE)
        assert failed_codes(r02_optional) == []

        bad_format_fields = invoice_normal_fields()
        bad_format_fields["invoice_code"] = "ABC"
        bad_format_fields["invoice_number"] = "123"
        bad_format_fields["items"][0]["tax_rate"] = "15%"
        format_doc = make_document("invoice", bad_format_fields)
        db.add(format_doc)
        db.commit()
        r04 = evaluate_document(format_doc, [by_code["R04"]], db=db, as_of_date=AS_OF_DATE)
        assert failed_codes(r04) == ["R04"]
        message = r04.rule_results[0]["message"]
        assert "发票代码格式异常" in message and "发票号码格式异常" in message and "15%" in message

        future_fields = invoice_normal_fields()
        future_fields["invoice_date"] = "2027-01-01"
        future_doc = make_document("invoice", future_fields)
        db.add(future_doc)
        db.commit()
        r07 = evaluate_document(future_doc, [by_code["R07"]], db=db, as_of_date=AS_OF_DATE)
        assert failed_codes(r07) == ["R07"]
        assert "晚于当前日期" in r07.rule_results[0]["message"]

        blacklist_fields = invoice_normal_fields()
        blacklist_fields["seller_name"] = "星辰黑名单贸易有限公司"
        blacklist_doc = make_document("invoice", blacklist_fields)
        db.add(blacklist_doc)
        db.commit()
        r09 = evaluate_document(blacklist_doc, [by_code["R09"]], db=db, as_of_date=AS_OF_DATE)
        assert failed_codes(r09) == ["R09"]
        assert "命中黑名单" in r09.rule_results[0]["message"]


def test_rule_r05_and_r07_expense_mismatches(db_engine) -> None:
    session_factory = sessionmaker(bind=db_engine, autoflush=False, expire_on_commit=False)
    all_rules = make_rules()
    by_code = {rule.rule_code: rule for rule in all_rules}
    with session_factory() as db:
        fields = expense_normal_fields()
        fields["total_amount"] = "900"
        amount_doc = make_document("expense_report", fields)
        db.add(amount_doc)
        db.commit()
        r05 = evaluate_document(amount_doc, [by_code["R05"]], db=db, as_of_date=AS_OF_DATE)
        assert failed_codes(r05) == ["R05"]
        assert "不一致" in r05.rule_results[0]["message"]

        date_fields = expense_normal_fields()
        date_fields["items"][0]["occurred_date"] = "2026-11-25"
        date_doc = make_document("expense_report", date_fields)
        db.add(date_doc)
        db.commit()
        r07 = evaluate_document(date_doc, [by_code["R07"]], db=db, as_of_date=AS_OF_DATE)
        assert failed_codes(r07) == ["R07"]
        assert "晚于提交日期" in r07.rule_results[0]["message"]

        contract_fields = contract_normal_fields()
        contract_fields["contract_start_date"] = "2027-01-01"
        contract_doc = make_document("contract_payment", contract_fields)
        db.add(contract_doc)
        db.commit()
        r07_contract = evaluate_document(contract_doc, [by_code["R07"]], db=db, as_of_date=AS_OF_DATE)
        assert failed_codes(r07_contract) == ["R07"]
        assert "开始日期" in r07_contract.rule_results[0]["message"]
