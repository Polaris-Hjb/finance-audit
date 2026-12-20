"""工作流与人工复核接口模型。"""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.schemas.audit import AuditResultRead

ReviewTaskStatus = Literal["pending", "approved", "rejected", "cancelled"]


class WorkflowLogRead(BaseModel):
    """单据工作流操作日志。"""

    model_config = ConfigDict(from_attributes=True)

    id: str
    document_id: str
    action: str
    from_status: str | None = None
    to_status: str | None = None
    operator: str
    comment: str | None = None
    details: dict[str, Any] | None = None
    created_at: datetime


class ReviewDocumentRead(BaseModel):
    """复核任务关联的单据摘要。"""

    model_config = ConfigDict(from_attributes=True)

    id: str
    original_filename: str
    doc_type: str
    workflow_status: str
    extraction_confidence: float | None = None
    archived_at: datetime | None = None


class ReviewTaskRead(BaseModel):
    """人工复核任务列表项。"""

    model_config = ConfigDict(from_attributes=True)

    id: str
    document_id: str
    audit_result_id: str
    status: str
    reviewer: str | None = None
    comment: str | None = None
    created_at: datetime
    completed_at: datetime | None = None
    document: ReviewDocumentRead


class ReviewTaskDetailRead(ReviewTaskRead):
    """人工复核任务详情，附带审核结论与逐条规则结果。"""

    audit_result: AuditResultRead


class ReviewDecisionRequest(BaseModel):
    """提交人工复核决定。"""

    action: Literal["approve", "reject"]
    reviewer: str | None = Field(default=None, max_length=100)
    comment: str | None = Field(default=None, max_length=1000)

    @field_validator("reviewer", "comment", mode="before")
    @classmethod
    def _strip_text(cls, value: object) -> object:
        if isinstance(value, str):
            stripped = value.strip()
            return stripped or None
        return value

    @model_validator(mode="after")
    def _validate_reject_comment(self) -> "ReviewDecisionRequest":
        if self.action == "reject" and not self.comment:
            raise ValueError("驳回时必须填写复核意见")
        return self


class WorkflowRunRead(BaseModel):
    """执行工作流后的结果摘要。"""

    model_config = ConfigDict(from_attributes=True)

    document_id: str
    workflow_status: str
    audit_decision: str | None = None
    review_task_id: str | None = None
    message: str = ""


class WorkflowDetailRead(BaseModel):
    """单据当前工作流状态、最新复核任务与完整操作日志。"""

    document_id: str
    workflow_status: str
    archived_at: datetime | None = None
    latest_review_task: ReviewTaskDetailRead | None = None
    logs: list[WorkflowLogRead] = Field(default_factory=list)
