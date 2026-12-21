"""Streamlit 页面公共展示组件与中文标签映射。"""

from __future__ import annotations

from typing import Any

import streamlit as st

DOC_TYPE_LABELS = {
    "invoice": "发票",
    "expense_report": "报销单",
    "contract_payment": "合同/付款申请",
    "unknown": "未知类型",
}

WORKFLOW_LABELS = {
    "uploaded": "已上传",
    "parse_failed": "解析失败",
    "parsed": "已解析",
    "extraction_failed": "抽取失败",
    "extracted": "已抽取",
    "pending_review": "待人工复核",
    "archived": "已归档",
    "rejected": "已驳回",
}

DECISION_LABELS = {
    "auto_approved": "自动通过",
    "needs_manual_review": "转人工复核",
    "rejected": "驳回",
}

REVIEW_STATUS_LABELS = {
    "pending": "待复核",
    "approved": "已通过",
    "rejected": "已驳回",
    "cancelled": "已取消",
}

SEVERITY_LABELS = {"error": "阻断", "warning": "提示"}
RULE_STATUS_LABELS = {"passed": "通过", "failed": "命中", "skipped": "跳过"}

ACTION_LABELS = {
    "upload": "上传",
    "parse_succeeded": "解析成功",
    "parse_failed": "解析失败",
    "extract_succeeded": "AI 抽取成功",
    "extract_failed": "AI 抽取失败",
    "auto_approved": "自动通过并归档",
    "manual_review_requested": "转人工复核",
    "review_task_created": "创建复核任务",
    "manual_approved": "人工复核通过",
    "manual_rejected": "人工复核驳回",
    "rejected": "规则审核驳回",
    "review_task_cancelled": "旧复核任务取消",
}

RUNNABLE_WORKFLOW_STATUSES = ("parsed", "extraction_failed", "extracted")


def label(mapping: dict[str, str], value: str | None) -> str:
    if value is None:
        return "-"
    return mapping.get(value, value)


def format_datetime(value: str | None) -> str:
    if not value:
        return "-"
    return str(value).replace("T", " ").replace("+00:00", "")[:19]


def set_flash(level: str, message: str) -> None:
    st.session_state["_flash"] = (level, message)


def show_flash() -> None:
    flash = st.session_state.pop("_flash", None)
    if not flash:
        return
    level, message = flash
    renderer = {
        "success": st.success,
        "warning": st.warning,
        "error": st.error,
        "info": st.info,
    }.get(level, st.info)
    renderer(message)


def navigate_to(page_name: str) -> None:
    """通过待处理导航键切换页面，避免在侧边栏控件实例化后直接修改其状态。"""
    st.session_state["_pending_nav"] = page_name
    st.rerun()


def render_extraction_fields(fields: dict[str, Any] | None) -> None:
    if not fields:
        st.info("暂无抽取字段")
        return
    items = fields.get("items")
    if isinstance(items, list) and items:
        st.markdown("**明细列表**")
        st.dataframe(items, use_container_width=True, hide_index=True)
    other_fields = {key: value for key, value in fields.items() if key != "items"}
    st.json(other_fields, expanded=True)


def render_rule_table(rule_results: list[dict[str, Any]] | None) -> None:
    if not rule_results:
        st.info("暂无规则审核结果")
        return
    rows = [
        {
            "规则": item.get("rule_code", ""),
            "名称": item.get("rule_name", ""),
            "级别": label(SEVERITY_LABELS, item.get("severity")),
            "结果": label(RULE_STATUS_LABELS, item.get("status")),
            "说明": item.get("message", ""),
        }
        for item in rule_results
    ]
    st.dataframe(rows, use_container_width=True, hide_index=True)


def render_failed_rules(rule_results: list[dict[str, Any]] | None) -> None:
    failed = [item for item in (rule_results or []) if item.get("status") == "failed"]
    if not failed:
        st.success("规则审核未命中任何风险")
        return
    for item in failed:
        message = (
            f"{item.get('rule_code', '')} {item.get('rule_name', '')}"
            f"（{label(SEVERITY_LABELS, item.get('severity'))}）：{item.get('message', '')}"
        )
        if item.get("severity") == "error":
            st.error(message)
        else:
            st.warning(message)


def render_workflow_logs(logs: list[dict[str, Any]] | None) -> None:
    if not logs:
        st.info("暂无工作流操作日志")
        return
    rows = [
        {
            "时间": format_datetime(log.get("created_at")),
            "操作": label(ACTION_LABELS, log.get("action")),
            "原状态": label(WORKFLOW_LABELS, log.get("from_status")) if log.get("from_status") else "-",
            "新状态": label(WORKFLOW_LABELS, log.get("to_status")) if log.get("to_status") else "-",
            "操作人": log.get("operator", "-"),
            "说明": log.get("comment") or "",
        }
        for log in logs
    ]
    st.dataframe(rows, use_container_width=True, hide_index=True)
