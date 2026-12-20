"""10 条审核规则的具体检查逻辑。"""

from __future__ import annotations

import re
from datetime import date
from decimal import Decimal, InvalidOperation
from typing import Any, Callable

from sqlalchemy import select

from app.models.document import Document
from app.rules.cny import parse_cny_upper
from app.rules.types import RuleContext, RuleOutcome

FIELD_LABELS = {
    "invoice_code": "发票代码",
    "invoice_number": "发票号码",
    "invoice_date": "开票日期",
    "seller_name": "销售方名称",
    "seller_tax_id": "销售方税号",
    "buyer_name": "购买方名称",
    "buyer_tax_id": "购买方税号",
    "total_amount": "价税合计",
    "report_number": "报销单号",
    "applicant": "报销人",
    "department": "部门",
    "submit_date": "提交日期",
    "items": "费用明细",
    "contract_number": "合同编号",
    "party_a": "甲方",
    "party_b": "乙方",
    "contract_amount": "合同金额",
    "current_payment_amount": "本次申请付款金额",
}


def _label(field_name: str) -> str:
    return FIELD_LABELS.get(field_name, field_name)


def _dec(value: Any) -> Decimal | None:
    if value is None or value == "":
        return None
    try:
        return Decimal(str(value))
    except (InvalidOperation, ValueError):
        return None


def _fmt(value: Decimal) -> str:
    return format(value.normalize(), "f")


def _date(value: Any) -> date | None:
    if isinstance(value, date):
        return value
    if isinstance(value, str) and value.strip():
        try:
            return date.fromisoformat(value.strip()[:10])
        except ValueError:
            return None
    return None


def _is_missing(value: Any) -> bool:
    return value is None or value == "" or value == [] or value == {}


def _parse_rate_percent(value: Any) -> Decimal | None:
    """把 "13%"、13、0.13 统一解析为百分比数值 13。"""
    if value is None:
        return None
    text = str(value).strip()
    if not text:
        return None
    if text.endswith("%"):
        text = text[:-1]
        try:
            return Decimal(text)
        except InvalidOperation:
            return None
    try:
        number = Decimal(text)
    except InvalidOperation:
        return None
    return number * 100 if Decimal("0") < number <= Decimal("1") else number


def check_r01_required_fields(
    doc_type: str,
    fields: dict[str, Any],
    meta: dict[str, Any],
    params: dict[str, Any],
    context: RuleContext,
) -> RuleOutcome:
    required_map = params.get("required_fields") or {}
    required = required_map.get(doc_type) or []
    if not required:
        return RuleOutcome.skipped("未配置当前单据类型的必填字段")
    missing = [field_name for field_name in required if _is_missing(fields.get(field_name))]
    if missing:
        return RuleOutcome.failed(
            "缺少必填字段：" + "、".join(_label(name) for name in missing),
            missing_fields=missing,
        )
    return RuleOutcome.passed("必填字段完整")


def check_r02_confidence(
    doc_type: str,
    fields: dict[str, Any],
    meta: dict[str, Any],
    params: dict[str, Any],
    context: RuleContext,
) -> RuleOutcome:
    min_confidence = float(params.get("min_confidence", 0.75))
    min_field_confidence = float(params.get("min_field_confidence", 0.5))
    issues: list[str] = []
    confidence = context.document.extraction_confidence
    if confidence is None:
        issues.append("缺少整体抽取置信度")
    elif confidence < min_confidence:
        issues.append(f"整体置信度 {confidence:.2f} 低于阈值 {min_confidence:.2f}")

    field_confidence = meta.get("field_confidence") or {}
    low_fields: list[str] = []
    if isinstance(field_confidence, dict):
        for name, value in field_confidence.items():
            # 原文未出现的可选字段置信度为 0 属于正常情况，只检查实际抽取到值的字段
            if _is_missing(fields.get(name)):
                continue
            try:
                numeric = float(value)
            except (TypeError, ValueError):
                continue
            if numeric < min_field_confidence:
                low_fields.append(f"{name}={numeric:.2f}")
    if low_fields:
        issues.append(f"字段置信度低于阈值 {min_field_confidence:.2f}：" + "、".join(low_fields))
    if issues:
        return RuleOutcome.failed("；".join(issues), low_fields=low_fields)
    return RuleOutcome.passed(f"整体置信度 {confidence:.2f} 不低于阈值 {min_confidence:.2f}")


