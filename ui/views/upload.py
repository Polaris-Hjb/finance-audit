"""单据上传与自动审核页面。"""

from __future__ import annotations

import html

import streamlit as st

from api_client import ApiError, get_document, run_workflow, upload_document
from components import (
    DOC_TYPE_LABELS,
    EXTRACTION_STATUS_LABELS,
    PARSE_STATUS_LABELS,
    RUNNABLE_WORKFLOW_STATUSES,
    WORKFLOW_LABELS,
    label,
    navigate_to,
    render_extraction_fields,
    render_page_header,
    set_flash,
    workflow_pill,
)

DOC_TYPE_OPTIONS = {
    "自动识别": None,
    "发票": "invoice",
    "报销单": "expense_report",
    "合同/付款申请": "contract_payment",
}


def _render_current_document(document_id: str) -> None:
    try:
        document = get_document(document_id)
    except ApiError as exc:
        st.error(f"加载单据失败：{exc}")
        return

    st.markdown("### 当前单据")
    with st.container(border=True):
        st.markdown(
            f'<div class="detail-header">'
            f'<div class="detail-title">{html.escape(document["original_filename"])}</div>'
            f'<div class="detail-pills">{workflow_pill(document["workflow_status"])}</div>'
            f"</div>",
            unsafe_allow_html=True,
        )
        metric_cols = st.columns(4)
        metric_cols[0].metric("单据类型", label(DOC_TYPE_LABELS, document["doc_type"]))
        metric_cols[1].metric("解析状态", label(PARSE_STATUS_LABELS, document["status"]))
        metric_cols[2].metric(
            "抽取状态",
            label(EXTRACTION_STATUS_LABELS, document["extraction_status"])
            if document.get("extraction_status")
            else "待抽取",
        )
        metric_cols[3].metric(
            "抽取置信度",
            f"{document['extraction_confidence']:.2f}"
            if document.get("extraction_confidence") is not None
            else "-",
        )
        if document["status"] == "parse_failed":
            st.error(document.get("parse_error") or "单据解析失败")
        if document["doc_type"] == "unknown":
            st.warning("未能根据文件名自动识别单据类型，请在上方“单据类型”中选择具体类型后重新上传。")

        action_cols = st.columns([1, 1, 3])
        if document["workflow_status"] in RUNNABLE_WORKFLOW_STATUSES:
            if action_cols[0].button(
                "执行自动审核工作流",
                type="primary",
                key=f"run_workflow_upload_{document_id}",
            ):
                with st.spinner("正在执行 AI 抽取、规则审核与工作流分流，请稍候..."):
                    try:
                        result = run_workflow(document_id)
                    except ApiError as exc:
                        st.error(f"工作流执行失败：{exc}")
                    else:
                        set_flash(
                            "success",
                            f"工作流执行完成：{label(WORKFLOW_LABELS, result['workflow_status'])}。"
                            f"{result.get('message', '')}",
                        )
                        st.rerun()
        if action_cols[1].button("查看单据详情", key=f"view_detail_upload_{document_id}"):
            st.session_state["_pending_doc_selected_id"] = document_id
            navigate_to("单据管理")

        if document.get("parse_result"):
            with st.expander("查看解析文本"):
                st.text_area(
                    "解析文本",
                    value=document["parse_result"].get("text", ""),
                    height=220,
                    disabled=True,
                    label_visibility="collapsed",
                )

        if document.get("extraction_status") == "succeeded":
            st.markdown("#### 抽取结果")
            render_extraction_fields(document.get("extracted_fields"), document.get("doc_type"))
            meta = document.get("extraction_meta") or {}
            st.caption(
                f"模型：{meta.get('model') or '-'}｜尝试 {meta.get('attempts', '-')} 次｜"
                f"Token {meta.get('prompt_tokens', 0)}/{meta.get('completion_tokens', 0)}｜"
                f"耗时 {meta.get('latency_ms', 0)} ms"
            )
        elif document.get("extraction_status") == "failed":
            st.error(f"AI 抽取失败：{document.get('extraction_error') or '未知错误'}")


def render() -> None:
    render_page_header(
        "单据上传与自动审核",
        "上传财务单据后自动解析，并可一键执行 AI 字段抽取、规则审核与工作流分流，"
        "按结论自动归档、转人工复核或驳回。",
    )

    with st.container(border=True):
        st.markdown(
            '<div class="uploader-hint">支持 PDF、DOCX、XLSX，单个文件不超过 10 MB，上传后自动解析文本与表格。</div>',
            unsafe_allow_html=True,
        )
        with st.form("upload_form"):
            uploaded_file = st.file_uploader("选择单据文件", type=["pdf", "docx", "xlsx"])
            doc_type_label = st.selectbox("单据类型", list(DOC_TYPE_OPTIONS.keys()))
            submitted = st.form_submit_button("上传并解析", type="primary")

    if submitted:
        if uploaded_file is None:
            st.warning("请先选择要上传的 PDF、DOCX 或 XLSX 文件")
        else:
            with st.spinner("正在上传并解析文件..."):
                try:
                    document = upload_document(
                        uploaded_file.name,
                        uploaded_file.getvalue(),
                        DOC_TYPE_OPTIONS[doc_type_label],
                    )
                except ApiError as exc:
                    st.error(f"上传失败：{exc}")
                else:
                    st.session_state["uploaded_document_id"] = document["id"]
                    set_flash(
                        "success",
                        f"上传并解析成功：{document['original_filename']}"
                        f"（{label(WORKFLOW_LABELS, document['workflow_status'])}）",
                    )
                    st.rerun()

    document_id = st.session_state.get("uploaded_document_id")
    if document_id:
        _render_current_document(document_id)
    else:
        st.info("尚未上传单据。上传完成后会在这里展示解析、抽取与工作流结果。")
