"""生成阶段 2 合成样例单据到 data/samples：发票、报销单、合同/付款申请。

运行后可用于接口冒烟与后续规则审核测试，所有内容均为虚构样例。
"""

from __future__ import annotations

from pathlib import Path

import fitz
from docx import Document as DocxDocument
from openpyxl import Workbook

BASE_DIR = Path(__file__).resolve().parents[1]
SAMPLE_DIR = BASE_DIR / "data" / "samples"

CJK_FONT = "china-s"


def write_text_pdf(path: Path, title: str, lines: list[str]) -> None:
    """用 PyMuPDF 内置中文字体生成带文本层的 PDF。"""
    document = fitz.open()
    page = document.new_page(width=595, height=842)
    page.insert_text((50, 64), title, fontname=CJK_FONT, fontsize=16)
    y = 96
    for line in lines:
        page.insert_text((50, y), line, fontname=CJK_FONT, fontsize=11)
        y += 22
    document.set_metadata({"title": title, "author": "finance-audit synthetic samples"})
    document.save(str(path))
    document.close()


def write_scanned_like_pdf(path: Path) -> None:
    """生成只有图形、没有文本层的 PDF，用于验证扫描件被标记为不可解析。"""
    document = fitz.open()
    page = document.new_page(width=595, height=842)
    page.draw_rect(fitz.Rect(60, 60, 535, 780), color=(0.6, 0.6, 0.6), fill=(0.92, 0.92, 0.92))
    document.set_metadata({"title": "合成扫描件样例", "author": "finance-audit synthetic samples"})
    document.save(str(path))
    document.close()


def build_invoice_normal() -> Path:
    path = SAMPLE_DIR / "invoice_normal_001.pdf"
    write_text_pdf(
        path,
        "增值税电子普通发票",
        [
            "发票代码：031002400111",
            "发票号码：25880001",
            "开票日期：2026-11-18",
            "购买方名称：星河科技有限公司",
            "购买方纳税人识别号：91310000MA1TEST01X",
            "销售方名称：沪上办公用品有限公司",
            "销售方纳税人识别号：91310000MA1TEST02Y",
            "货物或应税劳务名称：办公耗材",
            "数量：10  单价：100.00  金额：1000.00",
            "税率：13%  税额：130.00",
            "价税合计（小写）：¥1130.00",
            "价税合计（大写）：壹仟壹佰叁拾元整",
            "备注：合成样例，非真实发票",
        ],
    )
    return path


def build_invoice_anomaly_amount() -> Path:
    path = SAMPLE_DIR / "invoice_anomaly_amount_001.pdf"
    write_text_pdf(
        path,
        "增值税电子普通发票（异常样例：大小写金额不一致）",
        [
            "发票代码：031002400111",
            "发票号码：25880002",
            "开票日期：2026-11-19",
            "购买方名称：星河科技有限公司",
            "购买方纳税人识别号：91310000MA1TEST01X",
            "销售方名称：沪上办公用品有限公司",
            "销售方纳税人识别号：91310000MA1TEST02Y",
            "货物或应税劳务名称：办公耗材",
            "数量：10  单价：100.00  金额：1000.00",
            "税率：13%  税额：130.00",
            "价税合计（小写）：¥1350.00",
            "价税合计（大写）：壹仟壹佰叁拾元整",
            "备注：合成异常样例，小写金额与大写金额不一致",
        ],
    )
    return path


def build_expense_report_normal() -> Path:
    path = SAMPLE_DIR / "expense_report_normal_001.xlsx"
    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "报销明细"
    rows = [
        ["报销单号", "BX-2026-0001"],
        ["报销人", "张伟", "部门", "市场部"],
        ["提交日期", "2026-11-18"],
        [],
        ["费用类型", "发生日期", "金额（元）", "备注", "发票号码"],
        ["差旅住宿", "2026-11-05", 480, "上海出差 1 晚", "031002400111"],
        ["市内交通", "2026-11-05", 86.5, "机场到酒店", "031002400112"],
        ["业务招待", "2026-11-06", 320, "客户工作餐", "031002400113"],
        ["合计", "", 886.5, "", ""],
    ]
    for row in rows:
        sheet.append(row)
    sheet.column_dimensions["A"].width = 16
    sheet.column_dimensions["B"].width = 16
    sheet.column_dimensions["C"].width = 14
    sheet.column_dimensions["D"].width = 22
    sheet.column_dimensions["E"].width = 18
    workbook.save(str(path))
    workbook.close()
    return path


