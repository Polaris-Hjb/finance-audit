"""Streamlit 页面与 FastAPI 后端之间的轻量 HTTP 客户端。"""

from __future__ import annotations

import os
from typing import Any

import httpx

API_BASE_URL = os.getenv("API_BASE_URL", "http://127.0.0.1:8000").rstrip("/")
DEFAULT_TIMEOUT = 180.0


class ApiError(Exception):
    """后端接口调用失败，message 为面向用户的中文提示。"""

    def __init__(self, message: str, status_code: int | None = None):
        super().__init__(message)
        self.status_code = status_code


def _format_error_detail(response: httpx.Response) -> str:
    try:
        payload = response.json()
    except ValueError:
        return response.text[:300] or f"HTTP {response.status_code}"
    detail = payload.get("detail") if isinstance(payload, dict) else None
    if isinstance(detail, str):
        return detail
    if isinstance(detail, list):
        parts: list[str] = []
        for item in detail:
            if isinstance(item, dict):
                location = ".".join(str(part) for part in item.get("loc", []) if part != "body")
                message = str(item.get("msg") or "")
                parts.append(f"{location}: {message}" if location else message)
            else:
                parts.append(str(item))
        return "；".join(parts) or f"HTTP {response.status_code}"
    if detail:
        return str(detail)
    return f"HTTP {response.status_code}"


def request(
    method: str,
    path: str,
    *,
    json: dict[str, Any] | None = None,
    params: dict[str, Any] | None = None,
    files: Any = None,
    data: Any = None,
    timeout: float = DEFAULT_TIMEOUT,
) -> Any:
    url = f"{API_BASE_URL}{path}"
    try:
        with httpx.Client(timeout=timeout) as client:
            response = client.request(method, url, json=json, params=params, files=files, data=data)
    except httpx.HTTPError as exc:
        raise ApiError(f"无法连接后端服务 {API_BASE_URL}：{exc}") from exc
    if response.status_code >= 400:
        raise ApiError(_format_error_detail(response), response.status_code)
    if not response.content:
        return None
    return response.json()


def get_health() -> dict[str, Any]:
    return request("GET", "/health", timeout=3.0)


def upload_document(filename: str, content: bytes, doc_type: str | None = None) -> dict[str, Any]:
    data = {"doc_type": doc_type} if doc_type else None
    return request(
        "POST",
        "/api/v1/documents/upload",
        files={"file": (filename, content)},
        data=data,
    )


def list_documents(
    workflow_status: str | None = None,
    doc_type: str | None = None,
    limit: int = 20,
    offset: int = 0,
) -> dict[str, Any]:
    params: dict[str, Any] = {"limit": limit, "offset": offset}
    if workflow_status:
        params["workflow_status"] = workflow_status
    if doc_type:
        params["doc_type"] = doc_type
    return request("GET", "/api/v1/documents", params=params)


def get_document(document_id: str) -> dict[str, Any]:
    return request("GET", f"/api/v1/documents/{document_id}")


def extract_document(document_id: str) -> dict[str, Any]:
    return request("POST", f"/api/v1/documents/{document_id}/extract")


def run_workflow(document_id: str) -> dict[str, Any]:
    return request("POST", f"/api/v1/documents/{document_id}/workflow/run")


def get_workflow(document_id: str) -> dict[str, Any]:
    return request("GET", f"/api/v1/documents/{document_id}/workflow")


def get_audit(document_id: str) -> dict[str, Any] | None:
    try:
        return request("GET", f"/api/v1/documents/{document_id}/audit")
    except ApiError as exc:
        if exc.status_code == 404:
            return None
        raise


def list_review_tasks(status: str = "pending", limit: int = 50, offset: int = 0) -> list[dict[str, Any]]:
    return request(
        "GET",
        "/api/v1/reviews/tasks",
        params={"status": status, "limit": limit, "offset": offset},
    )


def get_review_task(task_id: str) -> dict[str, Any]:
    return request("GET", f"/api/v1/reviews/tasks/{task_id}")


def decide_review_task(
    task_id: str,
    action: str,
    reviewer: str | None = None,
    comment: str | None = None,
) -> dict[str, Any]:
    payload: dict[str, Any] = {"action": action}
    if reviewer:
        payload["reviewer"] = reviewer
    if comment:
        payload["comment"] = comment
    return request("POST", f"/api/v1/reviews/tasks/{task_id}/decision", json=payload)


def reindex_rag() -> dict[str, Any]:
    return request("POST", "/api/v1/rag/reindex")


def ask_rag(question: str, top_k: int | None = None) -> dict[str, Any]:
    payload: dict[str, Any] = {"question": question}
    if top_k is not None:
        payload["top_k"] = top_k
    return request("POST", "/api/v1/rag/ask", json=payload)


def get_dashboard_summary() -> dict[str, Any]:
    return request("GET", "/api/v1/dashboard/summary")
