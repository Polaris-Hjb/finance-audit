"""人工复核页面。"""

from __future__ import annotations

import html

import streamlit as st

from api_client import ApiError, decide_review_task, get_document, get_review_task, list_review_tasks
from components import (
    DECISION_LABELS,
    DOC_TYPE_LABELS,
    REVIEW_STATUS_LABELS,
    format_datetime,
    label,
    render_extraction_fields,
    render_failed_rules,
    render_meta_grid,
    render_page_header,
    render_rule_table,
    review_pill,
    set_flash,
)

STATUS_FILTER_OPTIONS = ["pending", "approved", "rejected", "cancelled"]


def render() -> None:
    render_page_header(
        "人工复核",
        "处理规则审核转人工的单据：查看抽取字段与命中规则，选择复核通过并归档或复核驳回。",
    )
    with st.container(border=True):
        filter_cols = st.columns([2, 1, 3], vertical_alignment="bottom")
        status_filter = filter_cols[0].selectbox(
            "复核任务状态",
            STATUS_FILTER_OPTIONS,
            format_func=lambda value: label(REVIEW_STATUS_LABELS, value),
            key="review_status_filter",
        )
        if filter_cols[1].button("刷新列表", key="review_refresh", use_container_width=True):
            st.rerun()

    try:
        tasks = list_review_tasks(status=status_filter, limit=50)
    except ApiError as exc:
        st.error(f"加载复核任务失败：{exc}")
        return

    if not tasks:
        st.info("当前条件下没有复核任务")
        return

    for task_summary in tasks:
        task_id = task_summary["id"]
        try:
            task = get_review_task(task_id)
            document = get_document(task["document_id"])
        except ApiError as exc:
            st.error(f"加载复核任务 {task_id[:8]} 失败：{exc}")
            continue

        audit_result = task.get("audit_result") or {}
        with st.container(border=True):
            st.markdown(
                f'<div class="detail-header">'
                f'<div class="detail-title">{html.escape(document["original_filename"])}</div>'
                f'<div class="detail-pills">{review_pill(task["status"])}</div>'
                f"</div>",
                unsafe_allow_html=True,
            )
            info_cols = st.columns(3)
            info_cols[0].metric("单据类型", label(DOC_TYPE_LABELS, document["doc_type"]))
            info_cols[1].metric("审核结论", label(DECISION_LABELS, audit_result.get("decision")))
            confidence = document.get("extraction_confidence")
            info_cols[2].metric("抽取置信度", f"{confidence:.2f}" if confidence is not None else "-")
            render_meta_grid(
                [
                    ("任务创建时间", format_datetime(task["created_at"])),
                    ("完成时间", format_datetime(task.get("completed_at"))),
                    ("任务编号", task_id),
                ]
            )
            render_failed_rules(audit_result.get("rule_results"))
            with st.expander(
                "查看抽取字段、解析文本与全部规则结果",
                expanded=task["status"] == "pending",
            ):
                render_extraction_fields(document.get("extracted_fields"), document.get("doc_type"))
                parse_text = (document.get("parse_result") or {}).get("text") or ""
                if parse_text:
                    st.text_area(
                        "解析原文",
                        value=parse_text,
                        height=180,
                        disabled=True,
                        key=f"review_parse_{task_id}",
                        label_visibility="collapsed",
                    )
                render_rule_table(audit_result.get("rule_results"))

            if task["status"] == "pending":
                with st.form(f"review_form_{task_id}"):
                    reviewer = st.text_input(
                        "复核人",
                        value=st.session_state.get("reviewer_name", "人工复核员"),
                    )
                    comment = st.text_area(
                        "复核意见（驳回时必填）",
                        placeholder="填写复核意见或驳回原因...",
                    )
                    button_cols = st.columns(2)
                    approve_clicked = button_cols[0].form_submit_button(
                        "复核通过并归档", type="primary", use_container_width=True
                    )
                    reject_clicked = button_cols[1].form_submit_button(
                        "复核驳回", use_container_width=True
                    )
                if approve_clicked or reject_clicked:
                    action = "approve" if approve_clicked else "reject"
                    if action == "reject" and not comment.strip():
                        st.error("复核驳回时必须填写复核意见")
                    else:
                        reviewer_name = reviewer.strip() or "人工复核员"
                        st.session_state["reviewer_name"] = reviewer_name
                        with st.spinner("正在提交复核决定..."):
                            try:
                                decide_review_task(
                                    task_id,
                                    action,
                                    reviewer=reviewer_name,
                                    comment=comment.strip() or None,
                                )
                            except ApiError as exc:
                                st.error(f"提交复核决定失败：{exc}")
                            else:
                                if action == "approve":
                                    set_flash("success", f"复核通过并归档：{document['original_filename']}")
                                else:
                                    set_flash("success", f"复核驳回：{document['original_filename']}")
                                st.rerun()
            else:
                st.caption(
                    f"复核人：{task.get('reviewer') or '-'}｜"
                    f"复核意见：{task.get('comment') or '-'}"
                )
