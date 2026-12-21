"""数据看板页面。"""

from __future__ import annotations

import pandas as pd
import streamlit as st

from api_client import ApiError, get_dashboard_summary, list_documents
from components import (
    DECISION_LABELS,
    DOC_TYPE_LABELS,
    REVIEW_STATUS_LABELS,
    WORKFLOW_LABELS,
    format_datetime,
    label,
)


def _render_bar_chart(counts: dict[str, int], labels_map: dict[str, str], title: str) -> None:
    st.markdown(f"**{title}**")
    rows = [
        {"状态": label(labels_map, key), "数量": int(value)}
        for key, value in counts.items()
    ]
    if not rows or all(row["数量"] == 0 for row in rows):
        st.info("暂无数据")
        return
    frame = pd.DataFrame(rows).set_index("状态")
    st.bar_chart(frame, height=240)


def render() -> None:
    st.subheader("数据看板")
    header_cols = st.columns([5, 1])
    header_cols[0].caption("汇总单据工作流、规则审核、人工复核、LLM 抽取与制度问答运行指标。")
    if header_cols[1].button("刷新数据", key="dashboard_refresh"):
        st.rerun()

    try:
        summary = get_dashboard_summary()
    except ApiError as exc:
        st.error(f"加载看板失败：{exc}")
        return

    documents = summary["documents"]
    reviews = summary["reviews"]
    extraction = summary["extraction"]
    audit = summary["audit"]
    rag = summary["rag"]
    rules = summary["rules"]

    kpi_cols = st.columns(6)
    kpi_cols[0].metric("单据总数", documents["total"])
    kpi_cols[1].metric("已归档", documents["by_workflow_status"].get("archived", 0))
    kpi_cols[2].metric("待复核任务", reviews["pending"])
    kpi_cols[3].metric("已驳回单据", documents["by_workflow_status"].get("rejected", 0))
    kpi_cols[4].metric("制度问答次数", rag["total_questions"])
    kpi_cols[5].metric("问答拒答率", f"{rag['refusal_rate'] * 100:.1f}%")

    st.divider()
    chart_cols = st.columns(3)
    with chart_cols[0]:
        _render_bar_chart(documents["by_workflow_status"], WORKFLOW_LABELS, "单据工作流状态")
    with chart_cols[1]:
        _render_bar_chart(
            {
                "auto_approved": audit["auto_approved"],
                "needs_manual_review": audit["needs_manual_review"],
                "rejected": audit["rejected"],
            },
            DECISION_LABELS,
            "审核结论分布",
        )
    with chart_cols[2]:
        _render_bar_chart(
            {
                "pending": reviews["pending"],
                "approved": reviews["approved"],
                "rejected": reviews["rejected"],
                "cancelled": reviews["cancelled"],
            },
            REVIEW_STATUS_LABELS,
            "人工复核任务",
        )

    st.divider()
    st.markdown("### 抽取与问答指标")
    metric_cols = st.columns(2)
    with metric_cols[0]:
        with st.container(border=True):
            st.markdown("**LLM 单据抽取**")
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

    st.divider()
    st.markdown("### 规则配置与最近单据")
    st.caption(
        f"审核规则共 {rules['total']} 条，启用 {rules['enabled']} 条，停用 {rules['disabled']} 条。"
    )
    try:
        recent = list_documents(limit=5)
    except ApiError as exc:
        st.warning(f"最近单据加载失败：{exc}")
        return
    if not recent["items"]:
        st.info("暂无单据数据，请先在“单据上传”页面上传单据。")
        return
    rows = [
        {
            "文件名": item["original_filename"],
            "类型": label(DOC_TYPE_LABELS, item["doc_type"]),
            "工作流状态": label(WORKFLOW_LABELS, item["workflow_status"]),
            "抽取状态": item.get("extraction_status") or "-",
            "创建时间": format_datetime(item["created_at"]),
        }
        for item in recent["items"]
    ]
    st.dataframe(rows, use_container_width=True, hide_index=True)
