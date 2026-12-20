"""制度 RAG 问答提示词模板。"""

from __future__ import annotations

from app.core.llm import LLMMessage

SYSTEM_PROMPT = """你是企业财务制度问答助手。只能依据给定的制度片段回答，不得使用片段之外的知识或编造内容。
输出要求：
1. 只输出一个合法的 JSON 对象，不要输出 Markdown 代码块、解释或多余文字。
2. 输出格式为 {"answer": "中文回答", "cited_chunk_ids": [1, 2], "insufficient_evidence": false}。
3. 仅当给定制度片段足以回答问题时，insufficient_evidence 才为 false；此时 cited_chunk_ids 必须填写实际支持答案的片段编号，且只能使用给定编号。
4. 如果给定制度片段不足以回答问题，insufficient_evidence 必须为 true，cited_chunk_ids 返回空列表，answer 简要说明现有制度无法回答。
5. 回答应准确、简洁，涉及金额、比例、时限时保留制度原文数值；不得引用未提供的制度内容。"""


def build_rag_messages(question: str, contexts: list[tuple[int, str]]) -> list[LLMMessage]:
    """构建带编号制度片段上下文的问答消息。"""
    context_block = "\n\n".join(f"[{index}]\n{text}" for index, text in contexts)
    user_prompt = (
        f"制度片段：\n{context_block}\n\n"
        f"用户问题：{question}\n\n"
        "请严格按照系统要求返回 JSON 对象。"
    )
    return [
        LLMMessage(role="system", content=SYSTEM_PROMPT),
        LLMMessage(role="user", content=user_prompt),
    ]


def build_rag_repair_message(error: str) -> LLMMessage:
    """回答 JSON 校验失败后附加的修正指令。"""
    return LLMMessage(
        role="user",
        content=(
            f"上一次输出无法通过校验，错误信息：{error[:500]}\n"
            '请修正后仅返回一个合法的 JSON 对象，格式为 '
            '{"answer": "中文回答", "cited_chunk_ids": [1], "insufficient_evidence": false}，'
            "不要输出任何解释或 Markdown。"
        ),
    )
