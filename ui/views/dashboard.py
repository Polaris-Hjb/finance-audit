"""数据看板页面。"""

from __future__ import annotations

from datetime import datetime

import streamlit as st

from api_client import ApiError, get_dashboard_summary, list_documents, list_rules
from components import (
    DECISION_LABELS,
    DOC_TYPE_LABELS,
    EXTRACTION_STATUS_LABELS,
    REVIEW_STATUS_LABELS,
    WORKFLOW_LABELS,
    format_datetime,
    label,
    navigate_to,
    render_bar_chart_card,
    render_page_header,
    render_section_header,
    set_flash,
    status_pill,
)

WORKFLOW_CHART_ORDER = [
    "uploaded",
    "parsed",
    "extracted",
    "pending_review",
    "archived",
    "rejected",
    "parse_failed",
    "extraction_failed",
]
WORKFLOW_COLORS = {
    "uploaded": "#94a3b8",
    "parsed": "#60a5fa",
    "extracted": "#3b82f6",
    "pending_review": "#f59e0b",
    "archived": "#10b981",
    "rejected": "#ef4444",
    "parse_failed": "#dc2626",
    "extraction_failed": "#f97316",
}
DECISION_CHART_ORDER = ["auto_approved", "needs_manual_review", "rejected"]
DECISION_COLORS = {
    "auto_approved": "#10b981",
    "needs_manual_review": "#f59e0b",
    "rejected": "#ef4444",
}
REVIEW_CHART_ORDER = ["pending", "approved", "rejected", "cancelled"]
REVIEW_COLORS = {
    "pending": "#f59e0b",
    "approved": "#10b981",
    "rejected": "#ef4444",
    "cancelled": "#94a3b8",
}


@st.cache_data(ttl=8, show_spinner=False)
def _load_summary() -> dict:
    return get_dashboard_summary()


