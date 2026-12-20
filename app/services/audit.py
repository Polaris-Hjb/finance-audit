"""审核业务服务：默认规则初始化、规则配置更新与审核执行。"""

from __future__ import annotations

from datetime import date
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.document import Document
from app.models.rule import AuditResult, AuditRule
from app.rules.defaults import DEFAULT_RULE_CONFIGS
from app.rules.engine import evaluate_document

AUDITABLE_DOC_TYPES = ("invoice", "expense_report", "contract_payment")


class AuditServiceError(RuntimeError):
    """审核服务相关错误。"""


class RuleNotFoundError(AuditServiceError):
    """规则编码不存在。"""


class AuditNotReadyError(AuditServiceError):
    """单据尚未成功抽取字段，无法审核。"""


class UnsupportedAuditDocTypeError(AuditServiceError):
    """单据类型不支持规则审核。"""


def ensure_default_rules(db: Session) -> list[AuditRule]:
    """补充缺失的默认规则配置并返回全部规则；已有配置不会被覆盖。"""
    existing_codes = set(db.execute(select(AuditRule.rule_code)).scalars().all())
    added = False
    for config in DEFAULT_RULE_CONFIGS:
        if config["rule_code"] not in existing_codes:
            db.add(AuditRule(**config))
            added = True
    if added:
        db.commit()
    return list(db.execute(select(AuditRule).order_by(AuditRule.rule_code)).scalars().all())


def update_rule(
    db: Session,
    rule_code: str,
    *,
    enabled: bool | None = None,
    severity: str | None = None,
    params: dict[str, Any] | None = None,
) -> AuditRule:
    """更新规则的启停、严重级别或阈值参数。"""
    ensure_default_rules(db)
    rule = db.execute(select(AuditRule).where(AuditRule.rule_code == rule_code)).scalar_one_or_none()
    if rule is None:
        raise RuleNotFoundError(f"审核规则不存在：{rule_code}")
    if severity is not None:
        if severity not in {"error", "warning"}:
            raise ValueError("severity 仅支持 error 或 warning")
        rule.severity = severity
    if enabled is not None:
        rule.enabled = enabled
    if params is not None:
        rule.params = params
    db.commit()
    db.refresh(rule)
    return rule


def audit_document(db: Session, document: Document, *, as_of_date: date | None = None) -> AuditResult:
    """对已抽取单据执行规则审核，并保存规则结果与规则配置快照。"""
    if document.doc_type not in AUDITABLE_DOC_TYPES:
        raise UnsupportedAuditDocTypeError(f"不支持审核的单据类型：{document.doc_type}")
    if document.extraction_status != "succeeded" or not document.extracted_fields:
        raise AuditNotReadyError("单据尚未成功抽取字段，无法审核")

    rules = ensure_default_rules(db)
    evaluation = evaluate_document(document, rules, db=db, as_of_date=as_of_date)
    result = AuditResult(
        document_id=document.id,
        decision=evaluation.decision,
        failed_count=evaluation.failed_count,
        error_count=evaluation.error_count,
        warning_count=evaluation.warning_count,
        passed_count=evaluation.passed_count,
        skipped_count=evaluation.skipped_count,
        rule_results=evaluation.rule_results,
        rules_snapshot=evaluation.rules_snapshot,
    )
    db.add(result)
    db.commit()
    db.refresh(result)
    return result


def get_latest_audit_result(db: Session, document_id: str) -> AuditResult | None:
    """返回单据最近一次审核结果。"""
    return db.execute(
        select(AuditResult)
        .where(AuditResult.document_id == document_id)
        .order_by(AuditResult.created_at.desc())
    ).scalars().first()