def check_r03_duplicate_invoice(
    doc_type: str,
    fields: dict[str, Any],
    meta: dict[str, Any],
    params: dict[str, Any],
    context: RuleContext,
) -> RuleOutcome:
    invoice_number = str(fields.get("invoice_number") or "").strip()
    if not invoice_number:
        return RuleOutcome.skipped("缺少发票号码，无法查重")
    if context.db is None:
        return RuleOutcome.skipped("缺少数据库会话，无法查重")
    invoice_code = str(fields.get("invoice_code") or "").strip()

    rows = context.db.execute(
        select(Document.id, Document.extracted_fields).where(
            Document.id != context.document.id,
            Document.doc_type == "invoice",
            Document.extraction_status == "succeeded",
        )
    ).all()
    duplicate_ids: list[str] = []
    for document_id, extracted in rows:
        other = extracted or {}
        other_number = str(other.get("invoice_number") or "").strip()
        if other_number != invoice_number:
            continue
        other_code = str(other.get("invoice_code") or "").strip()
        if invoice_code and other_code and other_code != invoice_code:
            continue
        duplicate_ids.append(document_id)
    if duplicate_ids:
        return RuleOutcome.failed(
            f"发现重复发票：发票代码 {invoice_code or '-'}、发票号码 {invoice_number}，重复单据数 {len(duplicate_ids)}",
            duplicate_document_ids=duplicate_ids,
        )
    return RuleOutcome.passed(f"未发现重复发票（号码 {invoice_number}）")


def check_r04_invoice_format(
    doc_type: str,
    fields: dict[str, Any],
    meta: dict[str, Any],
    params: dict[str, Any],
    context: RuleContext,
) -> RuleOutcome:
    code_pattern = str(params.get("invoice_code_pattern") or "^[0-9]{10,12}$")
    number_pattern = str(params.get("invoice_number_pattern") or "^[0-9]{8}$")
    allowed_rates = {_parse_rate_percent(rate) for rate in params.get("allowed_tax_rates") or []}
    allowed_rates.discard(None)

    issues: list[str] = []
    checked = 0
    invoice_code = fields.get("invoice_code")
    if invoice_code not in (None, ""):
        checked += 1
        if not re.fullmatch(code_pattern, str(invoice_code)):
            issues.append(f"发票代码格式异常：{invoice_code}")
    invoice_number = fields.get("invoice_number")
    if invoice_number not in (None, ""):
        checked += 1
        if not re.fullmatch(number_pattern, str(invoice_number)):
            issues.append(f"发票号码格式异常：{invoice_number}")

    items = [item for item in fields.get("items") or [] if isinstance(item, dict)]
    for index, item in enumerate(items, start=1):
        rate_text = item.get("tax_rate")
        if rate_text in (None, ""):
            continue
        checked += 1
        rate = _parse_rate_percent(rate_text)
        if rate is None:
            issues.append(f"第 {index} 项明细税率无法解析：{rate_text}")
        elif rate not in allowed_rates:
            issues.append(f"第 {index} 项明细税率 {rate_text} 不在允许范围")

    if checked == 0:
        return RuleOutcome.skipped("缺少发票代码、号码与税率，无法校验格式")
    if issues:
        return RuleOutcome.failed("；".join(issues), issues=issues)
    return RuleOutcome.passed("发票代码、号码与税率格式合法")


def check_r05_amount_consistency(
    doc_type: str,
    fields: dict[str, Any],
    meta: dict[str, Any],
    params: dict[str, Any],
    context: RuleContext,
) -> RuleOutcome:
    tolerance = Decimal(str(params.get("tolerance", 0.01)))
    issues: list[str] = []

    if doc_type == "invoice":
        comparisons = 0
        amount_ex = _dec(fields.get("amount_excluding_tax"))
        tax = _dec(fields.get("tax_amount"))
        total = _dec(fields.get("total_amount"))
        if amount_ex is not None and tax is not None and total is not None:
            comparisons += 1
            diff = amount_ex + tax - total
            if abs(diff) > tolerance:
                issues.append(
                    f"不含税金额 {_fmt(amount_ex)} + 税额 {_fmt(tax)} 与价税合计 {_fmt(total)} 不一致（差额 {_fmt(diff)}）"
                )

        items = [item for item in fields.get("items") or [] if isinstance(item, dict)]
        if items:
            amounts = [_dec(item.get("amount")) for item in items]
            if any(value is None for value in amounts):
                issues.append("存在金额缺失的发票明细")
            elif amount_ex is not None:
                comparisons += 1
                item_sum = sum((value for value in amounts if value is not None), Decimal("0"))
                if abs(item_sum - amount_ex) > tolerance:
                    issues.append(f"发票明细金额合计 {_fmt(item_sum)} 与不含税金额 {_fmt(amount_ex)} 不一致")

            taxes = [_dec(item.get("tax_amount")) for item in items]
            if tax is not None and any(value is not None for value in taxes):
                comparisons += 1
                tax_sum = sum((value for value in taxes if value is not None), Decimal("0"))
                if abs(tax_sum - tax) > tolerance:
                    issues.append(f"发票明细税额合计 {_fmt(tax_sum)} 与税额 {_fmt(tax)} 不一致")
        if not issues and comparisons == 0:
            return RuleOutcome.skipped("缺少可校验的金额字段")
        if issues:
            return RuleOutcome.failed("；".join(issues), issues=issues)
        return RuleOutcome.passed("金额算术关系一致")

    if doc_type == "expense_report":
        total = _dec(fields.get("total_amount"))
        items = [item for item in fields.get("items") or [] if isinstance(item, dict)]
        if total is None or not items:
            return RuleOutcome.skipped("缺少费用明细或合计金额，无法校验")
        amounts = [_dec(item.get("amount")) for item in items]
        if any(value is None for value in amounts):
            return RuleOutcome.failed("存在金额缺失的报销明细")
        item_sum = sum((value for value in amounts if value is not None), Decimal("0"))
        diff = item_sum - total
        if abs(diff) > tolerance:
            return RuleOutcome.failed(
                f"报销明细合计 {_fmt(item_sum)} 与合计金额 {_fmt(total)} 不一致（差额 {_fmt(diff)}）",
                item_sum=_fmt(item_sum),
                total_amount=_fmt(total),
            )
        return RuleOutcome.passed(f"报销明细合计 {_fmt(item_sum)} 与合计金额一致")

    return RuleOutcome.skipped("当前单据类型无需金额一致性检查")


