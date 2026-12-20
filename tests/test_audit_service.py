"""审核服务层测试：规则初始化、规则更新与审核结果持久化。"""

from datetime import date

import pytest
from sqlalchemy.orm import sessionmaker

from app.models.document import Document
from app.services.audit import (
    AuditNotReadyError,
    RuleNotFoundError,
    UnsupportedAuditDocTypeError,
    audit_document,
    ensure_default_rules,
    get_latest_audit_result,
    update_rule,
)


def make_invoice_document() -> Document:
    fields = {
        "invoice_code": "031002400111",
        "invoice_number": "25880001",
        "invoice_date": "2026-11-18",
        "buyer_name": "星河科技有限公司",
        "buyer_tax_id": "91310000MA1TEST01X",
        "seller_name": "沪上办公用品有限公司",
        "seller_tax_id": "91310000MA1TEST02Y",
        "items": [
            {
                "name": "办公耗材",
                "quantity": "10",
                "unit_price": "100.0",
                "amount": "1000.0",
                "tax_rate": "13%",
                "tax_amount": "130.0",
            }
        ],
        "amount_excluding_tax": "1000.0",
        "tax_amount": "130.0",
        "total_amount": "1130.0",
        "total_amount_cn": "壹仟壹佰叁拾元整",
        "remark": "合成样例",
    }
    return Document(
        doc_type="invoice",
        original_filename="发票_normal.pdf",
        stored_path="demo.pdf",
        file_ext=".pdf",
        file_size=128,
        sha256="b" * 64,
        status="parsed",
        parse_result={"text": "增值税发票 发票号码 25880001"},
        extraction_status="succeeded",
        extracted_fields=fields,
        extraction_confidence=0.98,
        extraction_meta={
            "field_confidence": {"total_amount": 0.99, "invoice_number": 0.99},
            "missing_fields": [],
            "notes": [],
        },
    )


def test_ensure_default_rules_seeds_and_is_idempotent(db_engine) -> None:
    session_factory = sessionmaker(bind=db_engine, autoflush=False, expire_on_commit=False)
    with session_factory() as db:
        rules = ensure_default_rules(db)
        assert len(rules) == 10
        assert [rule.rule_code for rule in rules] == [f"R{i:02d}" for i in range(1, 11)]
        first_ids = [rule.id for rule in rules]

        again = ensure_default_rules(db)
        assert len(again) == 10
        assert [rule.id for rule in again] == first_ids


def test_update_rule_persists_changes(db_engine) -> None:
    session_factory = sessionmaker(bind=db_engine, autoflush=False, expire_on_commit=False)
    with session_factory() as db:
        updated = update_rule(
            db,
            "R08",
            enabled=False,
            severity="error",
            params={"expense_limits": []},
        )
        assert updated.enabled is False
        assert updated.severity == "error"
        assert updated.params == {"expense_limits": []}

        with pytest.raises(RuleNotFoundError):
            update_rule(db, "R99", enabled=False)
        with pytest.raises(ValueError, match="severity"):
            update_rule(db, "R08", severity="fatal")


def test_audit_document_persists_result_and_rule_snapshot(db_engine) -> None:
    session_factory = sessionmaker(bind=db_engine, autoflush=False, expire_on_commit=False)
    with session_factory() as db:
        document = make_invoice_document()
        db.add(document)
        db.commit()
        db.refresh(document)

        result = audit_document(db, document, as_of_date=date(2026, 12, 21))

        assert result.decision == "auto_approved"
        assert result.failed_count == 0
        assert result.error_count == 0
        assert result.warning_count == 0
        assert result.passed_count == 8
        assert result.skipped_count == 2
        assert len(result.rule_results) == 10
        assert len(result.rules_snapshot) == 10
        snapshot_r03 = next(item for item in result.rules_snapshot if item["rule_code"] == "R03")
        assert snapshot_r03["severity"] == "error"
        assert snapshot_r03["enabled"] is True

        latest = get_latest_audit_result(db, document.id)
        assert latest is not None
        assert latest.id == result.id

        second = audit_document(db, document, as_of_date=date(2026, 12, 21))
        assert second.id != result.id
        latest_after = get_latest_audit_result(db, document.id)
        assert latest_after is not None
        assert latest_after.id == second.id


def test_audit_document_rejects_unready_or_unsupported_document(db_engine) -> None:
    session_factory = sessionmaker(bind=db_engine, autoflush=False, expire_on_commit=False)
    with session_factory() as db:
        not_extracted = make_invoice_document()
        not_extracted.extraction_status = None
        not_extracted.extracted_fields = None
        db.add(not_extracted)
        db.commit()
        with pytest.raises(AuditNotReadyError, match="尚未成功抽取"):
            audit_document(db, not_extracted)

        unknown = make_invoice_document()
        unknown.doc_type = "unknown"
        db.add(unknown)
        db.commit()
        with pytest.raises(UnsupportedAuditDocTypeError, match="不支持审核的单据类型"):
            audit_document(db, unknown)
