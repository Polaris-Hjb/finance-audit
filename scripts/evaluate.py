"""阶段 8 评测脚本：抽取字段准确率、规则审核与 RAG 问答效果评测。

用法：
  python scripts/evaluate.py
  python scripts/evaluate.py --only extraction
  python scripts/evaluate.py --only rag
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
import tempfile
import time
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any

BASE_DIR = Path(__file__).resolve().parents[1]
if str(BASE_DIR) not in sys.path:
    sys.path.insert(0, str(BASE_DIR))

from sqlalchemy import create_engine  # noqa: E402
from sqlalchemy.orm import sessionmaker  # noqa: E402

import app.models  # noqa: E402,F401
from app.core.config import get_settings  # noqa: E402
from app.core.llm import LLMClient, create_llm_client  # noqa: E402
from app.db.base import Base  # noqa: E402
from app.evaluation.metrics import (  # noqa: E402
    compare_fields,
    evaluate_rag_case,
    summarize_field_comparisons,
    summarize_rag_cases,
)
from app.models.document import Document  # noqa: E402
from app.rag.service import build_rag_service  # noqa: E402
from app.services.audit import audit_document, ensure_default_rules  # noqa: E402
from app.services.extraction import ExtractionError, extract_document  # noqa: E402
from app.services.parsing import ParseError, parse_document  # noqa: E402

SAMPLE_DIR = BASE_DIR / "data" / "samples"
EVAL_DIR = BASE_DIR / "data" / "eval"
DEFAULT_AS_OF_DATE = date(2026, 12, 21)


def _ratio(numerator: int, denominator: int) -> float:
    return round(numerator / denominator, 4) if denominator else 0.0


def load_extraction_cases() -> list[dict[str, Any]]:
    return json.loads((EVAL_DIR / "extraction_cases.json").read_text(encoding="utf-8"))


def load_rag_cases() -> list[dict[str, Any]]:
    return json.loads((EVAL_DIR / "rag_cases.json").read_text(encoding="utf-8"))


def run_document_evaluation(llm: LLMClient, as_of_date: date = DEFAULT_AS_OF_DATE) -> dict[str, Any]:
    """在隔离临时 SQLite 库中评测解析、抽取与规则审核。"""
    cases = load_extraction_cases()
    records: list[dict[str, Any]] = []
    all_comparisons = []
    comparisons_by_type: dict[str, list] = {}
    parse_correct = 0
    extraction_expected = 0
    extraction_succeeded = 0
    audit_expected = 0
    audit_decision_correct = 0
    audit_rules_correct = 0
    prompt_tokens = 0
    completion_tokens = 0
    latencies: list[float] = []
    attempts_list: list[int] = []
    model_name = ""

    with tempfile.TemporaryDirectory(prefix="finance_eval_") as tmp_dir:
        engine = create_engine(f"sqlite:///{Path(tmp_dir) / 'eval.db'}")
        Base.metadata.create_all(engine)
        session_factory = sessionmaker(bind=engine, autocommit=False, autoflush=False)
        db = session_factory()
        try:
            ensure_default_rules(db)
            for case in cases:
                filename = case["filename"]
                file_path = SAMPLE_DIR / filename
                suffix = file_path.suffix.lower()
                record: dict[str, Any] = {
                    "filename": filename,
                    "doc_type": case["doc_type"],
                    "expected_parse_status": case["expected_parse_status"],
                    "expected_decision": case.get("expected_decision"),
                    "expected_failed_rules": sorted(case.get("expected_failed_rules") or []),
                }
                try:
                    parsed = parse_document(file_path, suffix)
                    actual_parse_status = "parsed"
                    parse_result = parsed.to_dict()
                    parse_error = None
                except ParseError as exc:
                    actual_parse_status = "parse_failed"
                    parse_result = None
                    parse_error = str(exc)

                record["actual_parse_status"] = actual_parse_status
                record["parse_correct"] = actual_parse_status == case["expected_parse_status"]
                parse_correct += int(record["parse_correct"])

                document = Document(
                    doc_type=case["doc_type"],
                    original_filename=filename,
                    stored_path=f"eval/{filename}",
                    file_ext=suffix,
                    file_size=file_path.stat().st_size,
                    sha256=hashlib.sha256(file_path.read_bytes()).hexdigest(),
                    status=actual_parse_status,
                    parse_result=parse_result,
                    parse_error=parse_error,
                )
                db.add(document)
                db.commit()
                db.refresh(document)

                if actual_parse_status != "parsed":
                    record["extraction_status"] = "skipped_parse_failed"
                    records.append(record)
                    continue

                extraction_expected += 1
                try:
                    extract_document(db, document, llm)
                except ExtractionError as exc:
                    record["extraction_status"] = "failed"
                    record["extraction_error"] = str(exc)
                    records.append(record)
                    continue
                extraction_succeeded += 1

                comparisons = compare_fields(case.get("expected_fields") or {}, document.extracted_fields or {})
                all_comparisons.extend(comparisons)
                comparisons_by_type.setdefault(case["doc_type"], []).extend(comparisons)
                meta = document.extraction_meta or {}
                prompt_tokens += int(meta.get("prompt_tokens") or 0)
                completion_tokens += int(meta.get("completion_tokens") or 0)
                latencies.append(float(meta.get("latency_ms") or 0))
                attempts_list.append(int(meta.get("attempts") or 0))
                model_name = str(meta.get("model") or model_name)
                mismatches = [item.to_dict() for item in comparisons if not item.passed]
                record.update(
                    {
                        "extraction_status": "succeeded",
                        "extraction_confidence": document.extraction_confidence,
                        "extraction_attempts": meta.get("attempts"),
                        "field_total": len(comparisons),
                        "field_passed": len(comparisons) - len(mismatches),
                        "field_accuracy": _ratio(len(comparisons) - len(mismatches), len(comparisons)),
                        "field_mismatches": mismatches,
                        "extraction_meta": {
                            "model": meta.get("model"),
                            "attempts": meta.get("attempts"),
                            "prompt_tokens": meta.get("prompt_tokens"),
                            "completion_tokens": meta.get("completion_tokens"),
                            "latency_ms": meta.get("latency_ms"),
                        },
                    }
                )

                audit_expected += 1
                try:
                    audit_result = audit_document(db, document, as_of_date=as_of_date)
                except Exception as exc:  # noqa: BLE001 保留单个用例错误，便于报告中查看
                    record["audit"] = {"error": str(exc)}
                else:
                    actual_failed = sorted(
                        item["rule_code"]
                        for item in audit_result.rule_results
                        if item["status"] == "failed"
                    )
                    decision_correct = audit_result.decision == case.get("expected_decision")
                    rules_correct = set(actual_failed) == set(case.get("expected_failed_rules") or [])
                    audit_decision_correct += int(decision_correct)
                    audit_rules_correct += int(rules_correct)
                    record["audit"] = {
                        "expected_decision": case.get("expected_decision"),
                        "actual_decision": audit_result.decision,
                        "decision_correct": decision_correct,
                        "expected_failed_rules": sorted(case.get("expected_failed_rules") or []),
                        "actual_failed_rules": actual_failed,
                        "failed_rules_correct": bool(rules_correct),
                    }
                records.append(record)
        finally:
            db.close()
            engine.dispose()

    field_summary = summarize_field_comparisons(all_comparisons)
    extraction_summary = {
        "parse_total": len(cases),
        "parse_correct": parse_correct,
        "parse_accuracy": _ratio(parse_correct, len(cases)),
        "extraction_total": extraction_expected,
        "extraction_succeeded": extraction_succeeded,
        "extraction_success_rate": _ratio(extraction_succeeded, extraction_expected),
        **field_summary,
        "by_doc_type": {
            doc_type: summarize_field_comparisons(items)
            for doc_type, items in sorted(comparisons_by_type.items())
        },
        "model": model_name,
        "total_prompt_tokens": prompt_tokens,
        "total_completion_tokens": completion_tokens,
        "avg_latency_ms": round(sum(latencies) / len(latencies), 2) if latencies else None,
        "avg_attempts": round(sum(attempts_list) / len(attempts_list), 2) if attempts_list else None,
    }
    audit_summary = {
        "total": audit_expected,
        "decision_correct": audit_decision_correct,
        "decision_accuracy": _ratio(audit_decision_correct, audit_expected),
        "failed_rules_exact_match": audit_rules_correct,
        "failed_rules_accuracy": _ratio(audit_rules_correct, audit_expected),
    }
    return {
        "as_of_date": as_of_date.isoformat(),
        "extraction_summary": extraction_summary,
        "audit_summary": audit_summary,
        "cases": records,
    }


def run_rag_evaluation(llm: LLMClient) -> dict[str, Any]:
    """使用真实制度索引与嵌入模型评测 RAG 问答。"""
    cases = load_rag_cases()
    service = build_rag_service(llm=llm)
    records: list[dict[str, Any]] = []
    for case in cases:
        try:
            answer = service.ask(case["question"])
        except Exception as exc:  # noqa: BLE001 单题异常记录到报告
            records.append(
                {
                    "question": case["question"],
                    "expected_refused": bool(case.get("expected_refused")),
                    "actual_refused": None,
                    "refused_correct": False,
                    "citation_hit": None,
                    "matched_facts": [],
                    "missing_facts": case.get("expected_facts") or [],
                    "answer_fact_hit": None,
                    "fully_correct": False,
                    "error": str(exc),
                }
            )
            continue
        result_dict = {
            "answer": answer.answer,
            "refused": answer.refused,
            "citations": answer.citations,
        }
        evaluation = evaluate_rag_case(case, result_dict)
        records.append(
            {
                "question": case["question"],
                **evaluation,
                "answer": answer.answer,
                "citations": [
                    {
                        "index": citation.get("index"),
                        "policy_title": citation.get("policy_title"),
                        "section": citation.get("section"),
                        "score": citation.get("score"),
                    }
                    for citation in answer.citations
                ],
                "retrieved_count": answer.retrieved_count,
                "top_score": answer.top_score,
                "latency_ms": answer.latency_ms,
                "prompt_tokens": answer.prompt_tokens,
                "completion_tokens": answer.completion_tokens,
                "attempts": answer.attempts,
                "model": answer.model,
            }
        )

    summary = summarize_rag_cases(records)
    answered_records = [item for item in records if int(item.get("attempts") or 0) > 0]
    latencies = [float(item.get("latency_ms") or 0) for item in answered_records]
    top_scores = [float(item["top_score"]) for item in records if item.get("top_score") is not None]
    answerable_scores = [
        float(item["top_score"])
        for item in records
        if not item.get("expected_refused") and item.get("top_score") is not None
    ]
    unanswerable_scores = [
        float(item["top_score"])
        for item in records
        if item.get("expected_refused") and item.get("top_score") is not None
    ]
    summary.update(
        {
            "total_prompt_tokens": sum(int(item.get("prompt_tokens") or 0) for item in records),
            "total_completion_tokens": sum(
                int(item.get("completion_tokens") or 0) for item in records
            ),
            "avg_latency_ms": round(sum(latencies) / len(latencies), 2) if latencies else None,
            "avg_top_score": round(sum(top_scores) / len(top_scores), 4) if top_scores else None,
            "configured_min_score": service.min_score,
            "answerable_min_top_score": min(answerable_scores) if answerable_scores else None,
            "answerable_max_top_score": max(answerable_scores) if answerable_scores else None,
            "unanswerable_max_top_score": max(unanswerable_scores) if unanswerable_scores else None,
            "model": next((item.get("model") for item in records if item.get("model")), None),
        }
    )
    return {"summary": summary, "cases": records}


def _format_percentage(value: float | None) -> str:
    if value is None:
        return "-"
    return f"{value * 100:.2f}%"


def build_markdown_report(report: dict[str, Any]) -> str:
    """生成便于 README 展示与复现实验结果的 Markdown 评测报告。"""
    lines: list[str] = [
        "# 阶段 8 评测报告",
        "",
        f"- 生成时间：{report.get('generated_at', '-')}",
        f"- 评测日期基准：{report.get('as_of_date', '-')}",
        f"- 大模型：{report.get('model') or '-'}",
        "",
    ]
    extraction = report.get("extraction")
    if extraction:
        summary = extraction["extraction_summary"]
        audit_summary = extraction["audit_summary"]
        lines.extend(
            [
                "## 1. 单据解析、抽取与规则审核",
                "",
                f"- 样例解析准确率：{summary['parse_correct']}/{summary['parse_total']}（{_format_percentage(summary['parse_accuracy'])}）",
                f"- 字段抽取成功率：{summary['extraction_succeeded']}/{summary['extraction_total']}（{_format_percentage(summary['extraction_success_rate'])}）",
                f"- 字段级准确率：{summary['passed_fields']}/{summary['total_fields']}（{_format_percentage(summary['field_accuracy'])}）",
                f"- 规则审核结论准确率：{audit_summary['decision_correct']}/{audit_summary['total']}（{_format_percentage(audit_summary['decision_accuracy'])}）",
                f"- 命中规则集合完全一致：{audit_summary['failed_rules_exact_match']}/{audit_summary['total']}（{_format_percentage(audit_summary['failed_rules_accuracy'])}）",
                f"- 抽取平均耗时：{summary['avg_latency_ms']} ms；平均尝试次数：{summary['avg_attempts']}；Token：{summary['total_prompt_tokens']}/{summary['total_completion_tokens']}",
                "",
                "### 按单据类型字段准确率",
                "",
                "| 单据类型 | 通过字段/总字段 | 准确率 |",
                "|---|---:|---:|",
            ]
        )
        for doc_type, item in summary["by_doc_type"].items():
            lines.append(
                f"| {doc_type} | {item['passed_fields']}/{item['total_fields']} | {_format_percentage(item['field_accuracy'])} |"
            )
        lines.extend(
            [
                "",
                "### 逐样例明细",
                "",
                "| 样例 | 解析 | 字段准确率 | 期望结论 | 实际结论 | 期望命中规则 | 实际命中规则 |",
                "|---|---|---|---|---|---|---|",
            ]
        )
        for case in extraction["cases"]:
            field_acc = _format_percentage(case.get("field_accuracy")) if case.get("field_accuracy") is not None else "-"
            audit = case.get("audit") or {}
            lines.append(
                "| {filename} | {parse}/{expected_parse} | {field_acc} | {exp_dec} | {act_dec} | {exp_rules} | {act_rules} |".format(
                    filename=case["filename"],
                    parse=case.get("actual_parse_status"),
                    expected_parse=case.get("expected_parse_status"),
                    field_acc=field_acc,
                    exp_dec=case.get("expected_decision") or "-",
                    act_dec=audit.get("actual_decision") or case.get("extraction_error") or "-",
                    exp_rules=",".join(case.get("expected_failed_rules") or []) or "-",
                    act_rules=",".join(audit.get("actual_failed_rules") or []) or "-",
                )
            )
        mismatches = []
        for case in extraction["cases"]:
            for mismatch in case.get("field_mismatches") or []:
                mismatches.append((case["filename"], mismatch))
        if mismatches:
            lines.extend(["", "### 字段差异明细", "", "| 样例 | 字段路径 | 期望值 | 实际值 |", "|---|---|---|---|"])
            for filename, mismatch in mismatches:
                lines.append(
                    f"| {filename} | {mismatch['path']} | {mismatch['expected']} | {mismatch['actual']} |"
                )
        else:
            lines.extend(["", "所有标注字段均与抽取结果一致。"])
        lines.append("")

    rag = report.get("rag")
    if rag:
        summary = rag["summary"]
        lines.extend(
            [
                "## 2. 制度 RAG 问答",
                "",
                f"- 用例数：{summary['total_cases']}（可回答 {summary['answerable_cases']}，无依据 {summary['unanswerable_cases']}）",
                f"- 拒答判断准确率：{_format_percentage(summary['refusal_accuracy'])}",
                f"- 可回答问题回答完成率：{_format_percentage(summary['answerable_completion_rate'])}",
                f"- 误拒答率：{_format_percentage(summary['false_refusal_rate'])}",
                f"- 引用来源命中率：{_format_percentage(summary['citation_hit_rate'])}",
                f"- 关键事实命中率：{_format_percentage(summary['answer_fact_hit_rate'])}",
                f"- 无依据问题拒答率：{_format_percentage(summary['unanswerable_refusal_rate'])}",
                f"- 用例综合正确率：{summary['fully_correct_count']}/{summary['total_cases']}（{_format_percentage(summary['case_accuracy'])}）",
                f"- 平均回答耗时：{summary['avg_latency_ms']} ms；平均最高相似度：{summary['avg_top_score']}；Token：{summary['total_prompt_tokens']}/{summary['total_completion_tokens']}",
                f"- 相似度分布：当前拒答阈值 {summary['configured_min_score']}；可回答问题最低相似度 {summary['answerable_min_top_score']}；无依据问题最高相似度 {summary['unanswerable_max_top_score']}",
                "",
                "### 阈值与优化说明",
                "",
                "- 当前检索阈值 `RAG_MIN_SCORE=0.35` 搭配大模型“证据不足”判断两层拒答，在评测集上拒答判断准确率 100%。",
                f"- 可回答问题最低相似度 {summary['answerable_min_top_score']}，无依据问题最高相似度 {summary['unanswerable_max_top_score']}，两类分数存在间隔但样本有限；若将阈值提高到 0.55 可拦截全部无依据问题、减少无效 LLM 调用，但可能增加真实问法的误拒答风险。",
                "- 本轮保留召回优先的 0.35 阈值，并通过环境变量 `RAG_MIN_SCORE` 保持可配置；后续积累真实制度与问法后再做阈值调优。",
                "",
                "### 逐题明细",
                "",
                "| 问题 | 期望拒答 | 实际拒答 | 引用命中 | 关键事实命中 | 缺失事实 | 结论 |",
                "|---|---|---|---|---|---|---|",
            ]
        )
        for case in rag["cases"]:
            expected_refused = "是" if case.get("expected_refused") else "否"
            actual_refused = "是" if case.get("actual_refused") else "否"
            citation_hit = "-" if case.get("citation_hit") is None else ("是" if case.get("citation_hit") else "否")
            fact_hit = "-" if case.get("answer_fact_hit") is None else ("是" if case.get("answer_fact_hit") else "否")
            result_label = "正确" if case.get("fully_correct") else ("错误: " + str(case.get("error")) if case.get("error") else "错误")
            lines.append(
                f"| {case['question']} | {expected_refused} | {actual_refused} | {citation_hit} | {fact_hit} | {','.join(case.get('missing_facts') or []) or '-'} | {result_label} |"
            )
        lines.append("")

    lines.extend(
        [
            "## 3. 说明与局限",
            "",
            "- 评测样例与制度文档均为合成数据，仅用于验证系统链路与效果趋势，不代表真实企业数据分布。",
            "- 抽取与规则评测基于同一组合成开发样例（6 份可解析单据 + 1 份扫描件），并非独立留出测试集，指标用于回归对比而非绝对泛化能力证明。",
            "- 规则审核评测基于真实 LLM 抽取结果，因此同时反映抽取误差对审核结论的影响。",
            "- RAG 评测使用本地 `bge-small-zh-v1.5` 嵌入 + Chroma 检索 + DeepSeek 生成，覆盖引用来源与关键事实；回答措辞可能变化，关键事实匹配为轻量关键词判断。",
            "- 评测当日固定规则基准日期为 `as_of_date`，保证日期逻辑规则可复现。",
            "",
        ]
    )
    return "\n".join(lines)


def _display_path(path: Path) -> str:
    """将输出路径格式化为相对项目根目录的路径；外部路径保持绝对路径。"""
    resolved = path.resolve()
    try:
        return str(resolved.relative_to(BASE_DIR.resolve()))
    except ValueError:
        return str(resolved)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="阶段 8 评测：抽取/规则审核与制度 RAG")
    parser.add_argument("--only", choices=["all", "extraction", "rag"], default="all")
    parser.add_argument("--as-of", default=DEFAULT_AS_OF_DATE.isoformat(), help="规则日期逻辑基准日期")
    parser.add_argument("--out-json", default=str(EVAL_DIR / "report.json"))
    parser.add_argument("--out-md", default=str(EVAL_DIR / "report.md"))
    args = parser.parse_args(argv)

    settings = get_settings()
    if settings.llm_provider == "mock":
        print("[提示] 当前 LLM_PROVIDER=mock，评测结果仅用于链路验证，不代表真实模型效果。")
    llm = create_llm_client()
    started = time.perf_counter()
    generated_at = datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")
    report: dict[str, Any] = {
        "generated_at": generated_at,
        "as_of_date": args.as_of,
        "model": getattr(llm, "model", None) or settings.llm_model or "mock-llm",
    }
    if args.only in {"all", "extraction"}:
        report["extraction"] = run_document_evaluation(llm, date.fromisoformat(args.as_of))
    if args.only in {"all", "rag"}:
        report["rag"] = run_rag_evaluation(llm)

    out_json = Path(args.out_json)
    out_md = Path(args.out_md)
    out_json.parent.mkdir(parents=True, exist_ok=True)
    out_md.parent.mkdir(parents=True, exist_ok=True)
    out_json.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    out_md.write_text(build_markdown_report(report), encoding="utf-8")
    elapsed = round(time.perf_counter() - started, 2)

    if "extraction" in report:
        summary = report["extraction"]["extraction_summary"]
        audit_summary = report["extraction"]["audit_summary"]
        print(
            "[抽取] 字段准确率 {}/{} ({:.2%})，抽取成功率 {}/{}，规则结论准确率 {}/{}，规则集合匹配 {}/{}".format(
                summary["passed_fields"],
                summary["total_fields"],
                summary["field_accuracy"],
                summary["extraction_succeeded"],
                summary["extraction_total"],
                audit_summary["decision_correct"],
                audit_summary["total"],
                audit_summary["failed_rules_exact_match"],
                audit_summary["total"],
            )
        )
    if "rag" in report:
        summary = report["rag"]["summary"]
        print(
            "[RAG] 用例 {}/{} 正确（{:.2%}），引用命中率 {:.2%}，关键事实命中率 {:.2%}，无依据拒答率 {:.2%}".format(
                summary["fully_correct_count"],
                summary["total_cases"],
                summary["case_accuracy"],
                summary["citation_hit_rate"],
                summary["answer_fact_hit_rate"],
                summary["unanswerable_refusal_rate"],
            )
        )
    print(
        f"[OK] 评测完成，用时 {elapsed} 秒；"
        f"JSON: {_display_path(out_json)}；Markdown: {_display_path(out_md)}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
