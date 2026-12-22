"""Streamlit 页面公共展示组件、样式与中文标签映射。"""

from __future__ import annotations

import html
import json
from datetime import datetime, timedelta, timezone
from typing import Any

import streamlit as st

DOC_TYPE_LABELS = {
    "invoice": "发票",
    "expense_report": "报销单",
    "contract_payment": "合同/付款申请",
    "unknown": "未知类型",
}

PARSE_STATUS_LABELS = {
    "uploaded": "已上传",
    "parsed": "已解析",
    "parse_failed": "解析失败",
}

EXTRACTION_STATUS_LABELS = {
    "succeeded": "抽取成功",
    "failed": "抽取失败",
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

LLM_PROVIDER_LABELS = {
    "openai_compatible": "OpenAI 兼容",
    "openai": "OpenAI",
    "mock": "Mock 模式",
}

DB_STATUS_LABELS = {"ok": "正常", "error": "异常"}

FIELD_LABELS = {
    "invoice": {
        "invoice_code": "发票代码",
        "invoice_number": "发票号码",
        "invoice_date": "开票日期",
        "buyer_name": "购买方名称",
        "buyer_tax_id": "购买方纳税人识别号",
        "seller_name": "销售方名称",
        "seller_tax_id": "销售方纳税人识别号",
        "amount_excluding_tax": "不含税金额",
        "tax_amount": "税额",
        "total_amount": "价税合计",
        "total_amount_cn": "价税合计（大写）",
        "remark": "备注",
    },
    "expense_report": {
        "report_number": "报销单号",
        "applicant": "报销人",
        "department": "部门",
        "submit_date": "提交日期",
        "total_amount": "合计金额",
        "remark": "备注",
    },
    "contract_payment": {
        "contract_number": "合同编号",
        "party_a": "甲方（付款方）",
        "party_b": "乙方（收款方）",
        "contract_amount": "合同金额",
        "payment_terms": "付款安排",
        "contract_start_date": "合同开始日期",
        "contract_end_date": "合同结束日期",
        "paid_amount": "累计已付款",
        "current_payment_amount": "本次申请付款",
        "cumulative_payment_amount": "累计付款合计",
        "remark": "备注",
    },
}

ITEM_FIELD_LABELS = {
    "invoice": {
        "name": "货物或服务名称",
        "quantity": "数量",
        "unit_price": "单价",
        "amount": "金额",
        "tax_rate": "税率",
        "tax_amount": "税额",
    },
    "expense_report": {
        "expense_type": "费用类型",
        "occurred_date": "发生日期",
        "amount": "金额",
        "description": "说明",
        "invoice_number": "发票号码",
    },
}

RUNNABLE_WORKFLOW_STATUSES = ("parsed", "extraction_failed", "extracted")

STYLE_BLOCK = """
<style>
:root {
    --fa-primary: #2563eb;
    --fa-primary-dark: #1d4ed8;
    --fa-ink: #0f172a;
    --fa-muted: #64748b;
    --fa-border: #e2e8f0;
    --fa-bg: #f4f7fb;
}
html, body, [class*="css"] {
    font-family: "Microsoft YaHei", "PingFang SC", "Noto Sans SC", -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif;
}
.stApp {
    background: linear-gradient(180deg, #eaf2ff 0%, #f4f7fb 320px, #f4f7fb 100%);
}
header[data-testid="stHeader"] { background: transparent; }
#MainMenu, footer { visibility: hidden; }
header[data-testid="stHeader"] [data-testid="stToolbar"],
[data-testid="stToolbar"],
[data-testid="stAppDeployButton"],
[data-testid="stStatusWidget"],
[data-testid="stDecoration"] {
    display: none !important;
    visibility: hidden !important;
}
.block-container {
    padding: 1.5rem 2.25rem 3rem !important;
    max-width: 1360px;
}
h3 {
    font-size: 18px !important;
    font-weight: 700 !important;
    color: var(--fa-ink);
    margin: 0.9rem 0 0.55rem !important;
    letter-spacing: 0 !important;
}
h4 {
    font-size: 15px !important;
    font-weight: 700 !important;
    color: var(--fa-ink);
    margin: 0.6rem 0 0.5rem !important;
}
hr {
    margin: 0.75rem 0 !important;
    border-color: var(--fa-border) !important;
}
section[data-testid="stSidebar"] {
    background: #ffffff;
    border-right: 1px solid var(--fa-border);
}
section[data-testid="stSidebar"] > div { padding-top: 1.2rem; }
.sidebar-brand {
    display: flex;
    align-items: center;
    gap: 12px;
    padding: 2px 2px 14px;
}
.sidebar-brand-mark {
    width: 40px;
    height: 40px;
    border-radius: 12px;
    background: linear-gradient(135deg, #1d4ed8, #3b82f6);
    color: #ffffff;
    display: flex;
    align-items: center;
    justify-content: center;
    font-weight: 700;
    font-size: 18px;
    box-shadow: 0 6px 16px rgba(37, 99, 235, .25);
    flex-shrink: 0;
}
.sidebar-brand-title {
    font-weight: 700;
    font-size: 16px;
    color: var(--fa-ink);
    line-height: 1.25;
}
.sidebar-brand-sub {
    font-size: 12px;
    color: var(--fa-muted);
    margin-top: 2px;
    line-height: 1.4;
}
.sidebar-status {
    display: flex;
    flex-direction: column;
    gap: 4px;
    padding: 12px 14px;
    border-radius: 12px;
    background: #f8fafc;
    border: 1px solid var(--fa-border);
    margin: 4px 0 4px;
}
.sidebar-status-row {
    display: flex;
    align-items: center;
    gap: 8px;
    font-size: 13px;
    font-weight: 600;
    color: var(--fa-ink);
}
.sidebar-status-dot {
    width: 8px;
    height: 8px;
    border-radius: 50%;
    background: #16a34a;
    box-shadow: 0 0 0 3px rgba(22, 163, 74, .15);
    flex-shrink: 0;
}
.sidebar-status-dot.error {
    background: #dc2626;
    box-shadow: 0 0 0 3px rgba(220, 38, 38, .15);
}
.sidebar-status-meta {
    font-size: 12px;
    color: var(--fa-muted);
    line-height: 1.55;
    word-break: break-word;
}
.sidebar-section-label {
    font-size: 11px;
    color: #94a3b8;
    letter-spacing: 1.2px;
    margin: 6px 2px 4px;
}
section[data-testid="stSidebar"] div[role="radiogroup"] { gap: 4px; }
section[data-testid="stSidebar"] div[role="radiogroup"] > label {
    padding: 10px 12px;
    border-radius: 10px;
    margin-bottom: 2px;
    width: 100%;
    transition: background .15s ease;
}
section[data-testid="stSidebar"] div[role="radiogroup"] > label:hover { background: #eff6ff; }
section[data-testid="stSidebar"] div[role="radiogroup"] > label:has(input:checked) {
    background: #dbeafe;
    color: #1d4ed8;
    font-weight: 600;
}
.main-hero {
    background: linear-gradient(120deg, #0f2a5f 0%, #1d4ed8 55%, #2563eb 100%);
    border-radius: 16px;
    padding: 17px 22px;
    color: #ffffff;
    box-shadow: 0 12px 28px rgba(30, 64, 175, .20);
    margin-bottom: 16px;
}
.hero-eyebrow {
    font-size: 11px;
    letter-spacing: 1.6px;
    opacity: .78;
    margin-bottom: 4px;
}
.hero-title {
    font-size: 23px;
    font-weight: 700;
    letter-spacing: .2px;
    margin: 0 0 4px;
    line-height: 1.35;
}
.hero-subtitle {
    font-size: 13px;
    opacity: .88;
    line-height: 1.55;
}
.hero-meta {
    display: flex;
    gap: 6px;
    flex-wrap: wrap;
    margin-top: 10px;
}
.hero-chip {
    font-size: 11px;
    padding: 3px 9px;
    border-radius: 999px;
    background: rgba(255, 255, 255, .14);
    border: 1px solid rgba(255, 255, 255, .22);
}
.page-header {
    margin: 2px 0 14px;
    padding-left: 16px;
    border-left: 4px solid var(--fa-primary);
}
.section-header {
    margin: 20px 0 12px;
    padding-left: 16px;
    border-left: 4px solid var(--fa-primary);
}
.section-title {
    font-size: 18px;
    font-weight: 700;
    color: var(--fa-ink);
    line-height: 1.35;
    margin: 0;
}
.card-heading {
    font-size: 15px;
    font-weight: 700;
    color: var(--fa-ink);
    line-height: 1.4;
    padding: 2px 0;
}
.page-title {
    font-size: 22px;
    font-weight: 700;
    color: var(--fa-ink);
    margin: 0;
    line-height: 1.35;
}
.page-subtitle {
    font-size: 13px;
    color: var(--fa-muted);
    margin-top: 4px;
    line-height: 1.55;
}
.detail-header {
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 12px;
    flex-wrap: wrap;
    margin: 4px 0 14px;
}
.detail-title {
    font-size: 20px;
    font-weight: 700;
    color: var(--fa-ink);
    line-height: 1.35;
}
.detail-pills {
    display: flex;
    gap: 8px;
    flex-wrap: wrap;
}
.qa-welcome {
    background: #ffffff;
    border: 1px solid var(--fa-border);
    border-radius: 16px;
    padding: 18px 20px;
    margin: 8px 0 14px;
    box-shadow: 0 4px 14px rgba(15, 23, 42, .04);
}
.qa-welcome-title {
    font-size: 16px;
    font-weight: 700;
    color: var(--fa-ink);
    margin-bottom: 6px;
}
.qa-welcome-text {
    font-size: 13px;
    color: var(--fa-muted);
    line-height: 1.65;
}
div[data-testid="stMetric"] {
    background: #ffffff;
    border: 1px solid var(--fa-border);
    border-radius: 14px;
    padding: 18px 20px;
    box-shadow: 0 4px 14px rgba(15, 23, 42, .05);
}
div[data-testid="stMetric"] label {
    color: var(--fa-muted);
    font-size: 13px;
}
div[data-testid="stMetricValue"] {
    color: var(--fa-ink);
    font-weight: 700;
}
div[data-testid="stVerticalBlockBorderWrapper"] {
    background: #ffffff;
    border-radius: 16px;
    border-color: var(--fa-border);
    box-shadow: 0 4px 14px rgba(15, 23, 42, .04);
    padding: 1.15rem 1.25rem !important;
}
/* 卡片内部的指标扁平化，避免卡片套卡片的双层边框与不协调边距 */
div[data-testid="stVerticalBlockBorderWrapper"] div[data-testid="stMetric"] {
    background: transparent;
    border: none;
    box-shadow: none;
    padding: 6px 10px;
}
div[data-testid="stVerticalBlockBorderWrapper"] div[data-testid="stMetricValue"] {
    font-size: 22px;
}
div[data-testid="stVerticalBlockBorderWrapper"] div[data-testid="stMetricLabel"] {
    font-size: 12px;
}
div[data-testid="stAlert"] {
    border-radius: 10px;
}
.stButton > button,
div[data-testid="stFormSubmitButton"] button {
    border-radius: 10px;
    font-weight: 500;
    transition: all .15s ease;
}
.stButton > button[kind="primary"],
div[data-testid="stFormSubmitButton"] button[kind="primary"] {
    background: linear-gradient(135deg, #2563eb, #1d4ed8);
    border: none;
    box-shadow: 0 6px 14px rgba(37, 99, 235, .22);
}
.stButton > button[kind="primary"]:hover,
div[data-testid="stFormSubmitButton"] button[kind="primary"]:hover {
    filter: brightness(1.05);
    transform: translateY(-1px);
}
div[data-testid="stTabs"] button[data-baseweb="tab"] {
    padding: 8px 16px;
    font-weight: 500;
}
div[data-testid="stChatMessage"] {
    background: #ffffff;
    border: 1px solid var(--fa-border);
    border-radius: 14px;
    padding: 12px 14px;
    box-shadow: 0 3px 10px rgba(15, 23, 42, .04);
    margin-bottom: 10px;
}
.status-pill {
    display: inline-flex;
    align-items: center;
    gap: 6px;
    padding: 4px 10px;
    border-radius: 999px;
    font-size: 12px;
    font-weight: 600;
    border: 1px solid transparent;
    white-space: nowrap;
}
.status-pill .dot {
    width: 6px;
    height: 6px;
    border-radius: 50%;
    background: currentColor;
}
.tone-success { background:#ecfdf5; color:#047857; border-color:#a7f3d0; }
.tone-warning { background:#fffbeb; color:#b45309; border-color:#fde68a; }
.tone-danger { background:#fef2f2; color:#b91c1c; border-color:#fecaca; }
.tone-info { background:#eff6ff; color:#1d4ed8; border-color:#bfdbfe; }
.tone-neutral { background:#f1f5f9; color:#475569; border-color:#e2e8f0; }
.alert-title {
    font-size: 14px;
    font-weight: 700;
    color: var(--fa-ink);
    margin-bottom: 4px;
}
.uploader-hint {
    font-size: 13px;
    color: var(--fa-muted);
    margin: -2px 0 8px;
    line-height: 1.55;
}
/* 将 Streamlit 1.41 文件上传组件内置英文替换为中文 */
[data-testid="stFileUploaderDropzoneInstructions"] { display: none !important; }
[data-testid="stFileUploaderDropzone"]::before {
    content: "将单据文件拖拽到此区域，或点击右侧按钮选择文件";
    font-size: 14px;
    font-weight: 500;
    color: #475569;
    margin-right: auto;
    padding-right: 12px;
    line-height: 1.5;
}
[data-testid="stFileUploaderDropzone"] button {
    font-size: 0 !important;
}
[data-testid="stFileUploaderDropzone"] button::after {
    content: "选择文件";
    font-size: 14px;
    font-weight: 500;
}
[data-testid="stFileUploaderDropzone"] small {
    display: none !important;
}
.meta-grid {
    display: grid;
    grid-template-columns: repeat(auto-fit, minmax(165px, 1fr));
    gap: 8px;
    margin: 10px 0 4px;
}
.meta-item {
    background: #f8fafc;
    border: 1px solid #eef2f7;
    border-radius: 10px;
    padding: 10px 14px;
    min-width: 0;
}
.meta-label {
    font-size: 11px;
    color: #94a3b8;
    margin-bottom: 2px;
}
.meta-value {
    font-size: 13px;
    font-weight: 500;
    color: #334155;
    line-height: 1.5;
    word-break: break-all;
}
.meta-value.nowrap { white-space: nowrap; }
.chart-card {
    background: #ffffff;
    border: 1px solid var(--fa-border);
    border-radius: 16px;
    box-shadow: 0 4px 14px rgba(15, 23, 42, .04);
    padding: 16px 20px;
    min-height: 198px;
    display: flex;
    flex-direction: column;
    box-sizing: border-box;
}
.chart-header {
    display: flex;
    align-items: baseline;
    justify-content: space-between;
    gap: 8px;
    margin-bottom: 10px;
}
.chart-title {
    font-size: 15px;
    font-weight: 700;
    color: var(--fa-ink);
}
.chart-total {
    font-size: 12px;
    color: #94a3b8;
    white-space: nowrap;
}
.bar-list {
    flex: 1;
    display: flex;
    flex-direction: column;
    justify-content: center;
    gap: 7px;
}
.bar-row {
    display: flex;
    align-items: center;
    gap: 10px;
    min-height: 20px;
}
.bar-label {
    width: 78px;
    flex-shrink: 0;
    text-align: right;
    font-size: 13px;
    color: #334155;
    white-space: nowrap;
    overflow: hidden;
    text-overflow: ellipsis;
}
.bar-track {
    flex: 1;
    height: 11px;
    background: #f1f5f9;
    border-radius: 999px;
    overflow: hidden;
}
.bar-fill {
    height: 100%;
    border-radius: 999px;
    transition: width .2s ease;
}
.bar-value {
    width: 24px;
    flex-shrink: 0;
    text-align: right;
    font-size: 13px;
    font-weight: 600;
    color: #334155;
}
.bar-row.zero .bar-label,
.bar-row.zero .bar-value {
    color: #cbd5e1;
    font-weight: 400;
}
.bar-row.zero .bar-track {
    background: #f8fafc;
}
.chart-empty {
    flex: 1;
    display: flex;
    align-items: center;
    justify-content: center;
    color: #94a3b8;
    font-size: 13px;
}
.chart-note {
    margin-top: 12px;
    padding-top: 9px;
    border-top: 1px dashed #eef2f7;
    text-align: left;
    font-size: 12px;
    color: #94a3b8;
    line-height: 1.55;
}
.raw-json {
    margin-top: 10px;
    border: 1px solid var(--fa-border);
    border-radius: 10px;
    background: #ffffff;
    overflow: hidden;
}
.raw-json summary {
    cursor: pointer;
    padding: 8px 12px;
    font-size: 13px;
    font-weight: 500;
    color: #475569;
    background: #f8fafc;
    user-select: none;
}
.raw-json summary:hover { color: var(--fa-primary); }
.raw-json pre {
    margin: 0;
    padding: 12px;
    font-size: 12px;
    line-height: 1.6;
    color: #334155;
    background: #ffffff;
    white-space: pre-wrap;
    word-break: break-all;
    max-height: 340px;
    overflow: auto;
    font-family: Consolas, "Courier New", monospace;
}
</style>
"""


def inject_global_styles() -> None:
    """注入全局自定义样式。"""
    st.markdown(STYLE_BLOCK, unsafe_allow_html=True)


def label(mapping: dict[str, str], value: str | None) -> str:
    if value is None:
        return "-"
    return mapping.get(value, value)


def format_datetime(value: str | None) -> str:
    """接口时间统一按 UTC 返回，展示时转换为北京时间（UTC+8）。"""
    if not value:
        return "-"
    text = str(value).strip()
    try:
        parsed = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        return text.replace("T", " ").replace("+00:00", "")[:19]
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone(timedelta(hours=8))).strftime("%Y-%m-%d %H:%M:%S")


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


