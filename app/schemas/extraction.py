"""LLM 结构化抽取的字段模型与响应校验。"""

from __future__ import annotations

import re
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator

_NULL_TEXTS = {"", "-", "--", "无", "null", "none", "n/a", "na", "未知"}


def parse_decimal(value: Any) -> Decimal | None:
    """把金额、数量等字段统一转换为 Decimal，支持带货币符号和千分位的字符串。"""
    if value is None:
        return None
    if isinstance(value, bool):
        raise ValueError("数值字段不能是布尔值")
    if isinstance(value, (int, float, Decimal)):
        return Decimal(str(value))
    if isinstance(value, str):
        text = value.strip()
        if text.lower() in _NULL_TEXTS:
            return None
        cleaned = re.sub(r"[¥￥$,，\s元]", "", text)
        if not cleaned:
            return None
        try:
            return Decimal(cleaned)
        except InvalidOperation as exc:
            raise ValueError(f"无法解析数值：{value}") from exc
    raise ValueError(f"无法解析数值：{value}")


def parse_date(value: Any) -> date | None:
    """把日期字段统一转换为 date，支持中文日期与斜杠格式。"""
    if value is None:
        return None
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    if isinstance(value, str):
        text = value.strip()
        if text.lower() in _NULL_TEXTS:
            return None
        normalized = (
            text.replace("年", "-").replace("月", "-").replace("日", "").replace("/", "-").replace(".", "-")
        )
        try:
            return date.fromisoformat(normalized)
        except ValueError as exc:
            raise ValueError(f"无法解析日期：{value}") from exc
    raise ValueError(f"无法解析日期：{value}")


def _format_rate(number: Decimal) -> str:
    percent = number * 100 if Decimal("0") < number <= Decimal("1") else number
    return f"{format(percent.normalize(), 'f')}%"


def normalize_tax_rate(value: Any) -> str | None:
    """把税率统一为带百分号的字符串，如 0.13 / 13 / "13%" 均转为 "13%"。"""
    if value is None:
        return None
    if isinstance(value, str):
        text = value.strip()
        if text.lower() in _NULL_TEXTS:
            return None
        if text.endswith("%"):
            return text
        try:
            number = Decimal(text)
        except InvalidOperation:
            return text
        return _format_rate(number)
    if isinstance(value, (int, float, Decimal)) and not isinstance(value, bool):
        return _format_rate(Decimal(str(value)))
    return str(value)


class _ExtractionModel(BaseModel):
    model_config = ConfigDict(extra="ignore", str_strip_whitespace=True, coerce_numbers_to_str=True)


def _to_item_list(value: Any) -> list[Any]:
    if value is None:
        return []
    if isinstance(value, dict):
        return [value]
    return value


class InvoiceItem(_ExtractionModel):
    name: str | None = None
    quantity: Decimal | None = None
    unit_price: Decimal | None = None
    amount: Decimal | None = None
    tax_rate: str | None = None
    tax_amount: Decimal | None = None

    @field_validator("quantity", "unit_price", "amount", "tax_amount", mode="before")
    @classmethod
    def _parse_decimals(cls, value: Any) -> Decimal | None:
        return parse_decimal(value)

    @field_validator("tax_rate", mode="before")
    @classmethod
    def _parse_tax_rate(cls, value: Any) -> str | None:
        return normalize_tax_rate(value)


class InvoiceFields(_ExtractionModel):
    invoice_code: str | None = None
    invoice_number: str | None = None
    invoice_date: date | None = None
    buyer_name: str | None = None
    buyer_tax_id: str | None = None
    seller_name: str | None = None
    seller_tax_id: str | None = None
    items: list[InvoiceItem] = Field(default_factory=list)
    amount_excluding_tax: Decimal | None = None
    tax_amount: Decimal | None = None
    total_amount: Decimal | None = None
    total_amount_cn: str | None = None
    remark: str | None = None

    @field_validator("invoice_date", mode="before")
    @classmethod
    def _parse_invoice_date(cls, value: Any) -> date | None:
        return parse_date(value)

    @field_validator("amount_excluding_tax", "tax_amount", "total_amount", mode="before")
    @classmethod
    def _parse_decimals(cls, value: Any) -> Decimal | None:
        return parse_decimal(value)

    @field_validator("items", mode="before")
    @classmethod
    def _parse_items(cls, value: Any) -> list[Any]:
        return _to_item_list(value)


