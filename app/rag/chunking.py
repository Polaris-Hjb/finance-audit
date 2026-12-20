"""财务制度 Markdown 加载与按章节切分。"""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

DEFAULT_MAX_CHARS = 350
_HEADING_RE = re.compile(r"^(#{1,6})\s+(.+?)\s*$")
_BLANK_LINE_RE = re.compile(r"\n\s*\n")
_SENTENCE_RE = re.compile(r"(?<=[。！？；!?])")


@dataclass(frozen=True)
class PolicyChunk:
    """制度文档切分后的片段，text 包含标题与章节上下文。"""

    chunk_id: str
    policy_id: str
    policy_title: str
    section: str
    source_file: str
    chunk_index: int
    text: str


def _split_sections(content: str, fallback_title: str) -> tuple[str, list[tuple[str, str]]]:
    """按 Markdown 标题层级把制度文档拆分为章节，返回标题与 (章节路径, 正文) 列表。"""
    title = fallback_title
    stack: list[tuple[int, str]] = []
    current_lines: list[str] = []
    sections: list[tuple[str, str]] = []

    def section_name() -> str:
        names = [text for level, text in stack if level >= 2]
        return " > ".join(names) if names else "概述"

    def flush() -> None:
        body = "\n".join(current_lines).strip()
        if body:
            sections.append((section_name(), body))
        current_lines.clear()

    for line in content.splitlines():
        stripped = line.strip()
        if stripped.startswith(">"):
            # 跳过引用块中的制度编号、合成声明等元信息，避免进入检索片段
            continue
        match = _HEADING_RE.match(stripped)
        if match:
            flush()
            level = len(match.group(1))
            heading = match.group(2).strip()
            if level == 1:
                title = heading or fallback_title
                stack = [(1, title)]
            else:
                stack = [(lvl, text) for lvl, text in stack if lvl < level]
                if not stack:
                    stack = [(1, title)]
                stack.append((level, heading))
        else:
            current_lines.append(line)
    flush()
    return title, sections


def split_text(text: str, max_chars: int = DEFAULT_MAX_CHARS) -> list[str]:
    """按段落、行与句子边界把章节正文切分为不超过 max_chars 的片段。"""
    if max_chars <= 0:
        raise ValueError("max_chars 必须大于 0")
    text = text.strip()
    if not text:
        return []
    if len(text) <= max_chars:
        return [text]

    units: list[str] = []
    for block in _BLANK_LINE_RE.split(text):
        block = block.strip()
        if not block:
            continue
        if len(block) <= max_chars:
            units.append(block)
            continue
        for line in block.splitlines():
            line = line.strip()
            if not line:
                continue
            if len(line) <= max_chars:
                units.append(line)
                continue
            for sentence in _SENTENCE_RE.split(line):
                sentence = sentence.strip()
                if not sentence:
                    continue
                if len(sentence) <= max_chars:
                    units.append(sentence)
                else:
                    for start in range(0, len(sentence), max_chars):
                        piece = sentence[start : start + max_chars].strip()
                        if piece:
                            units.append(piece)

    chunks: list[str] = []
    current = ""
    for unit in units:
        candidate = f"{current}\n{unit}" if current else unit
        if len(candidate) <= max_chars:
            current = candidate
        else:
            if current:
                chunks.append(current)
            current = unit
    if current:
        chunks.append(current)
    return chunks


def build_policy_chunks(
    policy_dir: str | Path,
    max_chars: int = DEFAULT_MAX_CHARS,
) -> tuple[list[PolicyChunk], int]:
    """读取目录下全部 .md 制度文档并切分，返回片段列表与文档数量。"""
    directory = Path(policy_dir)
    if not directory.exists():
        return [], 0
    files = sorted(path for path in directory.glob("*.md") if path.is_file())
    chunks: list[PolicyChunk] = []
    for file_path in files:
        content = file_path.read_text(encoding="utf-8")
        title, sections = _split_sections(content, file_path.stem)
        chunk_index = 0
        for section, body in sections:
            for piece in split_text(body, max_chars):
                header = f"《{title}》 {section}" if section and section != "概述" else f"《{title}》"
                chunks.append(
                    PolicyChunk(
                        chunk_id=f"{file_path.stem}-{chunk_index:03d}",
                        policy_id=file_path.stem,
                        policy_title=title,
                        section=section or "概述",
                        source_file=file_path.name,
                        chunk_index=chunk_index,
                        text=f"{header}\n{piece}",
                    )
                )
                chunk_index += 1
    return chunks, len(files)
