"""默认审核规则配置：首次查询或审核时写入数据库，可在数据库中调整阈值、启停或严重级别。"""

from __future__ import annotations

from typing import Any

DEFAULT_RULE_CONFIGS: list[dict[str, Any]] = [
    {
        "rule_code": "R01",
        "name": "必填字段完整性",
        "description": "检查单据类型要求的必填字段是否缺失，缺失时转人工复核",
        "doc_types": ["invoice", "expense_report", "contract_payment"],
        "severity": "warning",
        "params": {
            "required_fields": {
                "invoice": [
                    "invoice_code",
                    "invoice_number",
                    "invoice_date",
                    "seller_name",
                    "seller_tax_id",
                    "buyer_name",
                    "total_amount",
                ],
                "expense_report": [
                    "report_number",
                    "applicant",
                    "department",
                    "submit_date",
                    "items",
                    "total_amount",
                ],
                "contract_payment": [
                    "contract_number",
                    "party_a",
                    "party_b",
                    "contract_amount",
                    "current_payment_amount",
                ],
            }
        },
    },
    {
        "rule_code": "R02",
        "name": "抽取置信度检查",
        "description": "整体置信度或字段置信度低于阈值时转人工复核",
        "doc_types": ["invoice", "expense_report", "contract_payment"],
        "severity": "warning",
        "params": {"min_confidence": 0.75, "min_field_confidence": 0.5},
    },
    {
        "rule_code": "R03",
        "name": "发票号重复检查",
        "description": "同一发票代码和发票号码在已抽取发票中重复出现时拒绝",
        "doc_types": ["invoice"],
        "severity": "error",
        "params": {},
    },
    {
        "rule_code": "R04",
        "name": "发票代码号码与税率合法性",
        "description": "检查发票代码、发票号码格式和明细税率是否在允许范围内",
        "doc_types": ["invoice"],
        "severity": "warning",
        "params": {
            "invoice_code_pattern": "^[0-9]{10,12}$",
            "invoice_number_pattern": "^[0-9]{8}$",
            "allowed_tax_rates": [0, 1, 3, 5, 6, 9, 13],
        },
    },
    {
        "rule_code": "R05",
        "name": "金额一致性检查",
        "description": "校验不含税金额、税额、明细金额与合计金额之间的算术关系",
        "doc_types": ["invoice", "expense_report"],
        "severity": "error",
        "params": {"tolerance": 0.01},
    },
    {
        "rule_code": "R06",
        "name": "大小写金额一致",
        "description": "校验发票价税合计小写金额与大写金额是否一致",
        "doc_types": ["invoice"],
        "severity": "error",
        "params": {"tolerance": 0.01},
    },
    {
        "rule_code": "R07",
        "name": "日期逻辑检查",
        "description": "检查发票日期不晚于当前日期、费用发生日期不晚于提交日期、合同起止日期顺序",
        "doc_types": ["invoice", "expense_report", "contract_payment"],
        "severity": "warning",
        "params": {},
    },
    {
        "rule_code": "R08",
        "name": "费用标准超标检查",
        "description": "检查报销明细是否超过配置的费用标准，超标时转人工复核",
        "doc_types": ["expense_report"],
        "severity": "warning",
        "params": {
            "expense_limits": [
                {"expense_type": "差旅住宿", "max_amount": 500.0, "note": "住宿费每晚上限 500 元"},
                {"expense_type": "业务招待", "max_amount": 500.0, "note": "单次业务招待上限 500 元"},
            ]
        },
    },
    {
        "rule_code": "R09",
        "name": "供应商黑名单检查",
        "description": "检查发票销售方或合同收款方是否命中供应商黑名单",
        "doc_types": ["invoice", "contract_payment"],
        "severity": "error",
        "params": {"blacklist": ["星辰黑名单贸易有限公司", "测试黑名单供应商"]},
    },
    {
        "rule_code": "R10",
        "name": "合同付款控制",
        "description": "检查本次付款、已付款与累计付款是否超过合同金额",
        "doc_types": ["contract_payment"],
        "severity": "error",
        "params": {"tolerance": 0.01},
    },
]