def build_expense_report_anomaly() -> Path:
    path = SAMPLE_DIR / "expense_report_anomaly_over_standard_001.xlsx"
    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "报销明细"
    rows = [
        ["报销单号", "BX-2026-0002"],
        ["报销人", "李娜", "部门", "销售部"],
        ["提交日期", "2026-11-20"],
        [],
        ["费用类型", "发生日期", "金额（元）", "备注", "发票号码"],
        ["差旅住宿", "2026-11-12", 820, "上海出差 1 晚，超过住宿标准 500 元/晚", "031002400121"],
        ["市内交通", "2026-11-12", 95, "高铁站到酒店", "031002400122"],
        ["合计", "", 915, "", ""],
    ]
    for row in rows:
        sheet.append(row)
    sheet.column_dimensions["A"].width = 16
    sheet.column_dimensions["B"].width = 16
    sheet.column_dimensions["C"].width = 14
    sheet.column_dimensions["D"].width = 34
    sheet.column_dimensions["E"].width = 18
    workbook.save(str(path))
    workbook.close()
    return path


def build_contract_normal() -> Path:
    path = SAMPLE_DIR / "contract_normal_001.docx"
    document = DocxDocument()
    document.add_heading("采购合同及付款申请", level=1)
    for line in [
        "合同编号：HT-2026-0012",
        "甲方（付款方）：星河科技有限公司",
        "乙方（收款方）：沪上办公用品有限公司",
        "合同金额（含税）：¥120,000.00",
        "付款安排：预付款 30%，验收合格后支付 60%，质保金 10%",
        "合同期限：2026-01-01 至 2026-12-31",
        "本次付款申请：合同金额的 30%，即 ¥36,000.00",
        "备注：合成样例，非真实合同",
    ]:
        document.add_paragraph(line)
    table = document.add_table(rows=1, cols=4)
    table.style = "Table Grid"
    header = table.rows[0].cells
    header[0].text = "期次"
    header[1].text = "付款条件"
    header[2].text = "比例"
    header[3].text = "金额（元）"
    for row_data in [
        ("第一期", "合同签订后 5 个工作日内", "30%", "36000.00"),
        ("第二期", "验收合格后 10 个工作日内", "60%", "72000.00"),
        ("第三期", "质保期满", "10%", "12000.00"),
    ]:
        cells = table.add_row().cells
        for cell, value in zip(cells, row_data):
            cell.text = value
    document.save(str(path))
    return path


def build_contract_anomaly_payment() -> Path:
    path = SAMPLE_DIR / "contract_anomaly_over_contract_001.pdf"
    write_text_pdf(
        path,
        "付款申请（异常样例：累计付款超过合同金额）",
        [
            "合同编号：HT-2026-0012",
            "甲方（付款方）：星河科技有限公司",
            "乙方（收款方）：沪上办公用品有限公司",
            "合同金额（含税）：¥120,000.00",
            "累计已付款：¥72,000.00",
            "本次申请付款：¥63,000.00",
            "累计付款合计：¥135,000.00",
            "异常说明：累计付款超过合同金额 15,000.00 元",
            "备注：合成异常样例，非真实合同",
        ],
    )
    return path


def build_invoice_scanned() -> Path:
    path = SAMPLE_DIR / "invoice_scanned_001.pdf"
    write_scanned_like_pdf(path)
    return path


def build_invoice_normal_002() -> Path:
    path = SAMPLE_DIR / "invoice_normal_002.pdf"
    write_text_pdf(
        path,
        "增值税电子普通发票",
        [
            "发票代码：031002400222",
            "发票号码：25880101",
            "开票日期：2026-12-01",
            "购买方名称：星河科技有限公司",
            "购买方纳税人识别号：91310000MA1TEST01X",
            "销售方名称：申城信息技术有限公司",
            "销售方纳税人识别号：91310000MA1TEST03Z",
            "货物或应税劳务名称：软件技术服务",
            "数量：1  单价：5000.00  金额：5000.00",
            "税率：6%  税额：300.00",
            "价税合计（小写）：¥5300.00",
            "价税合计（大写）：伍仟叁佰元整",
            "备注：合成样例，非真实发票",
        ],
    )
    return path


