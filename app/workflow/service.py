"""工作流状态转换、操作日志与人工复核服务。"""

from __future__ import annotations

from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.document import Document, utcnow
from app.models.rule import AuditResult
from app.models.workflow import REVIEW_TASK_STATUSES, ManualReviewTask, WorkflowLog

WORKFLOW_DOC_TYPES = ("invoice", "expense_report", "contract_payment")
LOCKED_WORKFLOW_STATUSES = ("pending_review", "archived", "rejected")
RUNNABLE_WORKFLOW_STATUSES = ("parsed", "extraction_failed", "extracted")


class WorkflowError(RuntimeError):
    """工作流相关错误。"""


class WorkflowNotFoundError(WorkflowError):
    """工作流关联单据不存在。"""


class WorkflowConflictError(WorkflowError):
    """单据或复核任务当前状态不允许执行操作。"""


class WorkflowUnsupportedTypeError(WorkflowError):
    """单据类型不支持执行工作流。"""


class WorkflowTaskNotFoundError(WorkflowError):
    """人工复核任务不存在。"""


def add_workflow_log(
    db: Session,
    document_id: str,
    action: str,
    *,
    from_status: str | None = None,
    to_status: str | None = None,
    operator: str = "system",
    comment: str | None = None,
    details: dict[str, Any] | None = None,
) -> WorkflowLog:
    """新增一条操作日志并立即 flush，保证日志顺序与时间戳稳定。"""
    log = WorkflowLog(
        document_id=document_id,
        action=action,
        from_status=from_status,
        to_status=to_status,
        operator=operator,
        comment=comment,
        details=details,
    )
    db.add(log)
    db.flush()
    return log


def _apply_transition(
    db: Session,
    document: Document,
    to_status: str,
    *,
    action: str,
    operator: str = "system",
    comment: str | None = None,
    details: dict[str, Any] | None = None,
) -> WorkflowLog:
    from_status = document.workflow_status
    document.workflow_status = to_status
    if to_status == "archived":
        if document.archived_at is None:
            document.archived_at = utcnow()
    else:
        document.archived_at = None
    return add_workflow_log(
        db,
        document.id,
        action,
        from_status=from_status,
        to_status=to_status,
        operator=operator,
        comment=comment,
        details=details,
    )


def ensure_workflow_can_run(document: Document) -> None:
    """校验单据是否允许发起自动审核工作流。"""
    if document.doc_type not in WORKFLOW_DOC_TYPES:
        raise WorkflowUnsupportedTypeError(f"不支持执行工作流的单据类型：{document.doc_type}")
    if document.workflow_status == "parse_failed":
        raise WorkflowConflictError("单据解析失败，无法执行工作流")
    if document.workflow_status == "uploaded":
        raise WorkflowConflictError("单据尚未完成解析，无法执行工作流")
    if document.workflow_status in LOCKED_WORKFLOW_STATUSES:
        raise WorkflowConflictError("单据已处于待复核或终态，不能重复执行工作流")
    if document.workflow_status not in RUNNABLE_WORKFLOW_STATUSES:
        raise WorkflowConflictError(f"单据当前工作流状态不允许执行工作流：{document.workflow_status}")


def ensure_extraction_allowed(document: Document) -> None:
    """人工复核或终态单据禁止重新抽取，避免破坏已归档/待复核结果。"""
    if document.workflow_status in LOCKED_WORKFLOW_STATUSES:
        raise WorkflowConflictError("单据已进入人工复核或终态，不能重新抽取")


def record_upload_result(db: Session, document: Document) -> None:
    """记录上传与解析状态：uploaded -> parsed / parse_failed。"""
    if not document.workflow_status:
        document.workflow_status = "uploaded"
    add_workflow_log(
        db,
        document.id,
        "upload",
        from_status=None,
        to_status="uploaded",
        details={"filename": document.original_filename, "doc_type": document.doc_type},
    )
    if document.status == "parse_failed":
        _apply_transition(db, document, "parse_failed", action="parse_failed", comment=document.parse_error)
    elif document.status == "parsed":
        _apply_transition(db, document, "parsed", action="parse_succeeded")
    db.commit()
    db.refresh(document)


def record_extraction_result(db: Session, document: Document) -> None:
    """记录抽取结果：parsed -> extracted / extraction_failed。"""
    ensure_extraction_allowed(document)
    if document.extraction_status == "succeeded":
        meta = document.extraction_meta or {}
        _apply_transition(
            db,
            document,
            "extracted",
            action="extract_succeeded",
            details={"confidence": document.extraction_confidence, "model": meta.get("model")},
        )
    else:
        _apply_transition(
            db,
            document,
            "extraction_failed",
            action="extract_failed",
            comment=document.extraction_error,
        )
    db.commit()
    db.refresh(document)


def _cancel_pending_tasks(db: Session, document: Document) -> None:
    """重新审核产生新结论前，关闭旧的待复核任务并记录日志。"""
    pending_tasks = list(
        db.execute(
            select(ManualReviewTask).where(
                ManualReviewTask.document_id == document.id,
                ManualReviewTask.status == "pending",
            )
        ).unique().scalars().all()
    )
    for task in pending_tasks:
        task.status = "cancelled"
        task.reviewer = "system"
        task.comment = "重新审核后原复核任务关闭"
        task.completed_at = utcnow()
        add_workflow_log(
            db,
            document.id,
            "review_task_cancelled",
            from_status=document.workflow_status,
            to_status=document.workflow_status,
            comment="重新审核后原复核任务关闭",
            details={"task_id": task.id},
        )