def render_app_header() -> None:
    st.markdown(
        """
        <div class="main-hero">
            <div class="hero-eyebrow">财务共享中心 · 智能审核工作台</div>
            <div class="hero-title">企业财务单据智能审核与制度问答系统</div>
            <div class="hero-subtitle">单据解析 · LLM 结构化抽取 · 规则审核 · 人工复核 · 制度 RAG 问答</div>
            <div class="hero-meta">
                <span class="hero-chip">PDF / DOCX / XLSX 解析</span>
                <span class="hero-chip">LangGraph 工作流</span>
                <span class="hero-chip">10 条配置化审核规则</span>
                <span class="hero-chip">制度问答引用与拒答</span>
            </div>
        </div>
        """,
        unsafe_allow_html=True,
    )


def render_page_header(title: str, subtitle: str = "") -> None:
    subtitle_html = f'<div class="page-subtitle">{html.escape(subtitle)}</div>' if subtitle else ""
    st.markdown(
        f'<div class="page-header"><div class="page-title">{html.escape(title)}</div>{subtitle_html}</div>',
        unsafe_allow_html=True,
    )


def render_section_header(title: str) -> None:
    st.markdown(
        f'<div class="section-header"><div class="section-title">{html.escape(title)}</div></div>',
        unsafe_allow_html=True,
    )


