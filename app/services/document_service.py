"""单据业务服务：串联文件存储、文档解析与数据库入库。"""

from __future__ import annotations

from fastapi import UploadFile
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.models.document import DOC_TYPES, Document
from app.services.parsing import ParseError, parse_document
from app.services.storage import get_stored_file_path, save_upload

# 通过文件名关键词推断单据类型；调用方也可显式传入 doc_type 覆盖
DOC_TYPE_KEYWORDS: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("invoice", ("发票", "invoice")),
    ("expense_report", ("报销", "expense")),
    ("contract_payment", ("合同", "付款", "contract", "payment")),
)


def infer_doc_type(filename: str) -> str:
    """根据文件名推断单据类型，无法判断时返回 unknown。"""
    lowered = filename.lower()
    for doc_type, keywords in DOC_TYPE_KEYWORDS:
        if any(keyword in lowered for keyword in keywords):
            return doc_type
    return "unknown"


def _delete_saved_file(settings: Settings, stored_path: str) -> None:
    """删除已落盘但未能入库的文件，避免残留孤儿文件。"""
    try:
        get_stored_file_path(settings.upload_dir, stored_path).unlink(missing_ok=True)
    except OSError:
        pass


def create_document(
    db: Session,
    upload: UploadFile,
    settings: Settings,
    doc_type: str | None = None,
) -> Document:
    """保存上传文件、解析内容并写入单据记录；解析失败也会保留记录。"""
    if doc_type is not None and doc_type not in DOC_TYPES:
        raise ValueError(f"不支持的单据类型：{doc_type}")

    stored = save_upload(upload, settings.upload_dir, settings.max_upload_mb)
    document = Document(
        doc_type=doc_type or infer_doc_type(stored.original_filename),
        original_filename=stored.original_filename,
        stored_path=stored.stored_path,
        file_ext=stored.file_ext,
        file_size=stored.file_size,
        sha256=stored.sha256,
        status="uploaded",
    )

    try:
        parsed = parse_document(
            get_stored_file_path(settings.upload_dir, stored.stored_path),
            stored.file_ext,
        )
        document.status = "parsed"
        document.parse_result = parsed.to_dict()
    except ParseError as exc:
        document.status = "parse_failed"
        document.parse_error = str(exc)

    db.add(document)
    try:
        db.commit()
    except Exception:
        db.rollback()
        _delete_saved_file(settings, stored.stored_path)
        raise
    db.refresh(document)
    return document