def build_invoice_blacklist() -> Path:
    path = SAMPLE_DIR / "invoice_anomaly_blacklist_001.pdf"
    write_text_pdf(
        path,
        "增值税电子普通发票（异常样例：销售方为黑名单供应商）",
        [
            "发票代码：031002400333",
            "发票号码：25880201",
            "开票日期：2026-12-05",
            "购买方名称：星河科技有限公司",
            "购买方纳税人识别号：91310000MA1TEST01X",
            "销售方名称：星辰黑名单贸易有限公司",
            "销售方纳税人识别号：91310000MA1TEST09Q",
            "货物或应税劳务名称：办公家具",
            "数量：2  单价：200.00  金额：400.00",
            "税率：13%  税额：52.00",
            "价税合计（小写）：¥452.00",
            "价税合计（大写）：肆佰伍拾贰元整",
            "备注：合成异常样例，销售方命中黑名单",
        ],
    )
    return path


def build_invoice_taxrate() -> Path:
    path = SAMPLE_DIR / "invoice_anomaly_taxrate_001.pdf"
    write_text_pdf(
        path,
        "增值税电子普通发票（异常样例：税率不在允许范围）",
        [
            "发票代码：031002400333",
            "发票号码：25880202",
            "开票日期：2026-12-06",
            "购买方名称：星河科技有限公司",
            "购买方纳税人识别号：91310000MA1TEST01X",
            "销售方名称：申城信息技术有限公司",
            "销售方纳税人识别号：91310000MA1TEST03Z",
            "货物或应税劳务名称：咨询服务",
            "数量：1  单价：1000.00  金额：1000.00",
            "税率：20%  税额：200.00",
            "价税合计（小写）：¥1200.00",
            "价税合计（大写）：壹仟贰佰元整",
            "备注：合成异常样例，税率 20% 不在允许范围",
        ],
    )
    return path


def build_invoice_future_date() -> Path:
    path = SAMPLE_DIR / "invoice_anomaly_future_date_001.pdf"
    write_text_pdf(
        path,
        "增值税电子普通发票（异常样例：开票日期晚于当前日期）",
        [
            "发票代码：031002400444",
            "发票号码：25880301",
            "开票日期：2027-01-15",
            "购买方名称：星河科技有限公司",
            "购买方纳税人识别号：91310000MA1TEST01X",
            "销售方名称：申城信息技术有限公司",
            "销售方纳税人识别号：91310000MA1TEST03Z",
            "货物或应税劳务名称：云服务费",
            "数量：1  单价：800.00  金额：800.00",
            "税率：6%  税额：48.00",
            "价税合计（小写）：¥848.00",
            "价税合计（大写）：捌佰肆拾捌元整",
            "备注：合成异常样例，开票日期晚于当前日期",
        ],
    )
    return path


def build_invoice_duplicate() -> Path:
    path = SAMPLE_DIR / "invoice_anomaly_duplicate_001.pdf"
    write_text_pdf(
        path,
        "增值税电子普通发票（异常样例：与已有发票重复）",
        [
            "发票代码：031002400111",
            "发票号码：25880001",
            "开票日期：2026-11-18",
            "购买方名称：星河科技有限公司",
            "购买方纳税人识别号：91310000MA1TEST01X",
            "销售方名称：沪上办公用品有限公司",
            "销售方纳税人识别号：91310000MA1TEST02Y",
            "货物或应税劳务名称：办公耗材",
            "数量：10  单价：100.00  金额：1000.00",
            "税率：13%  税额：130.00",
            "价税合计（小写）：¥1130.00",
            "价税合计（大写）：壹仟壹佰叁拾元整",
            "备注：合成异常样例，与 invoice_normal_001 发票代码号码相同",
        ],
    )
    return path


def build_expense_report_normal_002() -> Path:
    path = SAMPLE_DIR / "expense_report_normal_002.xlsx"
    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "报销明细"
    rows = [
        ["报销单号", "BX-2026-0003"],
        ["报销人", "王芳", "部门", "研发部"],
        ["提交日期", "2026-12-10"],
        [],
        ["费用类型", "发生日期", "金额（元）", "备注", "发票号码"],
        ["差旅住宿", "2026-12-03", 420, "北京出差 1 晚", "031002400301"],
        ["市内交通", "2026-12-03", 68, "机场到酒店", "031002400302"],
        ["办公用品", "2026-12-04", 156, "键盘鼠标采购", "031002400303"],
        ["合计", "", 644, "", ""],
    ]
    for row in rows:
        sheet.append(row)
    sheet.column_dimensions["A"].width = 16
    sheet.column_dimensions["B"].width = 16
    sheet.column_dimensions["C"].width = 14
    sheet.column_dimensions["D"].width = 24
    sheet.column_dimensions["E"].width = 18
    workbook.save(str(path))
    workbook.close()
    return path