def workflow_tone(status: str | None) -> str:
    return {
        "archived": "success",
        "pending_review": "warning",
        "rejected": "danger",
        "parse_failed": "danger",
        "extraction_failed": "danger",
        "parsed": "info",
        "extracted": "info",
        "uploaded": "neutral",
    }.get(status or "", "neutral")


def decision_tone(decision: str | None) -> str:
    return {
        "auto_approved": "success",
        "needs_manual_review": "warning",
        "rejected": "danger",
    }.get(decision or "", "neutral")


def review_tone(status: str | None) -> str:
    return {
        "pending": "warning",
        "approved": "success",
        "rejected": "danger",
        "cancelled": "neutral",
    }.get(status or "", "neutral")


def status_pill(text: str, tone: str) -> str:
    return f'<span class="status-pill tone-{tone}"><span class="dot"></span>{html.escape(text)}</span>'


def workflow_pill(status: str | None) -> str:
    return status_pill(label(WORKFLOW_LABELS, status), workflow_tone(status))


def decision_pill(decision: str | None) -> str:
    return status_pill(label(DECISION_LABELS, decision), decision_tone(decision))


def review_pill(status: str | None) -> str:
    return status_pill(label(REVIEW_STATUS_LABELS, status), review_tone(status))


def _format_field_value(value: Any) -> Any:
    if value is None:
        return "-"
    if isinstance(value, bool):
        return "是" if value else "否"
    if isinstance(value, (dict, list)):
        return json.dumps(value, ensure_ascii=False)
    return value


