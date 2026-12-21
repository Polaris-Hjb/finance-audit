"""阶段 8 评测指标与评测数据集测试。"""

from __future__ import annotations

import json
from pathlib import Path

from app.evaluation.metrics import (
    compare_fields,
    evaluate_rag_case,
    scalar_equal,
    summarize_field_comparisons,
    summarize_rag_cases,
)

BASE_DIR = Path(__file__).resolve().parents[1]


def test_scalar_equal_normalizes_amount_rate_and_whitespace() -> None:
    assert scalar_equal("1000.0", "1000.00")
    assert scalar_equal("13%", "13.0%")
    assert scalar_equal("2026-11-18", "2026-11-18")
    assert scalar_equal("上海出差 1 晚", "上海出差1晚")
    assert not scalar_equal("1130.0", "1350.0")
    assert scalar_equal(None, None)
    assert not scalar_equal(None, "0")
    assert not scalar_equal("华为", "华伟")


def test_compare_fields_nested_and_missing() -> None:
    expected = {
        "invoice_number": "25880001",
        "total_amount": "1130.0",
        "items": [
            {"name": "办公耗材", "amount": "1000.0", "tax_rate": "13%"},
        ],
        "paid_amount": None,
    }
    actual = {
        "invoice_number": "25880001",
        "total_amount": "1130.00",
        "items": [
            {"name": "办公耗材", "amount": "1000.00", "tax_rate": "13.0%"},
        ],
        "paid_amount": None,
    }
    comparisons = compare_fields(expected, actual)
    assert len(comparisons) == 6
    assert all(item.passed for item in comparisons)
    summary = summarize_field_comparisons(comparisons)
    assert summary == {"total_fields": 6, "passed_fields": 6, "field_accuracy": 1.0}

    mismatched = compare_fields(
        {"invoice_number": "25880001", "total_amount": "1130.0", "items": [{"name": "办公耗材"}]},
        {"invoice_number": "25880002", "items": [{"name": "办公用品"}, {"name": "额外项"}]},
    )
    failed = {item.path for item in mismatched if not item.passed}
    assert "invoice_number" in failed
    assert "total_amount" in failed
    assert "items[length]" in failed
    assert "items[0].name" in failed


def test_rag_case_evaluation_for_answerable_and_unanswerable() -> None:
    case = {
        "question": "上海出差住宿费标准？",
        "expected_refused": False,
        "expected_sources": [{"policy_title": "差旅费管理办法", "section": "住宿费标准"}],
        "expected_facts": ["500"],
    }
    result = {
        "answer": "上海等一线城市每人每晚不超过 500 元。",
        "refused": False,
        "citations": [{"policy_title": "差旅费管理办法", "section": "住宿费标准"}],
    }
    evaluation = evaluate_rag_case(case, result)
    assert evaluation["refused_correct"] is True
    assert evaluation["citation_hit"] is True
    assert evaluation["answer_fact_hit"] is True
    assert evaluation["fully_correct"] is True

    missing_citation = evaluate_rag_case(
        case,
        {
            "answer": "500 元",
            "refused": False,
            "citations": [{"policy_title": "业务招待费管理办法", "section": "开支标准"}],
        },
    )
    assert missing_citation["citation_hit"] is False
    assert missing_citation["fully_correct"] is False

    refused_case = {
        "question": "员工年假几天？",
        "expected_refused": True,
        "expected_sources": [],
        "expected_facts": [],
    }
    refused_result = {
        "answer": "根据现有财务制度无法回答该问题。",
        "refused": True,
        "citations": [],
    }
    refused_eval = evaluate_rag_case(refused_case, refused_result)
    assert refused_eval["refused_correct"] is True
    assert refused_eval["citation_hit"] is None
    assert refused_eval["fully_correct"] is True

    wrongly_answered = evaluate_rag_case(
        refused_case,
        {"answer": "年假 10 天", "refused": False, "citations": [{"policy_title": "差旅费管理办法"}]},
    )
    assert wrongly_answered["refused_correct"] is False
    assert wrongly_answered["fully_correct"] is False


def test_summarize_rag_cases() -> None:
    answerable_ok = {
        "expected_refused": False,
        "actual_refused": False,
        "refused_correct": True,
        "citation_hit": True,
        "answer_fact_hit": True,
        "fully_correct": True,
    }
    answerable_bad = {
        "expected_refused": False,
        "actual_refused": True,
        "refused_correct": False,
        "citation_hit": False,
        "answer_fact_hit": False,
        "fully_correct": False,
    }
    unanswerable_ok = {
        "expected_refused": True,
        "actual_refused": True,
        "refused_correct": True,
        "citation_hit": None,
        "answer_fact_hit": None,
        "fully_correct": True,
    }
    summary = summarize_rag_cases([answerable_ok, answerable_bad, unanswerable_ok])
    assert summary["total_cases"] == 3
    assert summary["answerable_cases"] == 2
    assert summary["unanswerable_cases"] == 1
    assert summary["refusal_accuracy"] == round(2 / 3, 4)
    assert summary["false_refusal_rate"] == 0.5
    assert summary["citation_hit_rate"] == 0.5
    assert summary["answer_fact_hit_rate"] == 0.5
    assert summary["unanswerable_refusal_rate"] == 1.0
    assert summary["fully_correct_count"] == 2
    assert summary["case_accuracy"] == round(2 / 3, 4)


def test_eval_datasets_are_consistent() -> None:
    extraction_cases = json.loads(
        (BASE_DIR / "data" / "eval" / "extraction_cases.json").read_text(encoding="utf-8")
    )
    assert len(extraction_cases) >= 6
    sample_names = {item["filename"] for item in extraction_cases}
    for name in sample_names:
        assert (BASE_DIR / "data" / "samples" / name).is_file(), f"缺少样例文件：{name}"
    for case in extraction_cases:
        assert case["expected_parse_status"] in {"parsed", "parse_failed"}
        if case["expected_parse_status"] == "parsed":
            assert case["expected_fields"], f"{case['filename']} 缺少标注字段"
            assert case["expected_decision"] in {
                "auto_approved",
                "needs_manual_review",
                "rejected",
            }

    rag_cases = json.loads((BASE_DIR / "data" / "eval" / "rag_cases.json").read_text(encoding="utf-8"))
    assert len(rag_cases) >= 12
    assert len({case["question"] for case in rag_cases}) == len(rag_cases)
    for case in rag_cases:
        if case["expected_refused"]:
            assert case["expected_sources"] == []
            assert case["expected_facts"] == []
        else:
            assert case["expected_sources"]
            assert case["expected_facts"]
