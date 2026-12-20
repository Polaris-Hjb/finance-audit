"""单据 LLM 结构化抽取服务：调用模型、校验 JSON、失败重试并持久化结果。"""

from __future__ import annotations

from typing import Any

from pydantic import ValidationError
from sqlalchemy.orm import Session

from app.core.json_utils import parse_json_object, strip_code_fence  # noqa: F401  re-export 供测试与调用方使用
from app.core.llm import LLMClient, LLMError, LLMMessage
from app.models.document import Document
from app.prompts.extraction import build_extraction_messages, build_repair_message
from app.schemas.extraction import EXTRACTION_MODELS, validate_extraction

MAX_EXTRACTION_CHARS = 12000
MAX_SCHEMA_ATTEMPTS = 2


class ExtractionError(RuntimeError):
    """LLM 抽取失败：网络异常、输出非法或校验不通过。"""


class ExtractionNotReadyError(ExtractionError):
    """单据尚未成功解析，无法抽取。"""


class UnsupportedDocTypeError(ExtractionError):
    """单据类型不支持字段抽取。"""


def _mark_failed(
    db: Session,
    document: Document,
    message: str,
    meta: dict[str, Any],
) -> None:
    """记录抽取失败状态，便于后续人工复核或重试。"""
    document.extraction_status = "failed"
    document.extracted_fields = None
    document.extraction_confidence = None
    document.extraction_error = message[:1000]
    document.extraction_meta = meta
    db.commit()
    db.refresh(document)


def extract_document(db: Session, document: Document, llm: LLMClient) -> Document:
    """对已解析单据执行 LLM 字段抽取，成功或失败都会写入数据库。"""
    parsed_text = (document.parse_result or {}).get("text") or ""
    if document.status == "parse_failed" or not parsed_text.strip():
        raise ExtractionNotReadyError("单据尚未成功解析，无法进行字段抽取")
    if document.doc_type not in EXTRACTION_MODELS:
        raise UnsupportedDocTypeError(f"不支持抽取的单据类型：{document.doc_type}")

    text_truncated = len(parsed_text) > MAX_EXTRACTION_CHARS
    messages = build_extraction_messages(document.doc_type, parsed_text[:MAX_EXTRACTION_CHARS])

    prompt_tokens = 0
    completion_tokens = 0
    latency_ms = 0
    last_model = ""
    is_mock = False
    attempts = 0
    last_error = ""
    validated: dict[str, Any] | None = None

    for attempt in range(1, MAX_SCHEMA_ATTEMPTS + 1):
        attempts = attempt
        try:
            response = llm.chat(
                messages,
                temperature=0.0,
                response_format={"type": "json_object"},
            )
        except LLMError as exc:
            meta = {
                "model": last_model,
                "is_mock": is_mock,
                "attempts": attempts,
                "prompt_tokens": prompt_tokens,
                "completion_tokens": completion_tokens,
                "latency_ms": latency_ms,
                "text_truncated": text_truncated,
            }
            _mark_failed(db, document, str(exc), meta)
            raise ExtractionError(str(exc)) from exc

        prompt_tokens += response.prompt_tokens
        completion_tokens += response.completion_tokens
        latency_ms += response.latency_ms
        last_model = response.model
        is_mock = response.is_mock

        try:
            payload = parse_json_object(response.content)
            validated = validate_extraction(document.doc_type, payload)
            break
        except (ValueError, ValidationError) as exc:
            last_error = str(exc)
            if attempt < MAX_SCHEMA_ATTEMPTS:
                repair_messages: list[LLMMessage] = []
                if response.content.strip():
                    repair_messages.append(LLMMessage(role="assistant", content=response.content))
                repair_messages.append(build_repair_message(last_error))
                messages = [*messages, *repair_messages]

    meta = {
        "model": last_model,
        "is_mock": is_mock,
        "attempts": attempts,
        "prompt_tokens": prompt_tokens,
        "completion_tokens": completion_tokens,
        "latency_ms": latency_ms,
        "text_truncated": text_truncated,
    }
    if validated is None:
        message = f"LLM 抽取结果校验失败：{last_error[:500]}"
        _mark_failed(db, document, message, meta)
        raise ExtractionError(message)

    document.extracted_fields = validated["fields"]
    document.extraction_status = "succeeded"
    document.extraction_confidence = validated["confidence"]
    document.extraction_error = None
    document.extraction_meta = {
        **meta,
        "field_confidence": validated["field_confidence"],
        "missing_fields": validated["missing_fields"],
        "notes": validated["notes"],
    }
    db.commit()
    db.refresh(document)
    return document
