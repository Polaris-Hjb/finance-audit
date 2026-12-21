"""数据看板统计响应模型。"""

from __future__ import annotations

from pydantic import BaseModel, Field


class DashboardDocumentStats(BaseModel):
    total: int = 0
    by_workflow_status: dict[str, int] = Field(default_factory=dict)
    by_doc_type: dict[str, int] = Field(default_factory=dict)


class DashboardReviewStats(BaseModel):
    total: int = 0
    pending: int = 0
    approved: int = 0
    rejected: int = 0
    cancelled: int = 0


class DashboardExtractionStats(BaseModel):
    succeeded: int = 0
    failed: int = 0
    avg_confidence: float | None = None
    total_prompt_tokens: int = 0
    total_completion_tokens: int = 0
    avg_latency_ms: float | None = None


class DashboardAuditStats(BaseModel):
    total: int = 0
    auto_approved: int = 0
    needs_manual_review: int = 0
    rejected: int = 0


class DashboardRagStats(BaseModel):
    total_questions: int = 0
    refused_count: int = 0
    refusal_rate: float = 0.0
    avg_latency_ms: float | None = None
    total_prompt_tokens: int = 0
    total_completion_tokens: int = 0
    avg_top_score: float | None = None


class DashboardRuleStats(BaseModel):
    total: int = 0
    enabled: int = 0
    disabled: int = 0


class DashboardSummaryRead(BaseModel):
    """数据看板汇总统计。"""

    documents: DashboardDocumentStats
    reviews: DashboardReviewStats
    extraction: DashboardExtractionStats
    audit: DashboardAuditStats
    rag: DashboardRagStats
    rules: DashboardRuleStats
