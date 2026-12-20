"""基于 LangGraph 的单据自动审核工作流状态机。"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, TypedDict

from langgraph.graph import END, START, StateGraph
from sqlalchemy.orm import Session

from app.core.llm import LLMClient
from app.models.document import Document
from app.models.rule import AuditResult
from app.services.audit import AuditServiceError, audit_document
from app.services.extraction import ExtractionError, extract_document
from app.workflow import service as workflow_service


class WorkflowState(TypedDict, total=False):
    """LangGraph 在工作流各节点之间传递的状态。"""

    document_id: str
    extraction_ok: bool
    audit_result_id: str | None
    audit_decision: str | None
    workflow_status: str
    review_task_id: str | None
    message: str


@dataclass
class WorkflowRunResult:
    """工作流执行结果摘要。"""

    document_id: str
    workflow_status: str
    audit_decision: str | None = None
    review_task_id: str | None = None
    message: str = ""


def build_workflow_graph(db: Session, llm: LLMClient):
    """构建单据工作流图：抽取 -> 审核 -> 自动归档/转人工/驳回。"""

    def extract_node(state: WorkflowState) -> dict[str, Any]:
        document = db.get(Document, state["document_id"])
        if document is None:
            return {"extraction_ok": False, "workflow_status": "", "message": "单据不存在"}

        already_extracted = document.extraction_status == "succeeded" and bool(document.extracted_fields)
        if not already_extracted:
            try:
                extract_document(db, document, llm)
            except ExtractionError:
                # extract_document 已将失败状态与原因写入单据
                pass
            db.refresh(document)
            workflow_service.record_extraction_result(db, document)
        elif document.workflow_status != "extracted":
            workflow_service.record_extraction_result(db, document)

        db.refresh(document)
        extraction_ok = document.extraction_status == "succeeded" and bool(document.extracted_fields)
        return {
            "extraction_ok": extraction_ok,
            "workflow_status": document.workflow_status,
            "message": "" if extraction_ok else (document.extraction_error or "字段抽取失败"),
        }

    def route_after_extract(state: WorkflowState) -> str:
        return "audit" if state.get("extraction_ok") else "end"

    def audit_node(state: WorkflowState) -> dict[str, Any]:
        document = db.get(Document, state["document_id"])
        if document is None:
            return {"audit_result_id": None, "audit_decision": None, "message": "单据不存在"}
        try:
            audit_result = audit_document(db, document)
        except AuditServiceError as exc:
            return {"audit_result_id": None, "audit_decision": None, "message": str(exc)}
        return {
            "audit_result_id": audit_result.id,
            "audit_decision": audit_result.decision,
            "message": "",
        }

    def route_after_audit(state: WorkflowState) -> str:
        decision = state.get("audit_decision")
        if decision == "auto_approved":
            return "auto_approved"
        if decision == "needs_manual_review":
            return "manual_review"
        if decision == "rejected":
            return "rejected"
        return "end"

    def finalize_auto_approved_node(state: WorkflowState) -> dict[str, Any]:
        document = db.get(Document, state["document_id"])
        audit_result = db.get(AuditResult, state["audit_result_id"])
        if document is None or audit_result is None:
            return {"workflow_status": state.get("workflow_status", ""), "message": "审核结果不存在"}
        workflow_service.mark_auto_approved(db, document, audit_result)
        db.refresh(document)
        return {
            "workflow_status": document.workflow_status,
            "review_task_id": None,
            "message": "规则审核自动通过并归档",
        }

    def finalize_manual_review_node(state: WorkflowState) -> dict[str, Any]:
        document = db.get(Document, state["document_id"])
        audit_result = db.get(AuditResult, state["audit_result_id"])
        if document is None or audit_result is None:
            return {"workflow_status": state.get("workflow_status", ""), "message": "审核结果不存在"}
        task = workflow_service.create_manual_review_task(db, document, audit_result)
        db.refresh(document)
        return {
            "workflow_status": document.workflow_status,
            "review_task_id": task.id,
            "message": "规则审核转人工复核，已创建复核任务",
        }

    def finalize_rejected_node(state: WorkflowState) -> dict[str, Any]:
        document = db.get(Document, state["document_id"])
        audit_result = db.get(AuditResult, state["audit_result_id"])
        if document is None or audit_result is None:
            return {"workflow_status": state.get("workflow_status", ""), "message": "审核结果不存在"}
        workflow_service.mark_rejected(db, document, audit_result)
        db.refresh(document)
        return {
            "workflow_status": document.workflow_status,
            "review_task_id": None,
            "message": "规则审核驳回",
        }

    builder = StateGraph(WorkflowState)
    builder.add_node("extract", extract_node)
    builder.add_node("audit", audit_node)
    builder.add_node("finalize_auto_approved", finalize_auto_approved_node)
    builder.add_node("finalize_manual_review", finalize_manual_review_node)
    builder.add_node("finalize_rejected", finalize_rejected_node)

    builder.add_edge(START, "extract")
    builder.add_conditional_edges("extract", route_after_extract, {"audit": "audit", "end": END})
    builder.add_conditional_edges(
        "audit",
        route_after_audit,
        {
            "auto_approved": "finalize_auto_approved",
            "manual_review": "finalize_manual_review",
            "rejected": "finalize_rejected",
            "end": END,
        },
    )
    builder.add_edge("finalize_auto_approved", END)
    builder.add_edge("finalize_manual_review", END)
    builder.add_edge("finalize_rejected", END)
    return builder.compile()


def run_workflow(db: Session, document_id: str, llm: LLMClient) -> WorkflowRunResult:
    """校验状态后执行 LangGraph 工作流并返回摘要。"""
    document = db.get(Document, document_id)
    if document is None:
        raise workflow_service.WorkflowNotFoundError("单据不存在")
    workflow_service.ensure_workflow_can_run(document)

    graph = build_workflow_graph(db, llm)
    final_state = graph.invoke({"document_id": document_id})
    db.expire_all()
    latest_document = db.get(Document, document_id)
    workflow_status = final_state.get("workflow_status") or (
        latest_document.workflow_status if latest_document is not None else ""
    )
    return WorkflowRunResult(
        document_id=document_id,
        workflow_status=workflow_status,
        audit_decision=final_state.get("audit_decision"),
        review_task_id=final_state.get("review_task_id"),
        message=final_state.get("message") or "",
    )
