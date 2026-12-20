"""工作流状态转换、LangGraph 编排与人工复核服务测试。"""

from __future__ import annotations

import json
from datetime import date

import pytest
from sqlalchemy import select
from sqlalchemy.orm import sessionmaker

from app.core.llm import LLMError, LLMResponse
from app.models.document import Document
from app.models.rule import AuditResult
from app.models.workflow import ManualReviewTask, WorkflowLog
from app.services.audit import audit_document, update_rule
from app.workflow import service as wf
from app.workflow.graph import run_workflow
from tests.test_rules import (
    expense_anomaly_fields,
    invoice_anomaly_fields,
    invoice_normal_fields,
)

AS_OF_DATE = date(2026, 12, 21)


class FakeWorkflowLLM:
    def __init__(self, fields: dict | None = None, error: Exception | None = None):
        self.content = (
            json.dumps(
                {
                    "fields": fields or {},
                    "confidence": 0.98,
                    "field_confidence": {"total_amount": 0.99},
                    "missing_fields": [],
                    "notes": [],
                },
                ensure_ascii=False,
            )
            if error is None
            else ""
        )
        self.error = error
        self.calls = 0

    def chat(self, messages, *, temperature: float = 0.0, response_format=None) -> LLMResponse:
        self.calls += 1
        if self.error is not None:
            raise self.error
        return LLMResponse(
            content=self.content,
            model="fake-workflow-model",
            prompt_tokens=10,
            completion_tokens=5,
            latency_ms=100,
        )


def make_session(db_engine):
    return sessionmaker(bind=db_engine, autoflush=False, expire_on_commit=False)()


def create_document(
    db,
    doc_type: str = "invoice",
    *,
    workflow_status: str = "parsed",
    status: str = "parsed",
    fields: dict | None = None,
    extraction_status: str | None = None,
    parse_error: str | None = None,
) -> Document:
    document = Document(
        doc_type=doc_type,
        original_filename=f"{doc_type}.pdf",
        stored_path="demo.pdf",
        file_ext=".pdf",
        file_size=128,
        sha256="c" * 64,
        status=status,
        parse_result={"text": "测试单据原文"} if status == "parsed" else None,
        parse_error=parse_error,
        workflow_status=workflow_status,
        extraction_status=extraction_status,
        extracted_fields=fields,
        extraction_confidence=0.98 if extraction_status == "succeeded" else None,
        extraction_meta=(
            {"field_confidence": {"total_amount": 0.99}, "missing_fields": [], "notes": []}
            if extraction_status == "succeeded"
            else None
        ),
    )
    db.add(document)
    db.commit()
    db.refresh(document)
    return document


def log_actions(db, document_id: str) -> list[str]:
    return list(
        db.execute(
            select(WorkflowLog.action)
            .where(WorkflowLog.document_id == document_id)
            .order_by(WorkflowLog.created_at.asc())
        ).scalars().all()
    )


def test_record_upload_result_sets_parsed_or_failed_and_logs(db_engine) -> None:
    with make_session(db_engine) as db:
        parsed_doc = create_document(db, workflow_status="uploaded")
        wf.record_upload_result(db, parsed_doc)
        db.refresh(parsed_doc)
        assert parsed_doc.workflow_status == "parsed"
        actions = log_actions(db, parsed_doc.id)
        assert actions == ["upload", "parse_succeeded"]
        logs = list(
            db.execute(
                select(WorkflowLog)
                .where(WorkflowLog.document_id == parsed_doc.id)
                .order_by(WorkflowLog.created_at.asc())
            ).scalars().all()
        )
        assert logs[0].from_status is None and logs[0].to_status == "uploaded"
        assert logs[1].from_status == "uploaded" and logs[1].to_status == "parsed"

        failed_doc = create_document(db, workflow_status="uploaded", status="parse_failed", parse_error="扫描件")
        wf.record_upload_result(db, failed_doc)
        db.refresh(failed_doc)
        assert failed_doc.workflow_status == "parse_failed"
        assert log_actions(db, failed_doc.id) == ["upload", "parse_failed"]
        failed_log = db.execute(
            select(WorkflowLog).where(
                WorkflowLog.document_id == failed_doc.id, WorkflowLog.action == "parse_failed"
            )
        ).scalar_one()
        assert failed_log.comment == "扫描件"


