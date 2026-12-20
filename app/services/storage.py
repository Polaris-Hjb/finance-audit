"""上传文件的本地存储：校验扩展名与大小、生成安全文件名并计算摘要。"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass
from pathlib import Path
from uuid import uuid4

from fastapi import UploadFile

from app.core.config import BASE_DIR

ALLOWED_EXTENSIONS = {".pdf", ".docx", ".xlsx"}


class StorageError(Exception):
    """文件存储相关错误的基类。"""


class UnsupportedFileTypeError(StorageError):
    """文件扩展名不在支持范围内。"""


class FileTooLargeError(StorageError):
    """文件超过大小限制。"""


class EmptyFileError(StorageError):
    """上传内容为空。"""


@dataclass(frozen=True)
class StoredFile:
    """已保存文件的关键信息。"""

    original_filename: str
    stored_path: str
    file_ext: str
    file_size: int
    sha256: str


def resolve_upload_dir(upload_dir: str) -> Path:
    """将上传目录解析为绝对路径并确保目录存在。"""
    path = Path(upload_dir)
    if not path.is_absolute():
        path = BASE_DIR / path
    path.mkdir(parents=True, exist_ok=True)
    return path.resolve()


def get_stored_file_path(upload_dir: str, stored_path: str) -> Path:
    """根据数据库中记录的相对路径定位已保存文件。"""
    return resolve_upload_dir(upload_dir) / stored_path


def save_upload(upload: UploadFile, upload_dir: str, max_mb: int) -> StoredFile:
    """校验并保存上传文件；原始文件名仅作展示，不参与磁盘路径。"""
    original_filename = Path(upload.filename or "").name.strip()
    file_ext = Path(original_filename).suffix.lower()
    if file_ext not in ALLOWED_EXTENSIONS:
        allowed = "、".join(sorted(ALLOWED_EXTENSIONS))
        raise UnsupportedFileTypeError(f"不支持的文件类型：{file_ext or '未知'}，仅支持 {allowed}")

    max_bytes = max_mb * 1024 * 1024
    content = upload.file.read(max_bytes + 1)
    if not content:
        raise EmptyFileError("上传文件内容为空")
    if len(content) > max_bytes:
        raise FileTooLargeError(f"文件大小超过限制：最大 {max_mb} MB")

    dest_dir = resolve_upload_dir(upload_dir)
    stored_name = f"{uuid4().hex}{file_ext}"
    dest_path = dest_dir / stored_name
    try:
        dest_path.write_bytes(content)
    except OSError as exc:
        dest_path.unlink(missing_ok=True)
        raise StorageError(f"保存上传文件失败：{exc}") from exc

    return StoredFile(
        original_filename=original_filename[:255],
        stored_path=stored_name,
        file_ext=file_ext,
        file_size=len(content),
        sha256=hashlib.sha256(content).hexdigest(),
    )
