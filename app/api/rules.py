"""审核规则配置接口。"""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.models.rule import AuditRule
from app.schemas.audit import RuleRead, RuleUpdate
from app.services.audit import RuleNotFoundError, ensure_default_rules, update_rule

router = APIRouter(prefix="/api/v1/rules", tags=["rules"])


@router.get("", response_model=list[RuleRead], summary="查询审核规则配置")
def list_rules(db: Session = Depends(get_db)) -> list[AuditRule]:
    """返回全部审核规则配置；首次调用会自动初始化默认 10 条规则。"""
    return ensure_default_rules(db)


@router.patch("/{rule_code}", response_model=RuleRead, summary="更新审核规则配置")
def update_rule_config(
    rule_code: str,
    payload: RuleUpdate,
    db: Session = Depends(get_db),
) -> AuditRule:
    """调整规则启停、严重级别或阈值参数，后续审核会使用新配置并保存快照。"""
    try:
        return update_rule(
            db,
            rule_code,
            enabled=payload.enabled,
            severity=payload.severity,
            params=payload.params,
        )
    except RuleNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
