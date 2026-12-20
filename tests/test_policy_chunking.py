"""制度文档切分测试。"""

from app.rag.chunking import PolicyChunk, build_policy_chunks, split_text


def test_build_policy_chunks_splits_by_heading_and_keeps_context(tmp_path) -> None:
    policy_dir = tmp_path / "policies"
    policy_dir.mkdir()
    (policy_dir / "差旅费管理办法.md").write_text(
        """# 差旅费管理办法

> 合成样例声明，不计入片段。

## 住宿费标准

一线城市每人每晚不超过 500 元。

### 一线城市

北京、上海、广州、深圳。

## 报销时限

出差结束后 15 个工作日内提交报销单。
""",
        encoding="utf-8",
    )

    chunks, document_count = build_policy_chunks(policy_dir)

    assert document_count == 1
    assert len(chunks) == 3
    assert all(isinstance(chunk, PolicyChunk) for chunk in chunks)
    assert [chunk.section for chunk in chunks] == ["住宿费标准", "住宿费标准 > 一线城市", "报销时限"]
    assert [chunk.chunk_index for chunk in chunks] == [0, 1, 2]
    assert len({chunk.chunk_id for chunk in chunks}) == 3

    lodging = chunks[0]
    assert lodging.policy_title == "差旅费管理办法"
    assert lodging.policy_id == "差旅费管理办法"
    assert lodging.source_file == "差旅费管理办法.md"
    assert lodging.text.startswith("《差旅费管理办法》 住宿费标准")
    assert "500 元" in lodging.text
    assert "合成样例声明" not in "".join(chunk.text for chunk in chunks)


def test_build_policy_chunks_multiple_documents_and_unique_ids(tmp_path) -> None:
    policy_dir = tmp_path / "policies"
    policy_dir.mkdir()
    (policy_dir / "a.md").write_text("# 制度A\n\n## 条款\n\n内容甲。\n", encoding="utf-8")
    (policy_dir / "b.md").write_text("# 制度B\n\n## 条款\n\n内容乙。\n", encoding="utf-8")

    chunks, document_count = build_policy_chunks(policy_dir)

    assert document_count == 2
    assert len({chunk.chunk_id for chunk in chunks}) == len(chunks)
    assert {chunk.policy_title for chunk in chunks} == {"制度A", "制度B"}
    assert any("内容甲" in chunk.text for chunk in chunks)
    assert any("内容乙" in chunk.text for chunk in chunks)


def test_split_text_splits_long_sections_within_limit() -> None:
    text = "第一句话说明规则。" * 10

    chunks = split_text(text, max_chars=60)

    assert len(chunks) >= 2
    assert all(0 < len(chunk) <= 60 for chunk in chunks)
    assert "".join("".join(chunks).split()) == "".join(text.split())


def test_build_policy_chunks_splits_long_section_into_multiple_chunks(tmp_path) -> None:
    policy_dir = tmp_path / "policies"
    policy_dir.mkdir()
    long_body = "这是一条很长的制度条款用于验证切分是否生效。" * 8
    (policy_dir / "long.md").write_text(f"# 长制度\n\n## 长章节\n\n{long_body}\n", encoding="utf-8")

    chunks, document_count = build_policy_chunks(policy_dir, max_chars=80)

    assert document_count == 1
    assert len(chunks) > 1
    assert all(chunk.policy_title == "长制度" for chunk in chunks)
    assert all(chunk.section == "长章节" for chunk in chunks)
    assert [chunk.chunk_index for chunk in chunks] == list(range(len(chunks)))
    assert all(chunk.text.startswith("《长制度》 长章节\n") for chunk in chunks)


def test_build_policy_chunks_missing_or_empty_directory(tmp_path) -> None:
    missing_chunks, missing_count = build_policy_chunks(tmp_path / "not-exists")
    assert missing_chunks == []
    assert missing_count == 0

    empty_dir = tmp_path / "empty"
    empty_dir.mkdir()
    (empty_dir / "readme.txt").write_text("not markdown", encoding="utf-8")
    empty_chunks, empty_count = build_policy_chunks(empty_dir)
    assert empty_chunks == []
    assert empty_count == 0
