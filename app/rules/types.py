"""规则引擎公共类型。"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from typing import Any

from sqlalchemy.orm import Session

from app.models.document import Document


@dataclass
class RuleContext:
    """规则执行上下文。"""

    document: Document
    db: Session | None = None
    as_of_date: date = field(default_factory=date.today)


@dataclass
class RuleOutcome:
    """单条规则检查结果，status 取值 passed / failed / skipped。"""

    status: str
    message: str
    details: dict[str, Any] = field(default_factory=dict)

    @classmethod
    def passed(cls, message: str = "检查通过", **details: Any) -> "RuleOutcome":
        return cls(status="passed", message=message, details=details)

    @classmethod
    def failed(cls, message: str, **details: Any) -> "RuleOutcome":
        return cls(status="failed", message=message, details=details)

    @classmethod
    def skipped(cls, message: str, **details: Any) -> "RuleOutcome":
        return cls(status="skipped", message=message, details=details)
