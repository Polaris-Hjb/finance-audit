"""制度问答页面（轻量对话界面，每个问题独立检索）。"""

from __future__ import annotations

import html

import streamlit as st

from api_client import ApiError, ask_rag, reindex_rag
from components import render_page_header, status_pill

EXAMPLE_QUESTIONS = [
    "上海出差住宿费每晚最多能报销多少？",
    "业务招待费单次最多可以报销多少？",
    "合同累计付款超过合同金额怎么办？",
    "出差结束后多久内要提交报销单？",
]


def _ask_question(question: str, top_k: int) -> dict:
    try:
        return ask_rag(question, top_k=top_k)
    except ApiError as exc:
        return {"error": str(exc)}


def _render_answer(item: dict) -> None:
    question = item["question"]
    result = item.get("result") or {}
    with st.chat_message("user"):
        st.markdown(question)
    with st.chat_message("assistant"):
        if result.get("error"):
            st.error(f"问答失败：{result['error']}")
            return
        if result.get("refused"):
            st.markdown(status_pill("已拒答", "warning"), unsafe_allow_html=True)
            st.write(result.get("answer") or "根据现有财务制度无法回答该问题。")
        else:
            st.markdown(status_pill("已依据制度回答", "success"), unsafe_allow_html=True)
            st.markdown(result.get("answer") or "")
            citations = result.get("citations") or []
            if citations:
                st.markdown("**引用来源**")
                for citation in citations:
                    with st.container(border=True):
                        st.markdown(
                            f"**[{citation['index']}] {html.escape(str(citation['policy_title']))} · "
                            f"{html.escape(str(citation['section']))}**"
                        )
                        st.caption(
                            f"文件：{citation['source_file']}｜片段序号：{citation['chunk_index']}｜"
                            f"相似度：{citation['score']:.4f}"
                        )
                        st.write(citation["excerpt"])
        top_score = result.get("top_score")
        st.caption(
            f"检索片段 {result.get('retrieved_count', 0)} 个"
            f"｜最高相似度 {f'{top_score:.4f}' if top_score is not None else '-'}"
            f"｜耗时 {result.get('latency_ms', 0)} ms"
            f"｜Token {result.get('prompt_tokens', 0)}/{result.get('completion_tokens', 0)}"
            f"｜模型尝试 {result.get('attempts', 0)} 次"
        )


def render() -> None:
    render_page_header(
        "制度问答",
        "基于本地合成的 7 份财务制度文档检索并生成回答，回答附带引用来源；没有制度依据时明确拒答。",
    )

    with st.expander("知识库维护与检索设置"):
        st.caption("制度文档位于 data/policies；修改后需重建向量索引。当前每个问题独立检索，不携带多轮上下文。")
        settings_cols = st.columns([2, 1, 1], vertical_alignment="bottom")
        top_k = settings_cols[0].slider("检索片段数量 top_k", min_value=1, max_value=8, value=4)
        with settings_cols[1]:
            if st.button("重建制度索引", key="qa_reindex", use_container_width=True):
                with st.spinner("正在重建索引（加载本地嵌入模型约需 10~20 秒）..."):
                    try:
                        result = reindex_rag()
                    except ApiError as exc:
                        st.error(f"重建索引失败：{exc}")
                    else:
                        st.success(
                            f"索引已重建：制度 {result['document_count']} 份，"
                            f"片段 {result['chunk_count']} 个，嵌入模型 {result.get('embedding_model') or '-'}"
                        )
        with settings_cols[2]:
            if st.button("清空对话", key="qa_clear", use_container_width=True):
                st.session_state["qa_history"] = []
                st.rerun()

    history: list[dict] = st.session_state.setdefault("qa_history", [])

    prompt = st.chat_input("请输入财务制度问题，例如：上海出差住宿费每晚最多能报销多少？")
    if prompt and prompt.strip():
        clean_question = prompt.strip()
        result = _ask_question(clean_question, int(top_k))
        history.append({"question": clean_question, "result": result})

    if not history:
        st.markdown(
            """
            <div class="qa-welcome">
                <div class="qa-welcome-title">可以这样问</div>
                <div class="qa-welcome-text">
                    覆盖差旅费、业务招待费、费用报销、发票管理、采购合同与付款、供应商黑名单、财务审批权限等制度。
                    点击下方示例问题，或在底部输入框直接提问。
                </div>
            </div>
            """,
            unsafe_allow_html=True,
        )
        example_cols = st.columns(2)
        for index, example in enumerate(EXAMPLE_QUESTIONS):
            if example_cols[index % 2].button(
                example,
                key=f"qa_example_{index}",
                use_container_width=True,
            ):
                result = _ask_question(example, int(top_k))
                history.append({"question": example, "result": result})
                st.rerun()

    if history:
        st.caption(f"当前会话共 {len(history)} 轮问答（每个问题独立检索，不共享上下文）")
        for item in history:
            _render_answer(item)
    else:
        st.caption("尚未提问。你可以点击上方示例问题，或在底部输入框开始提问。")