def check_r06_amount_words(
    doc_type: str,
    fields: dict[str, Any],
    meta: dict[str, Any],
    params: dict[str, Any],
    context: RuleContext,
) -> RuleOutcome:
    total = _dec(fields.get("total_amount"))
    words = fields.get("total_amount_cn")
    if total is None or not words:
        return RuleOutcome.skipped("缺少价税合计小写或大写金额，无法比对")
    try:
        parsed = parse_cny_upper(str(words))
    except ValueError as exc:
        return RuleOutcome.failed(f"大写金额「{words}」无法解析：{exc}")
    tolerance = Decimal(str(params.get("tolerance", 0.01)))
    if abs(parsed - total) > tolerance:
        return RuleOutcome.failed(
            f"小写金额 {_fmt(total)} 与大写金额「{words}」解析值 {_fmt(parsed)} 不一致（差额 {_fmt(total - parsed)}）",
            total_amount=_fmt(total),
            total_amount_cn=_fmt(parsed),
        )
    return RuleOutcome.passed(f"大小写金额一致（{_fmt(total)}）")


def check_r07_date_logic(
    doc_type: str,
    fields: dict[str, Any],
    meta: dict[str, Any],
    params: dict[str, Any],
    context: RuleContext,
) -> RuleOutcome:
    if doc_type == "invoice":
        invoice_date = _date(fields.get("invoice_date"))
        if invoice_date is None:
            return RuleOutcome.skipped("缺少开票日期，无法校验")
        if invoice_date > context.as_of_date:
            return RuleOutcome.failed(f"开票日期 {invoice_date} 晚于当前日期 {context.as_of_date}")
        return RuleOutcome.passed(f"开票日期 {invoice_date} 不晚于当前日期")

    if doc_type == "expense_report":
        submit_date = _date(fields.get("submit_date"))
        if submit_date is None:
            return RuleOutcome.skipped("缺少提交日期，无法校验")
        issues: list[str] = []
        checked = 0
        items = [item for item in fields.get("items") or [] if isinstance(item, dict)]
        for index, item in enumerate(items, start=1):
            occurred = _date(item.get("occurred_date"))
            if occurred is None:
                continue
            checked += 1
            if occurred > submit_date:
                issues.append(f"第 {index} 项费用发生日期 {occurred} 晚于提交日期 {submit_date}")
        if issues:
            return RuleOutcome.failed("；".join(issues), issues=issues)
        if checked == 0:
            return RuleOutcome.skipped("缺少费用发生日期，无法校验")
        return RuleOutcome.passed("费用发生日期不晚于提交日期")

    if doc_type == "contract_payment":
        start = _date(fields.get("contract_start_date"))
        end = _date(fields.get("contract_end_date"))
        if start is None or end is None:
            return RuleOutcome.skipped("合同起止日期不完整，无法校验")
        if start > end:
            return RuleOutcome.failed(f"合同开始日期 {start} 晚于结束日期 {end}")
        return RuleOutcome.passed("合同起止日期顺序正确")

    return RuleOutcome.skipped("当前单据类型无需日期逻辑检查")


