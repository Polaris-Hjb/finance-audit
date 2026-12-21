"""数据看板统计接口。"""

from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.schemas.dashboard import DashboardSummaryRead
from app.services.dashboard import get_dashboard_summary

router = APIRouter(prefix="/api/v1/dashboard", tags=["dashboard"])


@router.get("/summary", response_model=DashboardSummaryRead, summary="查询数据看板统计")
def dashboard_summary(db: Session = Depends(get_db)) -> DashboardSummaryRead:
    """返回单据状态、审核结论、人工任务、抽取耗时/Token 与制度问答统计。"""
    return get_dashboard_summary(db)
