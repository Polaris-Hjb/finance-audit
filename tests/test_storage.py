"""文件存储服务测试。"""

import hashlib
import io

import pytest
from fastapi import UploadFile

from app.services.storage import (
    EmptyFileError,
    FileTooLargeError,
    UnsupportedFileTypeError,
    get_stored_file_path,
    save_upload,
)


def make_upload(filename: str, content: bytes) -> UploadFile:
    return UploadFile(file=io.BytesIO(content), filename=filename)


def test_save_upload_keeps_metadata_and_writes_file(tmp_path) -> None:
    content = b"%PDF-1.4 synthetic content"
    stored = save_upload(make_upload("发票_001.pdf", content), str(tmp_path), max_mb=1)

    saved_path = get_stored_file_path(str(tmp_path), stored.stored_path)
    assert saved_path.exists()
    assert saved_path.read_bytes() == content
    assert stored.original_filename == "发票_001.pdf"
    assert stored.file_ext == ".pdf"
    assert stored.file_size == len(content)
    assert stored.sha256 == hashlib.sha256(content).hexdigest()
    assert stored.stored_path.endswith(".pdf")


def test_save_upload_strips_directory_components(tmp_path) -> None:
    stored = save_upload(make_upload("../../plan.pdf", b"demo"), str(tmp_path), max_mb=1)
    assert stored.original_filename == "plan.pdf"
    assert "/" not in stored.stored_path and "\\" not in stored.stored_path


def test_save_upload_rejects_unsupported_extension(tmp_path) -> None:
    with pytest.raises(UnsupportedFileTypeError, match="不支持的文件类型"):
        save_upload(make_upload("note.txt", b"demo"), str(tmp_path), max_mb=1)


def test_save_upload_rejects_oversized_file(tmp_path) -> None:
    oversized = b"x" * (1024 * 1024 + 1)
    with pytest.raises(FileTooLargeError, match="超过限制"):
        save_upload(make_upload("big.pdf", oversized), str(tmp_path), max_mb=1)


def test_save_upload_rejects_empty_file(tmp_path) -> None:
    with pytest.raises(EmptyFileError, match="为空"):
        save_upload(make_upload("empty.pdf", b""), str(tmp_path), max_mb=1)