def render_extraction_fields(fields: dict[str, Any] | None, doc_type: str | None = None) -> None:
    if not fields:
        st.info("暂无抽取字段")
        return
    field_labels = FIELD_LABELS.get(doc_type or "", {})
    item_labels = ITEM_FIELD_LABELS.get(doc_type or "", {})
    items = fields.get("items")
    if isinstance(items, list) and items:
        st.markdown("**明细列表**")
        translated_items = [
            {item_labels.get(key, key): _format_field_value(value) for key, value in item.items()}
            for item in items
            if isinstance(item, dict)
        ]
        st.dataframe(translated_items, use_container_width=True, hide_index=True)
    scalar_rows = [
        {"字段": field_labels.get(key, key), "值": _format_field_value(value)}
        for key, value in fields.items()
        if key != "items"
    ]
    if scalar_rows:
        st.dataframe(scalar_rows, use_container_width=True, hide_index=True)
    raw_json = html.escape(json.dumps(fields, ensure_ascii=False, indent=2))
    st.markdown(
        f'<details class="raw-json"><summary>查看原始 JSON 字段</summary><pre>{raw_json}</pre></details>',
        unsafe_allow_html=True,
    )


def render_meta_grid(items: list[tuple[str, str]]) -> None:
    """渲染自适应信息网格，完整展示时间、编号等较长字段。"""
    cells = []
    for item_label, value in items:
        nowrap_class = " nowrap" if len(str(value)) <= 19 else ""
        cells.append(
            f'<div class="meta-item">'
            f'<div class="meta-label">{html.escape(item_label)}</div>'
            f'<div class="meta-value{nowrap_class}">{html.escape(str(value))}</div>'
            f"</div>"
        )
    st.markdown(f'<div class="meta-grid">{"".join(cells)}</div>', unsafe_allow_html=True)


