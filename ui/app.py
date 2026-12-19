"""Streamlit 页面入口：阶段 1 仅展示项目标题与后端健康状态。"""

import os

import httpx
import streamlit as st

API_BASE_URL = os.getenv("API_BASE_URL", "http://127.0.0.1:8000").rstrip("/")

st.set_page_config(page_title="财务单据智能审核", layout="wide")
st.title("企业财务单据智能审核与制度问答系统")
st.caption("阶段 1：项目骨架已就绪，后续阶段将接入单据上传、审核、复核与制度问答。")

st.subheader("后端服务状态")
try:
    response = httpx.get(f"{API_BASE_URL}/health", timeout=3.0)
    response.raise_for_status()
    data = response.json()
    if data.get("status") == "ok":
        st.success("后端服务连接正常")
    else:
        st.warning("后端服务已连接，但状态异常")
    st.json(data)
except httpx.HTTPError as exc:
    st.error(f"无法连接后端服务：{API_BASE_URL}/health")
    st.caption(str(exc))

st.info(f"当前 API 地址：{API_BASE_URL}（可通过环境变量 API_BASE_URL 修改）")