def test_record_extraction_result_success_failure_and_lock(db_engine) -> None:
    with make_session(db_engine) as db:
        success_doc = create_document(
            db,
            workflow_status="parsed",
            extraction_status="succeeded",
            fields=invoice_normal_fields(),
        )
        wf.record_extraction_result(db, success_doc)
        db.refresh(success_doc)
        assert success_doc.workflow_status == "extracted"
        assert log_actions(db, success_doc.id) == ["extract_succeeded"]

        failed_doc = create_document(db, workflow_status="parsed")
        failed_doc.extraction_status = "failed"
        failed_doc.extraction_error = "模型超时"
        db.commit()
        wf.record_extraction_result(db, failed_doc)
        db.refresh(failed_doc)
        assert failed_doc.workflow_status == "extraction_failed"
        assert log_actions(db, failed_doc.id) == ["extract_failed"]

        archived_doc = create_document(
            db,
            workflow_status="archived",
            extraction_status="succeeded",
            fields=invoice_normal_fields(),
        )
        with pytest.raises(wf.WorkflowConflictError, match="不能重新抽取"):
            wf.record_extraction_result(db, archived_doc)


def test_apply_audit_decision_covers_all_branches(db_engine) -> None:
    with make_session(db_engine) as db:
        auto_doc = create_document(
            db,
            "invoice",
            workflow_status="extracted",
            extraction_status="succeeded",
            fields=invoice_normal_fields(),
        )
        auto_result = audit_document(db, auto_doc, as_of_date=AS_OF_DATE)
        assert auto_result.decision == "auto_approved"
        assert wf.apply_audit_decision(db, auto_doc, auto_result) is None
        db.refresh(auto_doc)
        assert auto_doc.workflow_status == "archived"
        assert auto_doc.archived_at is not None
        assert log_actions(db, auto_doc.id) == ["auto_approved"]

        review_doc = create_document(
            db,
            "expense_report",
            workflow_status="extracted",
            extraction_status="succeeded",
            fields=expense_anomaly_fields(),
        )
        review_result = audit_document(db, review_doc, as_of_date=AS_OF_DATE)
        assert review_result.decision == "needs_manual_review"
        task = wf.apply_audit_decision(db, review_doc, review_result)
        assert task is not None
        db.refresh(review_doc)
        assert review_doc.workflow_status == "pending_review"
        assert review_doc.archived_at is None
        assert task.status == "pending"
        assert task.audit_result_id == review_result.id
        assert log_actions(db, review_doc.id) == ["manual_review_requested", "review_task_created"]

        reject_doc = create_document(
            db,
            "invoice",
            workflow_status="extracted",
            extraction_status="succeeded",
            fields=invoice_anomaly_fields(),
        )
        reject_result = audit_document(db, reject_doc, as_of_date=AS_OF_DATE)
        assert reject_result.decision == "rejected"
        assert wf.apply_audit_decision(db, reject_doc, reject_result) is None
        db.refresh(reject_doc)
        assert reject_doc.workflow_status == "rejected"
        assert reject_doc.archived_at is None
        assert log_actions(db, reject_doc.id) == ["rejected"]