def render_bar_chart_card(
    title: str,
    counts: dict[str, int],
    labels_map: dict[str, str],
    order: list[str],
    color_map: dict[str, str],
    total_text: str,
    empty_text: str = "暂无数据",
) -> None:
    """渲染统一卡片样式横向条形图；只展示数量大于 0 的状态，零值以底部说明弱化。"""
    values = {key: int(counts.get(key, 0) or 0) for key in order}
    visible_keys = [key for key in order if values[key] > 0]
    max_count = max(values.values(), default=0)
    if max_count <= 0:
        body = f'<div class="chart-empty">{html.escape(empty_text)}</div>'
        note = ""
    else:
        rows = []
        for key in visible_keys:
            count = values[key]
            row_label = html.escape(label(labels_map, key))
            color = color_map.get(key, "#2563eb")
            width = count / max_count * 100 if max_count else 0
            fill_style = f"width:{width:.1f}%;background:{color};"
            rows.append(
                f'<div class="bar-row" title="{row_label}：{count}">'
                f'<div class="bar-label">{row_label}</div>'
                f'<div class="bar-track"><div class="bar-fill" style="{fill_style}"></div></div>'
                f'<div class="bar-value">{count}</div>'
                f"</div>"
            )
        body = f'<div class="bar-list">{"".join(rows)}</div>'
        hidden_keys = [key for key in order if values[key] == 0]
        hidden_labels = "、".join(label(labels_map, key) for key in hidden_keys)
        note = (
            f'<div class="chart-note">当前为 0 的其他状态：{html.escape(hidden_labels)}</div>'
            if hidden_keys
            else ""
        )
    st.markdown(
        f'<div class="chart-card">'
        f'<div class="chart-header"><div class="chart-title">{html.escape(title)}</div>'
        f'<div class="chart-total">{html.escape(total_text)}</div></div>'
        f"{body}{note}</div>",
        unsafe_allow_html=True,
    )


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
