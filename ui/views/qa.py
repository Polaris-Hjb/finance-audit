"""制度问答页面。"""

from __future__ import annotations

import streamlit as st

from api_client import ApiError, ask_rag, reindex_rag


def render() -> None:
    st.subheader("制度问答")
    st.caption("基于本地合成的 7 份财务制度文档，回答会附带引用来源；没有制度依据时明确拒答。")

    with st.expander("制度索引维护"):
        st.caption("如果修改了 data/policies 下的制度文档，需要重建向量索引后才会生效。")
        if st.button("重建制度向量索引", key="qa_reindex"):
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

    st.caption(
        "示例问题：上海出差住宿费每晚最多能报销多少？｜业务招待费单次最多可以报销多少？｜"
        "合同累计付款超过合同金额怎么办？｜出差结束后多久内要提交报销单？"
    )
    question = st.text_area(
        "请输入你的制度问题",
        placeholder="例如：上海出差住宿费每晚最多能报销多少？",
        height=90,
    )
    top_k = st.slider("检索片段数量 top_k", min_value=1, max_value=8, value=4)
    if st.button("提交问题", type="primary", key="qa_submit"):
        if not question.strip():
            st.warning("请输入问题")
        else:
            with st.spinner("正在检索制度片段并生成回答，请稍候..."):
                try:
                    result = ask_rag(question.strip(), top_k=int(top_k))
                except ApiError as exc:
                    st.error(f"制度问答失败：{exc}")
                else:
                    st.session_state["last_qa_result"] = result

    result = st.session_state.get("last_qa_result")
    if not result:
        return

    st.divider()
    if result.get("refused"):
        st.warning(f"拒答：{result['answer']}")
    else:
        st.markdown("### 回答")
        st.success(result["answer"])
        citations = result.get("citations") or []
        if citations:
            st.markdown("#### 引用来源")
            for citation in citations:
                with st.container(border=True):
                    st.markdown(
                        f"**[{citation['index']}] {citation['policy_title']} · {citation['section']}**"
                    )
                    st.caption(
                        f"文件：{citation['source_file']}｜片段序号：{citation['chunk_index']}｜"
                        f"相似度：{citation['score']:.4f}"
                    )
                    st.write(citation["excerpt"])

    metric_cols = st.columns(5)
    metric_cols[0].metric("检索片段", result.get("retrieved_count", 0))
    metric_cols[1].metric(
        "最高相似度",
        f"{result['top_score']:.4f}" if result.get("top_score") is not None else "-",
    )
    metric_cols[2].metric("耗时(ms)", result.get("latency_ms", 0))
    metric_cols[3].metric(
        "Token(输入/输出)",
        f"{result.get('prompt_tokens', 0)} / {result.get('completion_tokens', 0)}",
    )
    metric_cols[4].metric("模型尝试", result.get("attempts", 0))
    st.caption(f"模型：{result.get('model') or '-'}｜问题：{result.get('question', '')}")