def test_decide_review_task_approve_reject_and_errors(db_engine) -> None:
    with make_session(db_engine) as db:
        doc = create_document(
            db,
            "expense_report",
            workflow_status="extracted",
            extraction_status="succeeded",
            fields=expense_anomaly_fields(),
        )
        result = audit_document(db, doc, as_of_date=AS_OF_DATE)
        task = wf.apply_audit_decision(db, doc, result)
        assert task is not None

        approved = wf.decide_review_task(db, task.id, action="approve", reviewer="王五", comment="材料齐全")
        assert approved.status == "approved"
        assert approved.reviewer == "王五"
        assert approved.comment == "材料齐全"
        assert approved.completed_at is not None
        db.refresh(doc)
        assert doc.workflow_status == "archived"
        assert doc.archived_at is not None
        logs = db.execute(
            select(WorkflowLog)
            .where(WorkflowLog.document_id == doc.id)
            .order_by(WorkflowLog.created_at.asc())
        ).scalars().all()
        assert logs[-1].action == "manual_approved"
        assert logs[-1].operator == "王五"
        assert logs[-1].from_status == "pending_review"
        assert logs[-1].to_status == "archived"

        with pytest.raises(wf.WorkflowConflictError, match="不能重复操作"):
            wf.decide_review_task(db, task.id, action="approve")
        with pytest.raises(wf.WorkflowTaskNotFoundError):
            wf.decide_review_task(db, "not-exists", action="approve")

        reject_doc = create_document(
            db,
            "expense_report",
            workflow_status="extracted",
            extraction_status="succeeded",
            fields=expense_anomaly_fields(),
        )
        reject_result = audit_document(db, reject_doc, as_of_date=AS_OF_DATE)
        reject_task = wf.apply_audit_decision(db, reject_doc, reject_result)
        assert reject_task is not None
        with pytest.raises(ValueError, match="驳回时必须填写复核意见"):
            wf.decide_review_task(db, reject_task.id, action="reject", comment="  ")

        rejected = wf.decide_review_task(db, reject_task.id, action="reject", comment="超标且无审批说明")
        assert rejected.status == "rejected"
        assert rejected.reviewer == "人工复核员"
        db.refresh(reject_doc)
        assert reject_doc.workflow_status == "rejected"
        assert log_actions(db, reject_doc.id)[-1] == "manual_rejected"


def test_reaudit_cancels_pending_task_and_rearchives(db_engine) -> None:
    with make_session(db_engine) as db:
        doc = create_document(
            db,
            "expense_report",
            workflow_status="extracted",
            extraction_status="succeeded",
            fields=expense_anomaly_fields(),
        )
        first_result = audit_document(db, doc, as_of_date=AS_OF_DATE)
        task = wf.apply_audit_decision(db, doc, first_result)
        assert task is not None and task.status == "pending"

        update_rule(db, "R08", enabled=False)
        second_result = audit_document(db, doc, as_of_date=AS_OF_DATE)
        assert second_result.decision == "auto_approved"
        assert wf.apply_audit_decision(db, doc, second_result) is None

        db.refresh(task)
        db.refresh(doc)
        assert task.status == "cancelled"
        assert task.completed_at is not None
        assert doc.workflow_status == "archived"
        actions = log_actions(db, doc.id)
        assert "review_task_cancelled" in actions
        assert actions[-1] == "auto_approved"


def test_ensure_workflow_can_run_guards() -> None:
    allowed = Document(doc_type="invoice", workflow_status="parsed")
    wf.ensure_workflow_can_run(allowed)

    with pytest.raises(wf.WorkflowUnsupportedTypeError):
        wf.ensure_workflow_can_run(Document(doc_type="unknown", workflow_status="parsed"))
    with pytest.raises(wf.WorkflowConflictError, match="解析失败"):
        wf.ensure_workflow_can_run(Document(doc_type="invoice", workflow_status="parse_failed"))
    with pytest.raises(wf.WorkflowConflictError, match="尚未完成解析"):
        wf.ensure_workflow_can_run(Document(doc_type="invoice", workflow_status="uploaded"))
    for status in ("pending_review", "archived", "rejected"):
        with pytest.raises(wf.WorkflowConflictError, match="不能重复执行工作流"):
            wf.ensure_workflow_can_run(Document(doc_type="invoice", workflow_status=status))


def test_run_workflow_auto_approves_and_archives(db_engine) -> None:
    llm = FakeWorkflowLLM(fields=invoice_normal_fields())
    with make_session(db_engine) as db:
        doc = create_document(db, workflow_status="parsed")
        result = run_workflow(db, doc.id, llm)

        assert result.workflow_status == "archived"
        assert result.audit_decision == "auto_approved"
        assert result.review_task_id is None
        assert "归档" in result.message
        db.refresh(doc)
        assert doc.workflow_status == "archived"
        assert doc.archived_at is not None
        assert doc.extraction_status == "succeeded"
        assert log_actions(db, doc.id) == ["extract_succeeded", "auto_approved"]
        assert llm.calls == 1

        with pytest.raises(wf.WorkflowConflictError, match="不能重复执行工作流"):
            run_workflow(db, doc.id, llm)