def render() -> None:
    with st.spinner("正在加载看板数据..."):
        try:
            summary = _load_summary()
        except ApiError as exc:
            st.error(f"加载看板失败：{exc}")
            return

        recent_items: list[dict] = []
        recent_error: str | None = None
        try:
            recent_items = list_documents(limit=5)["items"]
        except ApiError as exc:
            recent_error = str(exc)

        rules_list: list[dict] = []
        try:
            rules_list = list_rules()
        except ApiError:
            rules_list = []

    loaded_at = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    header_cols = st.columns([5, 1], vertical_alignment="center")
    with header_cols[0]:
        render_page_header(
            "数据看板",
            f"汇总单据工作流、规则审核、人工复核、LLM 抽取与制度问答运行指标。数据更新时间：{loaded_at}",
        )
    with header_cols[1]:
        if st.button("刷新数据", key="dashboard_refresh", use_container_width=True):
            _load_summary.clear()
            set_flash("success", "看板数据已刷新")
            st.rerun()

    documents = summary["documents"]
    by_status = documents["by_workflow_status"]
    reviews = summary["reviews"]
    extraction = summary["extraction"]
    audit = summary["audit"]
    rag = summary["rag"]
    rules = summary["rules"]

    kpi_cols = st.columns(6)
    kpi_cols[0].metric("单据总数", documents["total"])
    kpi_cols[1].metric("已归档", by_status.get("archived", 0))
    kpi_cols[2].metric("待复核任务", reviews["pending"])
    kpi_cols[3].metric("已驳回单据", by_status.get("rejected", 0))
    kpi_cols[4].metric("制度问答次数", rag["total_questions"])
    kpi_cols[5].metric("问答拒答率", f"{rag['refusal_rate'] * 100:.1f}%")

    issues: list[tuple[str, int, str, str]] = []
    if reviews["pending"] > 0:
        issues.append(("待人工复核", reviews["pending"], "warning", "人工复核"))
    if by_status.get("parse_failed", 0) > 0:
        issues.append(("解析失败单据", by_status["parse_failed"], "danger", "单据管理"))
    if by_status.get("extraction_failed", 0) > 0:
        issues.append(("抽取失败单据", by_status["extraction_failed"], "danger", "单据管理"))

    if issues:
        with st.container(border=True):
            st.markdown('<div class="alert-title">待处理与异常提醒</div>', unsafe_allow_html=True)
            issue_cols = st.columns(len(issues))
            for index, (issue_label, count, tone, target) in enumerate(issues):
                with issue_cols[index]:
                    st.markdown(
                        status_pill(f"{issue_label}：{count}", tone),
                        unsafe_allow_html=True,
                    )
                    if st.button(
                        f"前往{target}",
                        key=f"dashboard_issue_{index}",
                        use_container_width=True,
                    ):
                        navigate_to(target)
    else:
        st.markdown(
            status_pill("当前无异常单据或待复核任务", "success"),
            unsafe_allow_html=True,
        )

    chart_cols = st.columns(3)
    with chart_cols[0]:
        render_bar_chart_card(
            "单据当前状态分布",
            by_status,
            WORKFLOW_LABELS,
            WORKFLOW_CHART_ORDER,
            WORKFLOW_COLORS,
            f"共 {documents['total']} 张单据",
        )
    with chart_cols[1]:
        render_bar_chart_card(
            "审核结论分布",
            {
                "auto_approved": audit["auto_approved"],
                "needs_manual_review": audit["needs_manual_review"],
                "rejected": audit["rejected"],
            },
            DECISION_LABELS,
            DECISION_CHART_ORDER,
            DECISION_COLORS,
            f"共 {audit['total']} 条结论",
        )
    with chart_cols[2]:
        render_bar_chart_card(
            "人工复核任务",
            {
                "pending": reviews["pending"],
                "approved": reviews["approved"],
                "rejected": reviews["rejected"],
                "cancelled": reviews["cancelled"],
            },
            REVIEW_STATUS_LABELS,
            REVIEW_CHART_ORDER,
            REVIEW_COLORS,
            f"共 {reviews['total']} 个任务",
        )

    render_section_header("抽取与问答指标")
    metric_cols = st.columns(2)
    with metric_cols[0]:
        with st.container(border=True):
            st.markdown("**LLM 单据抽取**")
            st.caption("按每张单据当前最近一次抽取结果统计")
            first_row = st.columns(2)
            first_row[0].metric("成功 / 失败", f"{extraction['succeeded']} / {extraction['failed']}")
            first_row[1].metric(
                "平均置信度",
                f"{extraction['avg_confidence']:.2f}" if extraction["avg_confidence"] is not None else "-",
            )
            second_row = st.columns(2)
            second_row[0].metric(
                "平均耗时(ms)",
                f"{extraction['avg_latency_ms']:.0f}" if extraction["avg_latency_ms"] is not None else "-",
            )
            second_row[1].metric(
                "Token(输入/输出)",
                f"{extraction['total_prompt_tokens']} / {extraction['total_completion_tokens']}",
            )
    with metric_cols[1]:
        with st.container(border=True):
            st.markdown("**制度 RAG 问答**")
            st.caption("平均耗时仅统计实际调用 LLM 的回答")
            first_row = st.columns(2)
            first_row[0].metric("问答总数 / 拒答", f"{rag['total_questions']} / {rag['refused_count']}")
            first_row[1].metric(
                "平均最高相似度",
                f"{rag['avg_top_score']:.4f}" if rag["avg_top_score"] is not None else "-",
            )
            second_row = st.columns(2)
            second_row[0].metric(
                "平均耗时(ms)",
                f"{rag['avg_latency_ms']:.0f}" if rag["avg_latency_ms"] is not None else "-",
            )
            second_row[1].metric(
                "Token(输入/输出)",
                f"{rag['total_prompt_tokens']} / {rag['total_completion_tokens']}",
            )

    render_section_header("规则配置与最近单据")
    rule_cols = st.columns(3)
    rule_cols[0].metric("审核规则总数", rules["total"])
    rule_cols[1].metric("已启用规则", rules["enabled"])
    rule_cols[2].metric("已停用规则", rules["disabled"])
    if rules_list:
        disabled_rules = [item for item in rules_list if not item.get("enabled")]
        if disabled_rules:
            disabled_text = "、".join(
                f"{item.get('rule_code', '')} {item.get('rule_name', '')}"
                for item in disabled_rules
            )
            st.caption(f"已停用规则：{disabled_text}")
        else:
            st.caption("当前全部审核规则均已启用。")
    else:
        st.caption("规则明细暂不可用，仅显示汇总数量。")

    with st.container(border=True):
        recent_header_cols = st.columns([4, 1], vertical_alignment="bottom")
        recent_header_cols[0].markdown(
            '<div class="card-heading">最近单据</div>',
            unsafe_allow_html=True,
        )
        if recent_header_cols[1].button(
            "查看全部单据",
            key="dashboard_view_all_documents",
            use_container_width=True,
        ):
            navigate_to("单据管理")

        if recent_error:
            st.warning(f"最近单据加载失败：{recent_error}")
            return
        if not recent_items:
            st.info("暂无单据数据，请先上传单据。")
            if st.button("前往单据上传", key="dashboard_go_upload"):
                navigate_to("单据上传")
            return
        rows = [
            {
                "文件名": item["original_filename"],
                "类型": label(DOC_TYPE_LABELS, item["doc_type"]),
                "工作流状态": label(WORKFLOW_LABELS, item["workflow_status"]),
                "抽取状态": label(EXTRACTION_STATUS_LABELS, item.get("extraction_status"))
                if item.get("extraction_status")
                else "-",
                "创建时间": format_datetime(item["created_at"]),
            }
            for item in recent_items
        ]
        st.dataframe(rows, use_container_width=True, hide_index=True)
