"""单据工作流执行与查询接口。"""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.core.llm import LLMClient, get_llm_client
from app.db.session import get_db
from app.models.document import Document
from app.schemas.workflow import (
    ReviewTaskDetailRead,
    WorkflowDetailRead,
    WorkflowLogRead,
    WorkflowRunRead,
)
from app.workflow.graph import WorkflowRunResult, run_workflow
from app.workflow.service import (
    WorkflowConflictError,
    WorkflowNotFoundError,
    WorkflowUnsupportedTypeError,
    get_workflow_detail,
)

router = APIRouter(prefix="/api/v1/documents", tags=["workflow"])


@router.post("/{document_id}/workflow/run", response_model=WorkflowRunRead, summary="执行单据自动审核工作流")
def run_document_workflow(
    document_id: str,
    db: Session = Depends(get_db),
    llm: LLMClient = Depends(get_llm_client),
) -> WorkflowRunResult:
    """执行抽取 -> 审核 -> 自动归档/转人工/驳回，状态与日志全程落库。"""
    try:
        return run_workflow(db, document_id, llm)
    except WorkflowNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except WorkflowUnsupportedTypeError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    except WorkflowConflictError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc


@router.get("/{document_id}/workflow", response_model=WorkflowDetailRead, summary="查询单据工作流状态与操作日志")
def get_document_workflow(document_id: str, db: Session = Depends(get_db)) -> WorkflowDetailRead:
    """返回当前工作流状态、最新复核任务以及完整操作日志时间线。"""
    document = db.get(Document, document_id)
    if document is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="单据不存在")
    latest_task, logs = get_workflow_detail(db, document)
    return WorkflowDetailRead(
        document_id=document.id,
        workflow_status=document.workflow_status,
        archived_at=document.archived_at,
        latest_review_task=ReviewTaskDetailRead.model_validate(latest_task) if latest_task is not None else None,
        logs=[WorkflowLogRead.model_validate(log) for log in logs],
    )
