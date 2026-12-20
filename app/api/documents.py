"""单据上传与查询接口。"""

from __future__ import annotations

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile, status
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.db.session import get_db
from app.models.document import Document
from app.schemas.document import DocumentRead
from app.services.document_service import create_document
from app.services.storage import (
    EmptyFileError,
    FileTooLargeError,
    StorageError,
    UnsupportedFileTypeError,
)

router = APIRouter(prefix="/api/v1/documents", tags=["documents"])


@router.post("/upload", response_model=DocumentRead, status_code=status.HTTP_201_CREATED, summary="上传并解析单据")
def upload_document(
    file: UploadFile = File(..., description="PDF、DOCX 或 XLSX 单据文件"),
    doc_type: str | None = Form(default=None, description="单据类型；不传时按文件名推断"),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> Document:
    """保存上传文件并尝试解析，解析失败的记录状态为 parse_failed。"""
    try:
        return create_document(db, file, settings, doc_type=doc_type)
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


@router.get("/{document_id}", response_model=DocumentRead, summary="查询单据及解析结果")
def get_document(document_id: str, db: Session = Depends(get_db)) -> Document:
    """按单据 ID 查询记录，不存在时返回 404。"""
    document = db.get(Document, document_id)
    if document is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="单据不存在")
    return document
