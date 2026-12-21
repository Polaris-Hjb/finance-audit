"""Streamlit 页面入口：企业财务单据智能审核与制度问答系统。"""

from __future__ import annotations

import sys
from pathlib import Path

import streamlit as st

UI_DIR = Path(__file__).resolve().parent
if str(UI_DIR) not in sys.path:
    sys.path.insert(0, str(UI_DIR))

from api_client import API_BASE_URL, ApiError, get_health  # noqa: E402
from components import show_flash  # noqa: E402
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

    with st.sidebar:
        st.markdown("## 财务单据智能审核")
        st.caption("企业财务共享中心 · 单据审核与制度问答")
        try:
            health = get_health()
        except ApiError as exc:
            st.error("后端服务未连接")
            st.caption(str(exc))
        else:
            if health.get("status") == "ok":
                st.success("后端服务正常")
            else:
                st.warning("后端服务状态异常")
            st.caption(
                f"LLM：{health.get('llm_provider', '-')}　数据库：{health.get('database', '-')}"
            )
        st.divider()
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
        st.caption(f"API：{API_BASE_URL}")

    st.title("企业财务单据智能审核与制度问答系统")
    show_flash()
    for name, render_page in PAGES:
        if name == page_name:
            render_page()
            break


if __name__ == "__main__":
    main()
