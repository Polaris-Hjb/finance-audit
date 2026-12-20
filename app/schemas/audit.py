"""审核结果与规则配置的接口模型。"""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field


class AuditRuleResultRead(BaseModel):
    """单条规则在某次审核中的执行结果。"""

    rule_code: str
    rule_name: str
    severity: str
    status: str
    message: str
    details: dict[str, Any] = Field(default_factory=dict)


class AuditResultRead(BaseModel):
    """单据审核结果及规则配置快照。"""

    model_config = ConfigDict(from_attributes=True)

    id: str
    document_id: str
    decision: str
    failed_count: int
    error_count: int
    warning_count: int
    passed_count: int
    skipped_count: int
    rule_results: list[AuditRuleResultRead]
    rules_snapshot: list[dict[str, Any]]
    created_at: datetime


class RuleRead(BaseModel):
    """审核规则配置。"""

    model_config = ConfigDict(from_attributes=True)

    id: int
    rule_code: str
    name: str
    description: str
    doc_types: list[str]
    severity: str
    enabled: bool
    params: dict[str, Any]
    created_at: datetime
    updated_at: datetime


class RuleUpdate(BaseModel):
    """允许调整的规则配置项。"""

    enabled: bool | None = None
    severity: Literal["error", "warning"] | None = None
    params: dict[str, Any] | None = None
