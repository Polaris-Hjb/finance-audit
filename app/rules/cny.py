"""人民币大写金额解析：支持常见财务大写写法，返回 Decimal 金额。"""

from __future__ import annotations

from decimal import Decimal

_CN_DIGITS = {
    "零": 0,
    "〇": 0,
    "壹": 1,
    "贰": 2,
    "叁": 3,
    "肆": 4,
    "伍": 5,
    "陆": 6,
    "柒": 7,
    "捌": 8,
    "玖": 9,
    "一": 1,
    "二": 2,
    "三": 3,
    "四": 4,
    "五": 5,
    "六": 6,
    "七": 7,
    "八": 8,
    "九": 9,
}
_CN_UNITS = {"拾": 10, "十": 10, "佰": 100, "百": 100, "仟": 1000, "千": 1000}
_SECTION_UNITS = {"万": 10**4, "亿": 10**8}


def _parse_integer(part: str) -> int:
    """解析“元”之前的整数部分。"""
    total = 0
    section = 0
    number: int | None = None
    for char in part:
        if char in _CN_DIGITS:
            number = _CN_DIGITS[char]
        elif char in _CN_UNITS:
            unit = _CN_UNITS[char]
            if number is None:
                number = 1
            section += number * unit
            number = None
        elif char in _SECTION_UNITS:
            if number is not None:
                section += number
                number = None
            unit = _SECTION_UNITS[char]
            if unit == 10**8:
                total = (total + section) * unit
            else:
                total += section * unit
            section = 0
        else:
            raise ValueError(f"无法识别字符：{char}")
    if number is not None:
        section += number
    return total + section


def parse_cny_upper(text: str) -> Decimal:
    """把中文大写金额解析为两位小数的 Decimal，无法识别时抛出 ValueError。"""
    if not isinstance(text, str):
        raise ValueError("大写金额必须为字符串")
    cleaned = (
        text.strip()
        .replace("人民币", "")
        .replace("￥", "")
        .replace("¥", "")
        .replace(" ", "")
        .replace("整", "")
        .replace("正", "")
    )
    if not cleaned:
        raise ValueError("大写金额为空")

    integer_part = cleaned
    tail = ""
    for separator in ("元", "圆"):
        if separator in cleaned:
            integer_part, tail = cleaned.split(separator, 1)
            break

    integer_value = _parse_integer(integer_part) if integer_part else 0
    fraction = Decimal("0")
    number: int | None = None
    for char in tail:
        if char in _CN_DIGITS:
            number = _CN_DIGITS[char]
        elif char == "角":
            if number is None:
                raise ValueError("角位缺少数字")
            fraction += Decimal(number) * Decimal("0.1")
            number = None
        elif char == "分":
            if number is None:
                raise ValueError("分位缺少数字")
            fraction += Decimal(number) * Decimal("0.01")
            number = None
        else:
            raise ValueError(f"无法识别字符：{char}")
    if number not in (None, 0):
        raise ValueError("小数部分缺少单位")

    return (Decimal(integer_value) + fraction).quantize(Decimal("0.01"))
