"""Streamlit 页面入口：企业财务单据智能审核与制度问答系统。"""

from __future__ import annotations

import html
import sys
from pathlib import Path

import streamlit as st

UI_DIR = Path(__file__).resolve().parent
if str(UI_DIR) not in sys.path:
    sys.path.insert(0, str(UI_DIR))

from api_client import API_BASE_URL, ApiError, get_health  # noqa: E402
from components import (  # noqa: E402
    DB_STATUS_LABELS,
    LLM_PROVIDER_LABELS,
    inject_global_styles,
    label,
    render_app_header,
    show_flash,
)
from views import dashboard, documents, qa, reviews, upload  # noqa: E402

PAGES = [
    ("数据看板", dashboard.render),
    ("单据上传", upload.render),
    ("单据管理", documents.render),
    ("人工复核", reviews.render),
    ("制度问答", qa.render),
]


def main() -> None:
    st.set_page_config(
        page_title="企业财务单据智能审核系统",
        layout="wide",
        initial_sidebar_state="expanded",
    )
    inject_global_styles()

    with st.sidebar:
        st.markdown(
            """
            <div class="sidebar-brand">
                <div class="sidebar-brand-mark">审</div>
                <div>
                    <div class="sidebar-brand-title">财务单据智能审核</div>
                    <div class="sidebar-brand-sub">企业财务共享中心 · 智能工作台</div>
                </div>
            </div>
            """,
            unsafe_allow_html=True,
        )
        try:
            health = get_health()
        except ApiError as exc:
            st.markdown(
                f"""
                <div class="sidebar-status">
                    <div class="sidebar-status-row">
                        <span class="sidebar-status-dot error"></span>后端服务未连接
                    </div>
                    <div class="sidebar-status-meta">{html.escape(str(exc))}</div>
                </div>
                """,
                unsafe_allow_html=True,
            )
        else:
            provider_text = label(LLM_PROVIDER_LABELS, health.get("llm_provider"))
            database_text = label(DB_STATUS_LABELS, health.get("database"))
            if health.get("status") == "ok":
                status_html = (
                    '<div class="sidebar-status">'
                    '<div class="sidebar-status-row">'
                    '<span class="sidebar-status-dot"></span>后端服务正常</div>'
                    f'<div class="sidebar-status-meta">LLM：{html.escape(provider_text)}'
                    f'<br/>数据库：{html.escape(database_text)}</div>'
                    "</div>"
                )
            else:
                status_html = (
                    '<div class="sidebar-status">'
                    '<div class="sidebar-status-row">'
                    '<span class="sidebar-status-dot error"></span>后端服务状态异常</div>'
                    f'<div class="sidebar-status-meta">LLM：{html.escape(provider_text)}'
                    f'<br/>数据库：{html.escape(database_text)}</div>'
                    "</div>"
                )
            st.markdown(status_html, unsafe_allow_html=True)
        st.markdown('<div class="sidebar-section-label">工作台导航</div>', unsafe_allow_html=True)
        pending_nav = st.session_state.pop("_pending_nav", None)
        if pending_nav:
            st.session_state["nav_page"] = pending_nav
        page_name = st.radio(
            "功能导航",
            [name for name, _ in PAGES],
            key="nav_page",
            label_visibility="collapsed",
        )
        st.divider()
        st.caption(f"后端地址：{API_BASE_URL}")

    render_app_header()
    show_flash()
    for name, render_page in PAGES:
        if name == page_name:
            render_page()
            break


if __name__ == "__main__":
    main()
