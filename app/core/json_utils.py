"""从 LLM 输出中稳健解析 JSON 对象的公共工具。"""

from __future__ import annotations

import json
from json import JSONDecodeError
from typing import Any


def strip_code_fence(content: str) -> str:
    """去掉模型可能附带的 Markdown 代码块标记。"""
    text = content.strip()
    if text.startswith("```"):
        lines = text.splitlines()
        if lines and lines[0].startswith("```"):
            lines = lines[1:]
        if lines and lines[-1].strip() == "```":
            lines = lines[:-1]
        text = "\n".join(lines).strip()
    return text


def parse_json_object(content: str) -> dict[str, Any]:
    """从模型输出中解析 JSON 对象，兼容代码块或前后多余文字。"""
    text = strip_code_fence(content)
    try:
        payload = json.loads(text)
    except JSONDecodeError:
        start, end = text.find("{"), text.rfind("}")
        if start == -1 or end <= start:
            raise ValueError("LLM 输出不是合法的 JSON 对象") from None
        try:
            payload = json.loads(text[start : end + 1])
        except JSONDecodeError as exc:
            raise ValueError(f"LLM 输出不是合法的 JSON：{exc.msg}") from exc
    if not isinstance(payload, dict):
        raise ValueError("LLM 输出必须是 JSON 对象")
    return payload