def mark_auto_approved(db: Session, document: Document, audit_result: AuditResult) -> None:
    """自动通过并归档。"""
    _cancel_pending_tasks(db, document)
    _apply_transition(
        db,
        document,
        "archived",
        action="auto_approved",
        comment="规则审核自动通过并归档",
        details={"audit_result_id": audit_result.id, "decision": audit_result.decision},
    )
    db.commit()
    db.refresh(document)


def mark_rejected(db: Session, document: Document, audit_result: AuditResult) -> None:
    """规则审核驳回并终止。"""
    _cancel_pending_tasks(db, document)
    _apply_transition(
        db,
        document,
        "rejected",
        action="rejected",
        comment="规则审核驳回",
        details={"audit_result_id": audit_result.id, "decision": audit_result.decision},
    )
    db.commit()
    db.refresh(document)


def create_manual_review_task(db: Session, document: Document, audit_result: AuditResult) -> ManualReviewTask:
    """转人工复核：更新单据状态、创建待复核任务并记录日志。"""
    _cancel_pending_tasks(db, document)
    _apply_transition(
        db,
        document,
        "pending_review",
        action="manual_review_requested",
        comment="规则审核转人工复核",
        details={"audit_result_id": audit_result.id, "decision": audit_result.decision},
    )
    task = ManualReviewTask(
        document_id=document.id,
        audit_result_id=audit_result.id,
        status="pending",
    )
    db.add(task)
    db.flush()
    add_workflow_log(
        db,
        document.id,
        "review_task_created",
        from_status="pending_review",
        to_status="pending_review",
        details={"task_id": task.id, "audit_result_id": audit_result.id},
    )
    db.commit()
    db.refresh(document)
    db.refresh(task)
    return task


def apply_audit_decision(db: Session, document: Document, audit_result: AuditResult) -> ManualReviewTask | None:
    """根据审核结论分发到归档、转人工或驳回分支。"""
    if audit_result.decision == "auto_approved":
        mark_auto_approved(db, document, audit_result)
        return None
    if audit_result.decision == "needs_manual_review":
        return create_manual_review_task(db, document, audit_result)
    if audit_result.decision == "rejected":
        mark_rejected(db, document, audit_result)
        return None
    raise ValueError(f"不支持的审核结论：{audit_result.decision}")


def list_review_tasks(
    db: Session,
    *,
    status: str | None = "pending",
    limit: int = 20,
    offset: int = 0,
) -> list[ManualReviewTask]:
    """按创建时间倒序查询人工复核任务。"""
    if status is not None and status not in REVIEW_TASK_STATUSES:
        raise ValueError(f"不支持的复核任务状态：{status}")
    stmt = select(ManualReviewTask).order_by(ManualReviewTask.created_at.desc())
    if status is not None:
        stmt = stmt.where(ManualReviewTask.status == status)
    stmt = stmt.offset(offset).limit(limit)
    return list(db.execute(stmt).unique().scalars().all())


def get_review_task(db: Session, task_id: str) -> ManualReviewTask | None:
    """按任务 ID 查询复核任务。"""
    return db.get(ManualReviewTask, task_id)


def decide_review_task(
    db: Session,
    task_id: str,
    *,
    action: str,
    reviewer: str | None = None,
    comment: str | None = None,
) -> ManualReviewTask:
    """提交人工复核决定：approve -> 归档；reject -> 驳回。"""
    task = db.get(ManualReviewTask, task_id)
    if task is None:
        raise WorkflowTaskNotFoundError("复核任务不存在")
    if task.status != "pending":
        raise WorkflowConflictError(f"复核任务已处理（当前状态：{task.status}），不能重复操作")
    document = db.get(Document, task.document_id)
    if document is None:
        raise WorkflowNotFoundError("复核任务关联的单据不存在")
    if document.workflow_status != "pending_review":
        raise WorkflowConflictError("单据当前工作流状态不允许人工复核")

    reviewer_name = (reviewer or "").strip() or "人工复核员"
    comment_text = (comment or "").strip() or None
    if action == "approve":
        task.status = "approved"
        task.reviewer = reviewer_name
        task.comment = comment_text
        task.completed_at = utcnow()
        _apply_transition(
            db,
            document,
            "archived",
            action="manual_approved",
            operator=reviewer_name,
            comment=comment_text or "人工复核通过",
            details={"task_id": task.id, "audit_result_id": task.audit_result_id},
        )
    elif action == "reject":
        if not comment_text:
            raise ValueError("驳回时必须填写复核意见")
        task.status = "rejected"
        task.reviewer = reviewer_name
        task.comment = comment_text
        task.completed_at = utcnow()
        _apply_transition(
            db,
            document,
            "rejected",
            action="manual_rejected",
            operator=reviewer_name,
            comment=comment_text,
            details={"task_id": task.id, "audit_result_id": task.audit_result_id},
        )
    else:
        raise ValueError(f"不支持的人工复核动作：{action}")
    db.commit()
    db.refresh(task)
    return task


def get_workflow_detail(db: Session, document: Document) -> tuple[ManualReviewTask | None, list[WorkflowLog]]:
    """返回单据最新复核任务与按时间升序排列的操作日志。"""
    latest_task = db.execute(
        select(ManualReviewTask)
        .where(ManualReviewTask.document_id == document.id)
        .order_by(ManualReviewTask.created_at.desc())
    ).unique().scalars().first()
    logs = list(
        db.execute(
            select(WorkflowLog)
            .where(WorkflowLog.document_id == document.id)
            .order_by(WorkflowLog.created_at.asc())
        ).scalars().all()
    )
    return latest_task, logs
