"""抽取字段对比与 RAG 问答评测指标计算。"""

from __future__ import annotations

import re
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from typing import Any

_MISSING = object()


def _json_value(value: Any) -> Any:
    if value is _MISSING:
        return "<missing>"
    if isinstance(value, Decimal):
        return str(value)
    if isinstance(value, dict):
        return {key: _json_value(item) for key, item in value.items()}
    if isinstance(value, list):
        return [_json_value(item) for item in value]
    return value


@dataclass
class FieldComparison:
    """一个字段的对比结果。"""

    path: str
    expected: Any
    actual: Any
    passed: bool

    def to_dict(self) -> dict[str, Any]:
        return {
            "path": self.path,
            "expected": _json_value(self.expected),
            "actual": _json_value(self.actual),
            "passed": self.passed,
        }


def _to_decimal(value: Any) -> Decimal | None:
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, (int, float, Decimal)):
        return Decimal(str(value))
    text = str(value).strip()
    text = re.sub(r"[¥￥$,，\s元]", "", text)
    if not text:
        return None
    try:
        return Decimal(text)
    except InvalidOperation:
        return None


def _to_rate(value: Any) -> Decimal | None:
    text = str(value).strip()
    if text.endswith("%"):
        number = _to_decimal(text[:-1])
        return number if number is not None else None
    number = _to_decimal(text)
    if number is None:
        return None
    if Decimal("0") < number <= Decimal("1"):
        return number * Decimal("100")
    return number


def scalar_equal(expected: Any, actual: Any) -> bool:
    """比较标量字段：兼容金额、税率、日期和空白差异。"""
    if expected is None:
        return actual is None
    if actual is None or actual is _MISSING:
        return False
    if isinstance(expected, bool) or isinstance(actual, bool):
        return expected == actual

    expected_str = str(expected).strip()
    actual_str = str(actual).strip()
    if expected_str == actual_str:
        return True

    expected_number = _to_decimal(expected_str)
    actual_number = _to_decimal(actual_str)
    if expected_number is not None and actual_number is not None:
        return expected_number == actual_number

    if expected_str.endswith("%") or actual_str.endswith("%"):
        expected_rate = _to_rate(expected_str)
        actual_rate = _to_rate(actual_str)
        if expected_rate is not None and actual_rate is not None:
            return expected_rate == actual_rate

    return re.sub(r"\s+", "", expected_str) == re.sub(r"\s+", "", actual_str)


def compare_fields(expected: Any, actual: Any, prefix: str = "") -> list[FieldComparison]:
    """按标注字段递归对比抽取结果，只比较标注中出现的字段。"""
    comparisons: list[FieldComparison] = []

    def walk(exp: Any, act: Any, path: str) -> None:
        if isinstance(exp, dict):
            if not isinstance(act, dict):
                comparisons.append(FieldComparison(path or "<root>", exp, act, False))
                return
            for key, value in exp.items():
                child_path = f"{path}.{key}" if path else key
                walk(value, act.get(key, _MISSING), child_path)
            return
        if isinstance(exp, list):
            if not isinstance(act, list):
                comparisons.append(FieldComparison(path or "<root>", exp, act, False))
                return
            if len(exp) != len(act):
                comparisons.append(FieldComparison(f"{path}[length]", len(exp), len(act), False))
            for index, item in enumerate(exp):
                child_path = f"{path}[{index}]" if path else f"[{index}]"
                if index < len(act):
                    walk(item, act[index], child_path)
                else:
                    comparisons.append(FieldComparison(child_path, item, _MISSING, False))
            return
        comparisons.append(FieldComparison(path or "<value>", exp, act, scalar_equal(exp, act)))

    walk(expected, actual, prefix)
    return comparisons


def summarize_field_comparisons(comparisons: list[FieldComparison]) -> dict[str, Any]:
    """汇总字段级准确率。"""
    total = len(comparisons)
    passed = sum(1 for item in comparisons if item.passed)
    return {
        "total_fields": total,
        "passed_fields": passed,
        "field_accuracy": round(passed / total, 4) if total else 0.0,
    }


def _normalize_text(value: Any) -> str:
    return re.sub(r"\s+", "", str(value or ""))


def _citation_matches(citation: dict[str, Any], source: dict[str, Any]) -> bool:
    if citation.get("policy_title") != source.get("policy_title"):
        return False
    expected_section = source.get("section")
    if expected_section and citation.get("section") != expected_section:
        return False
    return True


def evaluate_rag_case(case: dict[str, Any], result: dict[str, Any]) -> dict[str, Any]:
    """评估单条 RAG 问答：拒答判断、引用来源与关键事实。"""
    expected_refused = bool(case.get("expected_refused", False))
    actual_refused = bool(result.get("refused", False))
    refused_correct = expected_refused == actual_refused

    citations = result.get("citations") or []
    expected_sources = case.get("expected_sources") or []
    citation_hit: bool | None
    if expected_refused:
        citation_hit = None
        answer_fact_hit = None
        matched_facts: list[str] = []
        missing_facts: list[str] = []
        fully_correct = refused_correct and not citations
    else:
        citation_hit = any(
            _citation_matches(citation, source)
            for source in expected_sources
            for citation in citations
        )
        expected_facts = case.get("expected_facts") or []
        answer_text = _normalize_text(result.get("answer"))
        matched_facts = [fact for fact in expected_facts if _normalize_text(fact) in answer_text]
        missing_facts = [fact for fact in expected_facts if _normalize_text(fact) not in answer_text]
        answer_fact_hit = (not actual_refused) and not missing_facts
        fully_correct = refused_correct and bool(citation_hit) and bool(answer_fact_hit)

    return {
        "expected_refused": expected_refused,
        "actual_refused": actual_refused,
        "refused_correct": refused_correct,
        "citation_hit": citation_hit,
        "matched_facts": matched_facts,
        "missing_facts": missing_facts,
        "answer_fact_hit": answer_fact_hit,
        "fully_correct": fully_correct,
    }


def summarize_rag_cases(records: list[dict[str, Any]]) -> dict[str, Any]:
    """汇总 RAG 用例评测记录；每条记录包含 evaluate_rag_case 的结果字段。"""
    total = len(records)
    answerable = [item for item in records if not item.get("expected_refused")]
    unanswerable = [item for item in records if item.get("expected_refused")]

    refusal_correct = sum(1 for item in records if item.get("refused_correct"))
    answerable_answered = sum(1 for item in answerable if not item.get("actual_refused"))
    answerable_citation_hits = sum(1 for item in answerable if item.get("citation_hit"))
    answerable_fact_hits = sum(1 for item in answerable if item.get("answer_fact_hit"))
    unanswerable_refusals = sum(1 for item in unanswerable if item.get("actual_refused"))
    fully_correct = sum(1 for item in records if item.get("fully_correct"))

    def ratio(numerator: int, denominator: int) -> float:
        return round(numerator / denominator, 4) if denominator else 0.0

    return {
        "total_cases": total,
        "answerable_cases": len(answerable),
        "unanswerable_cases": len(unanswerable),
        "refusal_accuracy": ratio(refusal_correct, total),
        "false_refusal_rate": ratio(len(answerable) - answerable_answered, len(answerable)),
        "answerable_completion_rate": ratio(answerable_answered, len(answerable)),
        "citation_hit_rate": ratio(answerable_citation_hits, len(answerable)),
        "answer_fact_hit_rate": ratio(answerable_fact_hits, len(answerable)),
        "unanswerable_refusal_rate": ratio(unanswerable_refusals, len(unanswerable)),
        "fully_correct_count": fully_correct,
        "case_accuracy": ratio(fully_correct, total),
    }
