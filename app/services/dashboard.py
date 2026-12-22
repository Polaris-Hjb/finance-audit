"""数据看板统计服务：聚合单据、审核、复核、抽取与问答指标。"""

from __future__ import annotations

from collections import Counter

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models.document import DOC_TYPES, WORKFLOW_STATUSES, Document
from app.models.qa import QaLog
from app.models.rule import AUDIT_DECISIONS, AuditResult, AuditRule
from app.models.workflow import REVIEW_TASK_STATUSES, ManualReviewTask
from app.schemas.dashboard import (
    DashboardAuditStats,
    DashboardDocumentStats,
    DashboardExtractionStats,
    DashboardRagStats,
    DashboardReviewStats,
    DashboardRuleStats,
    DashboardSummaryRead,
)
from app.services.audit import ensure_default_rules


def _round_optional(value: float | None, digits: int = 2) -> float | None:
    return round(float(value), digits) if value is not None else None


def get_dashboard_summary(db: Session) -> DashboardSummaryRead:
    """汇总看板指标：单据状态、审核结果、人工任务、抽取与 RAG 耗时/Token。"""
    ensure_default_rules(db)

    workflow_counts: Counter[str] = Counter()
    doc_type_counts: Counter[str] = Counter()
    extraction_succeeded = 0
    extraction_failed = 0
    confidences: list[float] = []
    extraction_prompt_tokens = 0
    extraction_completion_tokens = 0
    extraction_latencies: list[float] = []

    document_rows = db.execute(
        select(
            Document.workflow_status,
            Document.doc_type,
            Document.extraction_status,
            Document.extraction_confidence,
            Document.extraction_meta,
        )
    ).all()
    for workflow_status, doc_type, extraction_status, confidence, meta in document_rows:
        workflow_counts[workflow_status or "uploaded"] += 1
        doc_type_counts[doc_type or "unknown"] += 1
        if extraction_status == "succeeded":
            extraction_succeeded += 1
        elif extraction_status == "failed":
            extraction_failed += 1
        if confidence is not None:
            confidences.append(float(confidence))
        if isinstance(meta, dict):
            extraction_prompt_tokens += int(meta.get("prompt_tokens") or 0)
            extraction_completion_tokens += int(meta.get("completion_tokens") or 0)
            latency = meta.get("latency_ms")
            if latency is not None:
                extraction_latencies.append(float(latency))

    # 审核结论分布按每张单据最新一次审核结果统计，避免重新审核造成重复计数
    ranked_audits = select(
        AuditResult.document_id.label("document_id"),
        AuditResult.decision.label("decision"),
        func.row_number()
        .over(
            partition_by=AuditResult.document_id,
            order_by=(AuditResult.created_at.desc(), AuditResult.id.desc()),
        )
        .label("row_number"),
    ).subquery()
    decision_counts: Counter[str] = Counter(
        dict(
            db.execute(
                select(ranked_audits.c.decision, func.count())
                .where(ranked_audits.c.row_number == 1)
                .group_by(ranked_audits.c.decision)
            ).all()
        )
    )
    review_counts: Counter[str] = Counter(
        dict(
            db.execute(
                select(ManualReviewTask.status, func.count()).group_by(ManualReviewTask.status)
            ).all()
        )
    )
    rule_enabled_rows = db.execute(select(AuditRule.enabled)).scalars().all()
    enabled_rules = sum(1 for enabled in rule_enabled_rows if enabled)

    total_questions = int(db.scalar(select(func.count()).select_from(QaLog)) or 0)
    refused_count = int(
        db.scalar(select(func.count()).select_from(QaLog).where(QaLog.refused.is_(True))) or 0
    )
    rag_prompt_tokens = int(db.scalar(select(func.coalesce(func.sum(QaLog.prompt_tokens), 0))) or 0)
    rag_completion_tokens = int(
        db.scalar(select(func.coalesce(func.sum(QaLog.completion_tokens), 0))) or 0
    )
    avg_rag_latency = db.scalar(select(func.avg(QaLog.latency_ms)).where(QaLog.attempts > 0))
    avg_top_score = db.scalar(select(func.avg(QaLog.top_score)))

    return DashboardSummaryRead(
        documents=DashboardDocumentStats(
            total=sum(workflow_counts.values()),
            by_workflow_status={status: workflow_counts.get(status, 0) for status in WORKFLOW_STATUSES},
            by_doc_type={doc_type: doc_type_counts.get(doc_type, 0) for doc_type in DOC_TYPES},
        ),
        reviews=DashboardReviewStats(
            total=sum(review_counts.values()),
            pending=review_counts.get("pending", 0),
            approved=review_counts.get("approved", 0),
            rejected=review_counts.get("rejected", 0),
            cancelled=review_counts.get("cancelled", 0),
        ),
        extraction=DashboardExtractionStats(
            succeeded=extraction_succeeded,
            failed=extraction_failed,
            avg_confidence=_round_optional(
                sum(confidences) / len(confidences) if confidences else None, 4
            ),
            total_prompt_tokens=extraction_prompt_tokens,
            total_completion_tokens=extraction_completion_tokens,
            avg_latency_ms=_round_optional(
                sum(extraction_latencies) / len(extraction_latencies) if extraction_latencies else None
            ),
        ),
        audit=DashboardAuditStats(
            total=sum(decision_counts.values()),
            auto_approved=decision_counts.get("auto_approved", 0),
            needs_manual_review=decision_counts.get("needs_manual_review", 0),
            rejected=decision_counts.get("rejected", 0),
        ),
        rag=DashboardRagStats(
            total_questions=total_questions,
            refused_count=refused_count,
            refusal_rate=round(refused_count / total_questions, 4) if total_questions else 0.0,
            avg_latency_ms=_round_optional(avg_rag_latency),
            total_prompt_tokens=rag_prompt_tokens,
            total_completion_tokens=rag_completion_tokens,
            avg_top_score=_round_optional(avg_top_score, 4),
        ),
        rules=DashboardRuleStats(
            total=len(rule_enabled_rows),
            enabled=enabled_rules,
            disabled=len(rule_enabled_rows) - enabled_rules,
        ),
    )
