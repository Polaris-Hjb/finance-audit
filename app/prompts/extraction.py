"""单据结构化抽取的提示词模板。"""

from __future__ import annotations

from app.core.llm import LLMMessage

DOC_TYPE_LABELS = {
    "invoice": "发票",
    "expense_report": "报销单",
    "contract_payment": "合同/付款申请",
}

SYSTEM_PROMPT = """你是企业财务共享中心的单据信息抽取助手。你的任务是只依据单据原文抽取字段，不得推测或编造原文中不存在的信息。
输出要求：
1. 只输出一个合法的 JSON 对象，不要输出 Markdown 代码块、解释或多余文字。
2. JSON 结构固定为 {"fields": {...}, "confidence": 0到1的小数, "field_confidence": {"字段名": 0到1的小数}, "missing_fields": ["缺失字段名"], "notes": ["异常或不确定说明"]}。
3. 原文没有的字段填 null，并写入 missing_fields；不要猜测或自行计算缺失数据。
4. 金额只输出数字，不带货币符号、千分位或“元”字，例如 1130.00；日期统一输出 YYYY-MM-DD。
5. 税率保留为字符串（例如 "13%"）；数量、单价、金额按原文数值输出。
6. confidence 表示整体抽取置信度，field_confidence 表示关键字段的置信度，取值范围均为 0 到 1。"""

FIELD_GUIDES = {
    "invoice": """- invoice_code：发票代码，字符串
- invoice_number：发票号码，字符串
- invoice_date：开票日期，YYYY-MM-DD
- buyer_name / buyer_tax_id：购买方名称 / 纳税人识别号
- seller_name / seller_tax_id：销售方名称 / 纳税人识别号
- items：货物或服务明细数组，每项包含 name（名称）、quantity（数量）、unit_price（单价）、amount（金额/不含税）、tax_rate（税率字符串）、tax_amount（税额）
- amount_excluding_tax：不含税金额合计
- tax_amount：税额合计
- total_amount：价税合计（小写金额，仅数字）
- total_amount_cn：价税合计（大写金额原文）
- remark：备注""",
    "expense_report": """- report_number：报销单号
- applicant：报销人
- department：部门
- submit_date：提交日期，YYYY-MM-DD
- items：费用明细数组，每项包含 expense_type（费用类型）、occurred_date（发生日期，YYYY-MM-DD）、amount（金额）、description（备注/说明）、invoice_number（发票号码）
- total_amount：报销合计金额
- remark：备注""",
    "contract_payment": """- contract_number：合同编号
- party_a：甲方/付款方
- party_b：乙方/收款方
- contract_amount：合同金额（含税）
- payment_terms：付款安排/付款条件摘要（保留原文关键信息）
- contract_start_date / contract_end_date：合同开始/结束日期，YYYY-MM-DD
- paid_amount：累计已付款金额（仅在原文明确出现时填写）
- current_payment_amount：本次申请付款金额
- cumulative_payment_amount：累计付款合计金额（仅在原文明确出现时填写，不要自行计算）
- remark：备注""",
}


def build_extraction_messages(doc_type: str, text: str) -> list[LLMMessage]:
    """构建结构化抽取的对话消息。"""
    label = DOC_TYPE_LABELS.get(doc_type, doc_type)
    guide = FIELD_GUIDES.get(doc_type, "")
    user_prompt = (
        f"单据类型：{label}（{doc_type}）\n"
        f"需要抽取的 fields 字段说明：\n{guide}\n\n"
        f"单据原文如下：\n<<<\n{text}\n>>>\n\n"
        "请严格按照系统要求返回 JSON 对象。"
    )
    return [
        LLMMessage(role="system", content=SYSTEM_PROMPT),
        LLMMessage(role="user", content=user_prompt),
    ]


def build_repair_message(error: str) -> LLMMessage:
    """校验失败后附加的修正指令。"""
    return LLMMessage(
        role="user",
        content=(
            f"上一次输出无法通过校验，错误信息：{error[:500]}\n"
            '请修正后仅返回一个合法的 JSON 对象，结构必须为 '
            '{"fields": {...}, "confidence": 0到1的小数, "field_confidence": {...}, '
            '"missing_fields": [...], "notes": [...]}，不要输出任何解释或 Markdown。'
        ),
    )