def test_run_workflow_manual_review_creates_pending_task(db_engine) -> None:
    llm = FakeWorkflowLLM(fields=expense_anomaly_fields())
    with make_session(db_engine) as db:
        doc = create_document(db, "expense_report", workflow_status="parsed")
        result = run_workflow(db, doc.id, llm)

        assert result.workflow_status == "pending_review"
        assert result.audit_decision == "needs_manual_review"
        assert result.review_task_id is not None
        task = db.get(ManualReviewTask, result.review_task_id)
        assert task is not None and task.status == "pending"
        db.refresh(doc)
        assert doc.workflow_status == "pending_review"
        assert log_actions(db, doc.id) == [
            "extract_succeeded",
            "manual_review_requested",
            "review_task_created",
        ]


def test_run_workflow_rejected_branch(db_engine) -> None:
    llm = FakeWorkflowLLM(fields=invoice_anomaly_fields())
    with make_session(db_engine) as db:
        doc = create_document(db, "invoice", workflow_status="parsed")
        result = run_workflow(db, doc.id, llm)

        assert result.workflow_status == "rejected"
        assert result.audit_decision == "rejected"
        assert result.review_task_id is None
        db.refresh(doc)
        assert doc.workflow_status == "rejected"
        assert log_actions(db, doc.id) == ["extract_succeeded", "rejected"]


def test_run_workflow_extraction_failure_and_retry(db_engine) -> None:
    failing_llm = FakeWorkflowLLM(error=LLMError("模拟 LLM 故障"))
    with make_session(db_engine) as db:
        doc = create_document(db, "invoice", workflow_status="parsed")
        first = run_workflow(db, doc.id, failing_llm)

        assert first.workflow_status == "extraction_failed"
        assert first.audit_decision is None
        assert first.review_task_id is None
        assert "模拟 LLM 故障" in first.message
        db.refresh(doc)
        assert doc.workflow_status == "extraction_failed"
        assert doc.extraction_status == "failed"
        assert log_actions(db, doc.id) == ["extract_failed"]
        assert db.execute(select(AuditResult)).scalars().first() is None

        success_llm = FakeWorkflowLLM(fields=invoice_normal_fields())
        second = run_workflow(db, doc.id, success_llm)
        assert second.workflow_status == "archived"
        assert second.audit_decision == "auto_approved"
        db.refresh(doc)
        assert doc.extraction_status == "succeeded"
        assert log_actions(db, doc.id) == ["extract_failed", "extract_succeeded", "auto_approved"]


def test_run_workflow_skips_extraction_when_already_extracted(db_engine) -> None:
    llm = FakeWorkflowLLM(fields=invoice_normal_fields())
    with make_session(db_engine) as db:
        doc = create_document(
            db,
            "invoice",
            workflow_status="extracted",
            extraction_status="succeeded",
            fields=invoice_normal_fields(),
        )
        result = run_workflow(db, doc.id, llm)

        assert result.workflow_status == "archived"
        assert result.audit_decision == "auto_approved"
        assert llm.calls == 0
        assert log_actions(db, doc.id) == ["auto_approved"]


def test_get_workflow_detail_returns_latest_task_and_ordered_logs(db_engine) -> None:
    llm = FakeWorkflowLLM(fields=expense_anomaly_fields())
    with make_session(db_engine) as db:
        doc = create_document(db, "expense_report", workflow_status="parsed")
        result = run_workflow(db, doc.id, llm)
        latest_task, logs = wf.get_workflow_detail(db, doc)

        assert latest_task is not None and latest_task.id == result.review_task_id
        assert [log.action for log in logs] == [
            "extract_succeeded",
            "manual_review_requested",
            "review_task_created",
        ]