def check_r08_expense_standard(
    doc_type: str,
    fields: dict[str, Any],
    meta: dict[str, Any],
    params: dict[str, Any],
    context: RuleContext,
) -> RuleOutcome:
    limits = params.get("expense_limits") or []
    items = [item for item in fields.get("items") or [] if isinstance(item, dict)]
    if not limits:
        return RuleOutcome.skipped("未配置费用标准")
    if not items:
        return RuleOutcome.skipped("缺少费用明细，无法校验")

    overages: list[str] = []
    for index, item in enumerate(items, start=1):
        expense_type = str(item.get("expense_type") or "")
        amount = _dec(item.get("amount"))
        if amount is None or not expense_type:
            continue
        for limit in limits:
            if not isinstance(limit, dict):
                continue
            keyword = str(limit.get("expense_type") or "")
            max_amount = _dec(limit.get("max_amount"))
            if keyword and keyword in expense_type and max_amount is not None and amount > max_amount:
                note = str(limit.get("note") or "")
                suffix = f"（{note}）" if note else ""
                overages.append(
                    f"第 {index} 项「{expense_type}」金额 {_fmt(amount)} 超过标准 {_fmt(max_amount)}{suffix}"
                )
                break
    if overages:
        return RuleOutcome.failed("；".join(overages), overages=overages)
    return RuleOutcome.passed("费用明细未超过配置标准")


def _normalize_vendor(name: str) -> str:
    return re.sub(r"[\s（）()·.,，、\-]", "", name)


def check_r09_supplier_blacklist(
    doc_type: str,
    fields: dict[str, Any],
    meta: dict[str, Any],
    params: dict[str, Any],
    context: RuleContext,
) -> RuleOutcome:
    if doc_type == "invoice":
        vendor = fields.get("seller_name")
    elif doc_type == "contract_payment":
        vendor = fields.get("party_b")
    else:
        return RuleOutcome.skipped("当前单据类型无供应商信息")
    if not vendor:
        return RuleOutcome.skipped("缺少供应商/收款方名称，无法校验")
    normalized_vendor = _normalize_vendor(str(vendor))
    blacklist = [str(entry) for entry in params.get("blacklist") or [] if str(entry).strip()]
    hits = [
        entry
        for entry in blacklist
        if _normalize_vendor(entry) and _normalize_vendor(entry) in normalized_vendor
    ]
    if hits:
        return RuleOutcome.failed(f"供应商「{vendor}」命中黑名单：{'、'.join(hits)}", hits=hits)
    return RuleOutcome.passed(f"供应商「{vendor}」未命中黑名单")


def check_r10_contract_payment(
    doc_type: str,
    fields: dict[str, Any],
    meta: dict[str, Any],
    params: dict[str, Any],
    context: RuleContext,
) -> RuleOutcome:
    contract_amount = _dec(fields.get("contract_amount"))
    if contract_amount is None:
        return RuleOutcome.skipped("缺少合同金额，无法校验付款控制")
    tolerance = Decimal(str(params.get("tolerance", 0.01)))
    paid = _dec(fields.get("paid_amount"))
    current = _dec(fields.get("current_payment_amount"))
    cumulative = _dec(fields.get("cumulative_payment_amount"))

    if paid is None and current is None and cumulative is None:
        return RuleOutcome.skipped("缺少付款金额，无法校验付款控制")

    issues: list[str] = []
    if current is not None and current > contract_amount + tolerance:
        issues.append(f"本次申请付款 {_fmt(current)} 超过合同金额 {_fmt(contract_amount)}")
    if paid is not None and paid > contract_amount + tolerance:
        issues.append(f"已付款 {_fmt(paid)} 超过合同金额 {_fmt(contract_amount)}")
    effective_cumulative = cumulative
    if effective_cumulative is None and (paid is not None or current is not None):
        effective_cumulative = (paid or Decimal("0")) + (current or Decimal("0"))
    if effective_cumulative is not None and effective_cumulative > contract_amount + tolerance:
        excess = effective_cumulative - contract_amount
        issues.append(
            f"累计付款 {_fmt(effective_cumulative)} 超过合同金额 {_fmt(contract_amount)}（超出 {_fmt(excess)}）"
        )

    if issues:
        return RuleOutcome.failed(
            "；".join(issues),
            contract_amount=_fmt(contract_amount),
            cumulative_payment=str(effective_cumulative) if effective_cumulative is not None else None,
        )
    return RuleOutcome.passed(f"付款未超过合同金额（合同金额 {_fmt(contract_amount)}）")


RuleCheck = Callable[[str, dict[str, Any], dict[str, Any], dict[str, Any], RuleContext], RuleOutcome]

RULE_CHECKS: dict[str, RuleCheck] = {
    "R01": check_r01_required_fields,
    "R02": check_r02_confidence,
    "R03": check_r03_duplicate_invoice,
    "R04": check_r04_invoice_format,
    "R05": check_r05_amount_consistency,
    "R06": check_r06_amount_words,
    "R07": check_r07_date_logic,
    "R08": check_r08_expense_standard,
    "R09": check_r09_supplier_blacklist,
    "R10": check_r10_contract_payment,
}