def build_expense_report_entertainment() -> Path:
    path = SAMPLE_DIR / "expense_report_anomaly_entertainment_001.xlsx"
    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "报销明细"
    rows = [
        ["报销单号", "BX-2026-0004"],
        ["报销人", "赵敏", "部门", "销售部"],
        ["提交日期", "2026-12-12"],
        [],
        ["费用类型", "发生日期", "金额（元）", "备注", "发票号码"],
        ["业务招待", "2026-12-08", 680, "客户晚宴，超过单次招待标准 500 元", "031002400311"],
        ["市内交通", "2026-12-08", 72, "往返打车", "031002400312"],
        ["合计", "", 752, "", ""],
    ]
    for row in rows:
        sheet.append(row)
    sheet.column_dimensions["A"].width = 16
    sheet.column_dimensions["B"].width = 16
    sheet.column_dimensions["C"].width = 14
    sheet.column_dimensions["D"].width = 36
    sheet.column_dimensions["E"].width = 18
    workbook.save(str(path))
    workbook.close()
    return path


def build_contract_normal_002() -> Path:
    path = SAMPLE_DIR / "contract_normal_002.docx"
    document = DocxDocument()
    document.add_heading("采购合同及付款申请", level=1)
    for line in [
        "合同编号：HT-2026-0035",
        "甲方（付款方）：星河科技有限公司",
        "乙方（收款方）：申城信息技术有限公司",
        "合同金额（含税）：¥86,000.00",
        "付款安排：预付款 25%，验收合格后支付 65%，质保金 10%",
        "合同期限：2026-03-01 至 2027-02-28",
        "本次付款申请：合同金额的 25%，即 ¥21,500.00",
        "备注：合成样例，非真实合同",
    ]:
        document.add_paragraph(line)
    table = document.add_table(rows=1, cols=4)
    table.style = "Table Grid"
    header = table.rows[0].cells
    header[0].text = "期次"
    header[1].text = "付款条件"
    header[2].text = "比例"
    header[3].text = "金额（元）"
    for row_data in [
        ("第一期", "合同签订后 5 个工作日内", "25%", "21500.00"),
        ("第二期", "验收合格后 10 个工作日内", "65%", "55900.00"),
        ("第三期", "质保期满", "10%", "8600.00"),
    ]:
        cells = table.add_row().cells
        for cell, value in zip(cells, row_data):
            cell.text = value
    document.save(str(path))
    return path


def build_contract_blacklist() -> Path:
    path = SAMPLE_DIR / "contract_anomaly_blacklist_001.pdf"
    write_text_pdf(
        path,
        "付款申请（异常样例：收款方命中黑名单）",
        [
            "合同编号：HT-2026-0036",
            "甲方（付款方）：星河科技有限公司",
            "乙方（收款方）：测试黑名单供应商",
            "合同金额（含税）：¥50,000.00",
            "合同期限：2026-06-01 至 2026-12-31",
            "本次申请付款：¥10,000.00",
            "备注：合成异常样例，收款方命中黑名单",
        ],
    )
    return path


def main() -> int:
    SAMPLE_DIR.mkdir(parents=True, exist_ok=True)
    builders = [
        build_invoice_normal,
        build_invoice_normal_002,
        build_invoice_anomaly_amount,
        build_invoice_blacklist,
        build_invoice_taxrate,
        build_invoice_future_date,
        build_invoice_duplicate,
        build_invoice_scanned,
        build_expense_report_normal,
        build_expense_report_normal_002,
        build_expense_report_anomaly,
        build_expense_report_entertainment,
        build_contract_normal,
        build_contract_normal_002,
        build_contract_anomaly_payment,
        build_contract_blacklist,
    ]
    for builder in builders:
        path = builder()
        relative = path.relative_to(BASE_DIR)
        print(f"[OK] {relative} ({path.stat().st_size} bytes)")
    print(f"完成：共生成 {len(builders)} 个合成样例到 {SAMPLE_DIR.relative_to(BASE_DIR)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
