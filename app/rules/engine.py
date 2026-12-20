"""规则审核引擎：按配置依次执行规则并汇总审核结论。"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import date
from typing import Any

from sqlalchemy.orm import Session

from app.models.document import Document
from app.models.rule import AuditRule
from app.rules.checks import RULE_CHECKS
from app.rules.types import RuleContext, RuleOutcome

logger = logging.getLogger(__name__)

DECISION_AUTO_APPROVED = "auto_approved"
DECISION_NEEDS_MANUAL_REVIEW = "needs_manual_review"
DECISION_REJECTED = "rejected"


@dataclass
class AuditEvaluation:
    """一次规则审核的汇总结果。"""

    decision: str
    rule_results: list[dict[str, Any]]
    rules_snapshot: list[dict[str, Any]]
    failed_count: int
    error_count: int
    warning_count: int
    passed_count: int
    skipped_count: int


def evaluate_document(
    document: Document,
    rule_configs: list[AuditRule],
    *,
    db: Session | None = None,
    as_of_date: date | None = None,
) -> AuditEvaluation:
    """按规则编码顺序执行规则；error 失败判驳回，warning 失败判转人工，全部通过判自动通过。"""
    context = RuleContext(document=document, db=db, as_of_date=as_of_date or date.today())
    fields = document.extracted_fields or {}
    meta = document.extraction_meta or {}
    ordered_rules = sorted(rule_configs, key=lambda rule: rule.rule_code)

    rules_snapshot: list[dict[str, Any]] = []
    rule_results: list[dict[str, Any]] = []
    for rule in ordered_rules:
        rules_snapshot.append(
            {
                "rule_code": rule.rule_code,
                "name": rule.name,
                "description": rule.description,
                "doc_types": list(rule.doc_types or []),
                "severity": rule.severity,
                "enabled": bool(rule.enabled),
                "params": rule.params or {},
            }
        )
        base = {
            "rule_code": rule.rule_code,
            "rule_name": rule.name,
            "severity": rule.severity,
        }
        if not rule.enabled:
            rule_results.append({**base, "status": "skipped", "message": "规则已停用", "details": {}})
            continue
        if document.doc_type not in (rule.doc_types or []):
            rule_results.append(
                {**base, "status": "skipped", "message": "不适用于当前单据类型", "details": {}}
            )
            continue
        check = RULE_CHECKS.get(rule.rule_code)
        if check is None:
            rule_results.append(
                {
                    **base,
                    "severity": "warning",
                    "status": "failed",
                    "message": f"规则 {rule.rule_code} 暂无实现",
                    "details": {},
                }
            )
            continue
        try:
            outcome: RuleOutcome = check(document.doc_type, fields, meta, rule.params or {}, context)
        except Exception as exc:  # 规则实现异常时降级为失败，避免影响其他规则
            logger.exception("执行审核规则 %s 失败", rule.rule_code)
            outcome = RuleOutcome.failed(f"规则执行异常：{exc}")
        rule_results.append(
            {
                **base,
                "status": outcome.status,
                "message": outcome.message,
                "details": outcome.details,
            }
        )

    failed_results = [result for result in rule_results if result["status"] == "failed"]
    error_count = sum(1 for result in failed_results if result["severity"] == "error")
    warning_count = sum(1 for result in failed_results if result["severity"] != "error")
    if error_count > 0:
        decision = DECISION_REJECTED
    elif warning_count > 0:
        decision = DECISION_NEEDS_MANUAL_REVIEW
    else:
        decision = DECISION_AUTO_APPROVED

    return AuditEvaluation(
        decision=decision,
        rule_results=rule_results,
        rules_snapshot=rules_snapshot,
        failed_count=len(failed_results),
        error_count=error_count,
        warning_count=warning_count,
        passed_count=sum(1 for result in rule_results if result["status"] == "passed"),
        skipped_count=sum(1 for result in rule_results if result["status"] == "skipped"),
    )
