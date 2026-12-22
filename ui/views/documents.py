"""单据列表与详情页面。"""

from __future__ import annotations

import html

import streamlit as st

from api_client import ApiError, get_audit, get_document, get_workflow, list_documents, run_workflow
from components import (
    DECISION_LABELS,
    DOC_TYPE_LABELS,
    EXTRACTION_STATUS_LABELS,
    PARSE_STATUS_LABELS,
    REVIEW_STATUS_LABELS,
    RUNNABLE_WORKFLOW_STATUSES,
    WORKFLOW_LABELS,
    format_datetime,
    label,
    navigate_to,
    render_extraction_fields,
    render_failed_rules,
    render_meta_grid,
    render_page_header,
    render_rule_table,
    render_workflow_logs,
    review_pill,
    set_flash,
    workflow_pill,
)

WORKFLOW_FILTER_OPTIONS = {"全部状态": None, **{label(WORKFLOW_LABELS, key): key for key in WORKFLOW_LABELS}}
DOC_TYPE_FILTER_OPTIONS = {"全部类型": None, **{label(DOC_TYPE_LABELS, key): key for key in DOC_TYPE_LABELS}}


def render() -> None:
    render_page_header(
        "单据列表与详情",
        "按工作流状态与单据类型筛选单据，查看抽取字段、规则审核明细、工作流日志与解析原文。",
    )
    with st.container(border=True):
        filter_cols = st.columns([2, 2, 1, 1, 1], vertical_alignment="bottom")
        status_label = filter_cols[0].selectbox(
            "工作流状态", list(WORKFLOW_FILTER_OPTIONS.keys()), key="doc_filter_status"
        )
        type_label = filter_cols[1].selectbox(
            "单据类型", list(DOC_TYPE_FILTER_OPTIONS.keys()), key="doc_filter_type"
        )
        page_size = filter_cols[2].selectbox("每页条数", [10, 20, 50], index=1, key="doc_filter_limit")
        page_number = filter_cols[3].number_input("页码", min_value=1, value=1, step=1, key="doc_page_number")
        if filter_cols[4].button("刷新列表", key="doc_refresh", use_container_width=True):
            st.rerun()

        offset = (int(page_number) - 1) * int(page_size)
        try:
            data = list_documents(
                workflow_status=WORKFLOW_FILTER_OPTIONS[status_label],
                doc_type=DOC_TYPE_FILTER_OPTIONS[type_label],
                limit=int(page_size),
                offset=offset,
            )
        except ApiError as exc:
            st.error(f"加载单据列表失败：{exc}")
            return

        st.caption(f"共 {data['total']} 条单据，当前第 {int(page_number)} 页。")
        if not data["items"]:
            st.info("当前筛选条件下没有单据，请调整筛选条件或前往“单据上传”页面。")
            return

        options = [item["id"] for item in data["items"]]
        option_labels = {
            item["id"]: (
                f"{item['original_filename']}｜{label(DOC_TYPE_LABELS, item['doc_type'])}｜"
                f"{label(WORKFLOW_LABELS, item['workflow_status'])}"
            )
            for item in data["items"]
        }
        last_document_id = st.session_state.get("last_document_id")
        default_index = options.index(last_document_id) if last_document_id in options else 0
        selected_id = st.selectbox(
            "选择单据查看详情",
            options,
            index=default_index,
            format_func=lambda document_id: option_labels[document_id],
        )
    st.session_state["last_document_id"] = selected_id

    try:
        document = get_document(selected_id)
        workflow = get_workflow(selected_id)
        audit = get_audit(selected_id)
    except ApiError as exc:
        st.error(f"加载单据详情失败：{exc}")
        return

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
        render_meta_grid(
            [
                ("创建时间", format_datetime(document["created_at"])),
                ("归档时间", format_datetime(document.get("archived_at"))),
                ("文件信息", f"{document['file_ext']} · {document['file_size']} 字节"),
                ("单据编号", document["id"]),
            ]
        )
        if document["status"] == "parse_failed":
            st.error(document.get("parse_error") or "单据解析失败")

        action_cols = st.columns([1, 1, 3])
        if document["workflow_status"] in RUNNABLE_WORKFLOW_STATUSES:
            if action_cols[0].button(
                "执行自动审核工作流",
                type="primary",
                key=f"run_workflow_detail_{document['id']}",
            ):
                with st.spinner("正在执行 AI 抽取、规则审核与工作流分流，请稍候..."):
                    try:
                        result = run_workflow(document["id"])
                    except ApiError as exc:
                        st.error(f"工作流执行失败：{exc}")
                    else:
                        set_flash(
                            "success",
                            f"工作流执行完成：{label(WORKFLOW_LABELS, result['workflow_status'])}。"
                            f"{result.get('message', '')}",
                        )
                        st.rerun()
        elif document["workflow_status"] == "pending_review":
            if action_cols[0].button("前往人工复核", type="primary", key=f"goto_review_{document['id']}"):
                navigate_to("人工复核")

    tabs = st.tabs(["抽取结果", "审核结果", "工作流日志", "解析原文"])
    with tabs[0]:
        if document.get("extraction_status") == "succeeded":
            with st.container(border=True):
                meta = document.get("extraction_meta") or {}
                meta_cols = st.columns(4)
                meta_cols[0].metric("模型", meta.get("model") or "-")
                meta_cols[1].metric("尝试次数", meta.get("attempts", "-"))
                meta_cols[2].metric(
                    "Token(输入/输出)",
                    f"{meta.get('prompt_tokens', 0)} / {meta.get('completion_tokens', 0)}",
                )
                meta_cols[3].metric("耗时(ms)", meta.get("latency_ms", 0))
            render_extraction_fields(document.get("extracted_fields"), document.get("doc_type"))
            notes = (document.get("extraction_meta") or {}).get("notes") or []
            if notes:
                st.markdown("**抽取说明**")
                for note in notes:
                    st.write(f"- {note}")
        elif document.get("extraction_status") == "failed":
            st.error(f"AI 抽取失败：{document.get('extraction_error') or '未知错误'}")
        else:
            st.info("尚未执行 AI 抽取")

    with tabs[1]:
        if audit:
            alert = {
                "auto_approved": st.success,
                "needs_manual_review": st.warning,
                "rejected": st.error,
            }.get(audit["decision"], st.info)
            alert(
                f"审核结论：{label(DECISION_LABELS, audit['decision'])}"
                f"（通过 {audit['passed_count']} / 失败 {audit['failed_count']} / 跳过 {audit['skipped_count']}）"
            )
            render_failed_rules(audit.get("rule_results"))
            with st.expander("查看全部规则结果与规则配置快照"):
                render_rule_table(audit.get("rule_results"))
                st.caption(
                    f"审核结果 ID：{audit['id']}｜审核时间：{format_datetime(audit['created_at'])}"
                )
        else:
            st.info("该单据尚未执行规则审核")

    with tabs[2]:
        with st.container(border=True):
            latest_task = workflow.get("latest_review_task")
            if latest_task:
                st.markdown(
                    f"**最新复核任务**　{review_pill(latest_task['status'])}"
                    f"　复核人：{html.escape(str(latest_task.get('reviewer') or '-'))}"
                    f"｜意见：{html.escape(str(latest_task.get('comment') or '-'))}",
                    unsafe_allow_html=True,
                )
            render_workflow_logs(workflow.get("logs"))

    with tabs[3]:
        parse_text = (document.get("parse_result") or {}).get("text") or ""
        if parse_text:
            st.text_area(
                "解析原文",
                value=parse_text,
                height=320,
                disabled=True,
                label_visibility="collapsed",
            )
        else:
            st.info("暂无解析文本")
