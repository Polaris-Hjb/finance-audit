"""人工复核任务查询与决策接口。"""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.models.workflow import ManualReviewTask
from app.schemas.workflow import (
    ReviewDecisionRequest,
    ReviewTaskDetailRead,
    ReviewTaskRead,
    ReviewTaskStatus,
)
from app.workflow.service import (
    WorkflowConflictError,
    WorkflowTaskNotFoundError,
    decide_review_task,
    get_review_task,
    list_review_tasks,
)

router = APIRouter(prefix="/api/v1/reviews", tags=["reviews"])


@router.get("/tasks", response_model=list[ReviewTaskRead], summary="查询人工复核任务列表")
def list_tasks(
    status_filter: ReviewTaskStatus | None = Query(default="pending", alias="status"),
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
) -> list[ManualReviewTask]:
    """默认返回待复核任务，可按状态筛选并分页。"""
    return list_review_tasks(db, status=status_filter, limit=limit, offset=offset)


@router.get("/tasks/{task_id}", response_model=ReviewTaskDetailRead, summary="查询人工复核任务详情")
def get_task(task_id: str, db: Session = Depends(get_db)) -> ManualReviewTask:
    """返回任务、单据摘要以及对应的审核结论和逐条规则命中结果。"""
    task = get_review_task(db, task_id)
    if task is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="复核任务不存在")
    return task


@router.post("/tasks/{task_id}/decision", response_model=ReviewTaskDetailRead, summary="提交人工复核决定")
def submit_decision(
    task_id: str,
    payload: ReviewDecisionRequest,
    db: Session = Depends(get_db),
) -> ManualReviewTask:
    """approve 表示复核通过并归档，reject 表示复核驳回且必须填写意见。"""
    try:
        return decide_review_task(
            db,
            task_id,
            action=payload.action,
            reviewer=payload.reviewer,
            comment=payload.comment,
        )
    except WorkflowTaskNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except WorkflowConflictError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