class ExpenseItem(_ExtractionModel):
    expense_type: str | None = None
    occurred_date: date | None = None
    amount: Decimal | None = None
    description: str | None = None
    invoice_number: str | None = None

    @field_validator("occurred_date", mode="before")
    @classmethod
    def _parse_occurred_date(cls, value: Any) -> date | None:
        return parse_date(value)

    @field_validator("amount", mode="before")
    @classmethod
    def _parse_amount(cls, value: Any) -> Decimal | None:
        return parse_decimal(value)


class ExpenseReportFields(_ExtractionModel):
    report_number: str | None = None
    applicant: str | None = None
    department: str | None = None
    submit_date: date | None = None
    items: list[ExpenseItem] = Field(default_factory=list)
    total_amount: Decimal | None = None
    remark: str | None = None

    @field_validator("submit_date", mode="before")
    @classmethod
    def _parse_submit_date(cls, value: Any) -> date | None:
        return parse_date(value)

    @field_validator("total_amount", mode="before")
    @classmethod
    def _parse_total_amount(cls, value: Any) -> Decimal | None:
        return parse_decimal(value)

    @field_validator("items", mode="before")
    @classmethod
    def _parse_items(cls, value: Any) -> list[Any]:
        return _to_item_list(value)


class ContractPaymentFields(_ExtractionModel):
    contract_number: str | None = None
    party_a: str | None = None
    party_b: str | None = None
    contract_amount: Decimal | None = None
    payment_terms: str | None = None
    contract_start_date: date | None = None
    contract_end_date: date | None = None
    paid_amount: Decimal | None = None
    current_payment_amount: Decimal | None = None
    cumulative_payment_amount: Decimal | None = None
    remark: str | None = None

    @field_validator("contract_amount", "paid_amount", "current_payment_amount", "cumulative_payment_amount", mode="before")
    @classmethod
    def _parse_decimals(cls, value: Any) -> Decimal | None:
        return parse_decimal(value)

    @field_validator("contract_start_date", "contract_end_date", mode="before")
    @classmethod
    def _parse_dates(cls, value: Any) -> date | None:
        return parse_date(value)


EXTRACTION_MODELS: dict[str, type[_ExtractionModel]] = {
    "invoice": InvoiceFields,
    "expense_report": ExpenseReportFields,
    "contract_payment": ContractPaymentFields,
}


class RawExtractionResponse(_ExtractionModel):
    """LLM 返回的 JSON 外层结构。"""

    fields: dict[str, Any] = Field(default_factory=dict)
    confidence: float = 0.0
    field_confidence: dict[str, float] = Field(default_factory=dict)
    missing_fields: list[str] = Field(default_factory=list)
    notes: list[str] = Field(default_factory=list)

    @field_validator("confidence", mode="before")
    @classmethod
    def _normalize_confidence(cls, value: Any) -> float:
        if value is None:
            return 0.0
        try:
            number = float(value)
        except (TypeError, ValueError):
            return 0.0
        if 1 < number <= 100:
            number = number / 100.0
        return max(0.0, min(1.0, number))

    @field_validator("fields", "field_confidence", "missing_fields", "notes", mode="before")
    @classmethod
    def _normalize_containers(cls, value: Any, info) -> Any:
        if info.field_name in {"fields", "field_confidence"}:
            return {} if value is None else value
        if value is None:
            return []
        if isinstance(value, str):
            return [value]
        return value


def validate_extraction(doc_type: str, payload: dict[str, Any]) -> dict[str, Any]:
    """校验 LLM 输出并转换为可入库的结构，异常由 Pydantic 抛出。"""
    fields_model = EXTRACTION_MODELS.get(doc_type)
    if fields_model is None:
        raise ValueError(f"不支持抽取的单据类型：{doc_type}")
    response = RawExtractionResponse.model_validate(payload)
    fields = fields_model.model_validate(response.fields)
    return {
        "fields": fields.model_dump(mode="json"),
        "confidence": response.confidence,
        "field_confidence": response.field_confidence,
        "missing_fields": response.missing_fields,
        "notes": response.notes,
    }
