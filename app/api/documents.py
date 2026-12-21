"""单据上传、查询、结构化抽取与规则审核接口。"""

from __future__ import annotations

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, UploadFile, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.core.llm import LLMClient, get_llm_client
from app.db.session import get_db
from app.models.document import Document
from app.models.rule import AuditResult
from app.schemas.audit import AuditResultRead
from app.schemas.document import DocumentListRead, DocumentRead
from app.services.audit import (
    AuditNotReadyError,
    UnsupportedAuditDocTypeError,
    audit_document as run_audit,
    get_latest_audit_result,
)
from app.services.document_service import create_document
from app.services.extraction import (
    ExtractionError,
    ExtractionNotReadyError,
    UnsupportedDocTypeError,
    extract_document,
)
from app.services.storage import (
    EmptyFileError,
    FileTooLargeError,
    StorageError,
    UnsupportedFileTypeError,
)
from app.workflow.service import (
    WorkflowConflictError,
    apply_audit_decision,
    ensure_extraction_allowed,
    record_extraction_result,
    record_upload_result,
)

router = APIRouter(prefix="/api/v1/documents", tags=["documents"])


@router.get("", response_model=DocumentListRead, summary="分页查询单据列表")
def list_documents(
    workflow_status: str | None = Query(default=None, description="按工作流状态筛选"),
    doc_type: str | None = Query(default=None, description="按单据类型筛选"),
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
) -> DocumentListRead:
    """按创建时间倒序返回单据摘要列表，支持工作流状态与单据类型筛选。"""
    conditions = []
    if workflow_status:
        conditions.append(Document.workflow_status == workflow_status)
    if doc_type:
        conditions.append(Document.doc_type == doc_type)
    total = int(
        db.scalar(select(func.count()).select_from(Document).where(*conditions)) or 0
    )
    stmt = select(Document)
    if conditions:
        stmt = stmt.where(*conditions)
    items = list(
        db.execute(
            stmt.order_by(Document.created_at.desc()).offset(offset).limit(limit)
        ).scalars().all()
    )
    return DocumentListRead(total=total, limit=limit, offset=offset, items=items)


@router.post("/upload", response_model=DocumentRead, status_code=status.HTTP_201_CREATED, summary="上传并解析单据")
def upload_document(
    file: UploadFile = File(..., description="PDF、DOCX 或 XLSX 单据文件"),
    doc_type: str | None = Form(default=None, description="单据类型；不传时按文件名推断"),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> Document:
    """保存上传文件并尝试解析，解析失败的记录状态为 parse_failed。"""
    try:
        document = create_document(db, file, settings, doc_type=doc_type)
    except UnsupportedFileTypeError as exc:
        raise HTTPException(status_code=status.HTTP_415_UNSUPPORTED_MEDIA_TYPE, detail=str(exc)) from exc
    except FileTooLargeError as exc:
        raise HTTPException(status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE, detail=str(exc)) from exc
    except EmptyFileError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    except StorageError as exc:
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail=str(exc)) from exc
    record_upload_result(db, document)
    return document


@router.post("/{document_id}/extract", response_model=DocumentRead, summary="使用 LLM 抽取单据字段")
def extract_document_fields(
    document_id: str,
    db: Session = Depends(get_db),
    llm: LLMClient = Depends(get_llm_client),
) -> Document:
    """对已解析单据执行结构化字段抽取，失败时记录 extraction_status=failed 并返回错误。"""
    document = db.get(Document, document_id)
    if document is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="单据不存在")
    try:
        ensure_extraction_allowed(document)
    except WorkflowConflictError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc

    try:
        document = extract_document(db, document, llm)
    except UnsupportedDocTypeError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    except ExtractionNotReadyError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
    except ExtractionError as exc:
        db.refresh(document)
        if document.extraction_status == "failed":
            try:
                record_extraction_result(db, document)
            except WorkflowConflictError:
                pass
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=str(exc)) from exc
    record_extraction_result(db, document)
    return document


@router.post("/{document_id}/audit", response_model=AuditResultRead, summary="对单据执行规则审核")
def audit_document_endpoint(document_id: str, db: Session = Depends(get_db)) -> AuditResult:
    """按数据库中的规则配置审核已抽取单据，同步更新工作流状态并创建复核任务。"""
    document = db.get(Document, document_id)
    if document is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="单据不存在")
    try:
        result = run_audit(db, document)
    except UnsupportedAuditDocTypeError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    except AuditNotReadyError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
    apply_audit_decision(db, document, result)
    return result


@router.get("/{document_id}/audit", response_model=AuditResultRead, summary="查询单据最新审核结果")
def get_audit_result_endpoint(document_id: str, db: Session = Depends(get_db)) -> AuditResult:
    """返回单据最近一次审核结果，未审核过返回 404。"""
    document = db.get(Document, document_id)
    if document is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="单据不存在")
    result = get_latest_audit_result(db, document_id)
    if result is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="该单据尚无审核结果")
    return result


@router.get("/{document_id}", response_model=DocumentRead, summary="查询单据及解析、抽取结果")
def get_document(document_id: str, db: Session = Depends(get_db)) -> Document:
    """按单据 ID 查询记录，不存在时返回 404。"""
    document = db.get(Document, document_id)
    if document is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="单据不存在")
    return document
