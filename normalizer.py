"""Vietnamese text normalizer for CakeByVPBank Piper TTS."""

from __future__ import annotations

import re
from typing import Match

_DIGITS = (
    "không",
    "một",
    "hai",
    "ba",
    "bốn",
    "năm",
    "sáu",
    "bảy",
    "tám",
    "chín",
)

# Brand names & banking/tech terms aligned with CakeByVPBank Piper v3 README
_PHRASE_REPLACEMENTS: tuple[tuple[re.Pattern[str], str], ...] = (
    (re.compile(r"\bcake\s+by\s+vpbank\b", re.IGNORECASE), "cách bai vi pi banh"),
    (re.compile(r"\bvpbank\b", re.IGNORECASE), "vi pi banh"),
    (re.compile(r"\bcake\b", re.IGNORECASE), "cách"),
    (re.compile(r"\bnext\s+gen\s+ai\b", re.IGNORECASE), "nếch gen ây ai"),
    (re.compile(r"\bface\s*id\b", re.IGNORECASE), "phây ai đi"),
    (re.compile(r"\bsmart\s*otp\b", re.IGNORECASE), "sờ mát ô tê pê"),
    (re.compile(r"\be-?kyc\b", re.IGNORECASE), "i cây oai xi"),
)

_ACRONYM_MAP: dict[str, str] = {
    "OTP": "ô tê pê",
    "PIN": "pin",
    "CCCD": "căn cước công dân",
    "CMND": "chứng minh nhân dân",
    "QR": "quy rờ",
    "ATM": "ây ti em",
    "POS": "pót",
    "SMS": "ét em ét",
    "API": "ây pi ai",
    "AI": "ây ai",
    "TTS": "ti ti ét",
    "ASR": "ây ét rờ",
    "SDK": "ét đi cây",
    "URL": "u rờ lờ",
    "PDF": "pê đê ép",
    "VIP": "vip",
    "CEO": "xi i ô",
    "CSKH": "chăm sóc khách hàng",
    "TNHH": "trách nhiệm hữu hạn",
    "TP": "thành phố",
    "HCM": "Hồ Chí Minh",
    "HN": "Hà Nội",
    "VN": "Việt Nam",
    "VND": "đồng",
    "VNĐ": "đồng",
    "USD": "đô la Mỹ",
    "EUR": "ơ rô",
    "GBP": "bảng Anh",
    "JPY": "yên Nhật",
    "WAV": "uây",
    "MP3": "em pê ba",
    "MB": "mê ga bai",
    "GB": "ghi ga bai",
    "KB": "ki lô bai",
    "TB": "tê ra bai",
    "GHz": "ghi ga héc",
    "MHz": "mê ga héc",
    "kHz": "ki lô héc",
    "Hz": "héc",
}

_UNIT_MAP: dict[str, str] = {
    "km": "ki lô mét",
    "cm": "xen ti mét",
    "mm": "mi li mét",
    "kg": "ki lô gam",
    "mg": "mi li gam",
    "ml": "mi li lít",
    "m2": "mét vuông",
    "m²": "mét vuông",
    "m3": "mét khối",
    "m³": "mét khối",
    "°C": "độ xê",
    "°F": "độ ép",
    "℃": "độ xê",
}


def _read_three_digits(num: int, full_hundreds: bool = False) -> str:
    """Read a number 0..999 in Vietnamese."""
    hundreds = num // 100
    tens = (num % 100) // 10
    ones = num % 10
    parts: list[str] = []

    if hundreds > 0 or full_hundreds:
        parts.append(f"{_DIGITS[hundreds]} trăm")
        if tens == 0 and ones > 0:
            parts.append("linh")

    if tens > 1:
        parts.append(f"{_DIGITS[tens]} mươi")
        if ones == 1:
            parts.append("mốt")
        elif ones == 4:
            parts.append("tư")
        elif ones == 5:
            parts.append("lăm")
        elif ones > 0:
            parts.append(_DIGITS[ones])
    elif tens == 1:
        parts.append("mười")
        if ones == 5:
            parts.append("lăm")
        elif ones > 0:
            parts.append(_DIGITS[ones])
    elif ones > 0:
        parts.append(_DIGITS[ones])

    return " ".join(parts)


def integer_to_vietnamese(n: int) -> str:
    """Convert any integer to Vietnamese words."""
    if n == 0:
        return "không"
    if n < 0:
        return f"âm {integer_to_vietnamese(-n)}"

    scales = ("", "nghìn", "triệu", "tỷ", "nghìn tỷ", "triệu tỷ")
    groups: list[int] = []
    temp = n
    while temp > 0:
        groups.append(temp % 1000)
        temp //= 1000

    parts: list[str] = []
    highest_idx = len(groups) - 1
    for idx in range(highest_idx, -1, -1):
        val = groups[idx]
        if val == 0:
            continue
        full_hundreds = idx < highest_idx
        chunk = _read_three_digits(val, full_hundreds=full_hundreds)
        scale = scales[idx] if idx < len(scales) else ""
        parts.append(f"{chunk} {scale}".strip())

    return " ".join(parts)


def digits_to_vietnamese(raw: str) -> str:
    """Read a digit string digit-by-digit (for phone numbers, OTPs, leading-zero codes)."""
    return " ".join(_DIGITS[int(ch)] for ch in raw if ch.isdigit())


def _parse_grouped_or_decimal(raw_num: str) -> str:
    """Convert a numeric literal (supporting Vietnamese grouping dots or decimals) to words."""
    negative = raw_num.startswith("-")
    num_str = raw_num.lstrip("+-")

    # Thousand-grouped integer like 8.560.000 or 1,200,000 or 10.000
    if re.fullmatch(r"\d{1,3}(?:\.\d{3})+", num_str) or re.fullmatch(
        r"\d{1,3}(?:,\d{3})+", num_str
    ):
        clean = re.sub(r"[.,]", "", num_str)
        words = integer_to_vietnamese(int(clean))
        return f"âm {words}" if negative else words

    # Leading zeros with >= 2 digits (e.g. 0912345678, 007)
    if len(num_str) >= 2 and num_str.startswith("0") and "." not in num_str and "," not in num_str:
        return digits_to_vietnamese(num_str)

    # Decimal number with comma or single dot (e.g. 5,5 or 3.14)
    if "," in num_str or "." in num_str:
        sep = "," if "," in num_str else "."
        left, right = num_str.split(sep, 1)
        if left.isdigit() and right.isdigit():
            left_words = integer_to_vietnamese(int(left))
            if len(right) <= 2 and not right.startswith("0"):
                right_words = integer_to_vietnamese(int(right))
            else:
                right_words = digits_to_vietnamese(right)
            res = f"{left_words} phẩy {right_words}"
            return f"âm {res}" if negative else res

    if num_str.isdigit():
        # Very long numbers (>12 digits) read digit-by-digit
        if len(num_str) > 12:
            return digits_to_vietnamese(num_str)
        words = integer_to_vietnamese(int(num_str))
        return f"âm {words}" if negative else words

    return raw_num


def _replace_date(match: Match[str]) -> str:
    prefix = match.group("prefix") or ""
    day = int(match.group("day"))
    month = int(match.group("month"))
    year = match.group("year")
    if not (1 <= day <= 31 and 1 <= month <= 12):
        return match.group(0)

    day_str = integer_to_vietnamese(day)
    if month == 4:
        month_str = "tư"
    else:
        month_str = integer_to_vietnamese(month)

    head = f"{prefix}{day_str} tháng {month_str}" if prefix else f"ngày {day_str} tháng {month_str}"
    if year:
        return f"{head} năm {integer_to_vietnamese(int(year))}"
    return head


def _replace_time(match: Match[str]) -> str:
    hour = int(match.group("hour"))
    minute = match.group("minute")
    if hour > 24:
        return match.group(0)
    hour_words = integer_to_vietnamese(hour)
    if minute is None or minute == "":
        return f"{hour_words} giờ"
    minute_val = int(minute)
    if minute_val > 59:
        return match.group(0)
    if minute_val == 0:
        return f"{hour_words} giờ"
    return f"{hour_words} giờ {integer_to_vietnamese(minute_val)} phút"


def normalize_vietnamese(text: str) -> str:
    """Normalize Vietnamese text (numbers, dates, currency, acronyms) for CakeByVPBank Piper TTS."""
    if not text:
        return ""

    out = text.strip()

    # Standardize dashes, bullets, and line breaks for natural pauses
    out = out.replace("\r\n", "\n").replace("\r", "\n")
    out = re.sub(r"[•●▪▫‣◦]", ", ", out)
    out = re.sub(r"\n{2,}", ". ", out)
    out = out.replace("\n", ", ")
    out = re.sub(r"[“”\"«»]", "", out)
    out = re.sub(r"\s*[—–]\s*", ", ", out)

    # Brand & multi-word terms
    for pattern, repl in _PHRASE_REPLACEMENTS:
        out = pattern.sub(repl, out)

    # Time formats: 14:30, 14h30, 9h05, 8h
    out = re.sub(
        r"\b(?P<hour>\d{1,2})\s*(?::|h|g)\s*(?P<minute>\d{2})?(?:\s*(?:phút|p))?\b",
        _replace_time,
        out,
        flags=re.IGNORECASE,
    )

    # Dates: ngày 15/03/2026 or 15/03/2026 or 15-03
    out = re.sub(
        r"(?P<prefix>\bngày\s+)?\b(?P<day>\d{1,2})[/-](?P<month>\d{1,2})(?:[/-](?P<year>\d{4}))?\b",
        _replace_date,
        out,
        flags=re.IGNORECASE,
    )

    # Currency shorthand: 500k, 2.5tr, 2tr
    out = re.sub(
        r"\b(\d+(?:[.,]\d+)?)\s*(tr|triệu)\b",
        lambda m: f"{_parse_grouped_or_decimal(m.group(1))} triệu",
        out,
        flags=re.IGNORECASE,
    )
    out = re.sub(
        r"\b(\d+(?:[.,]\d+)?)\s*k\b",
        lambda m: f"{_parse_grouped_or_decimal(m.group(1))} nghìn",
        out,
        flags=re.IGNORECASE,
    )

    # Currency symbols & codes attached to numbers
    out = re.sub(
        r"\$\s*(\d+(?:[.,]\d+)*)",
        lambda m: f"{_parse_grouped_or_decimal(m.group(1))} đô la",
        out,
    )
    out = re.sub(
        r"(\d+(?:[.,]\d+)*)\s*(?:₫|đ\b|vnđ\b|vnd\b)",
        lambda m: f"{_parse_grouped_or_decimal(m.group(1))} đồng",
        out,
        flags=re.IGNORECASE,
    )

    # Percentages: 12%, 5.5%
    out = re.sub(
        r"(-?\d+(?:[.,]\d+)*)\s*%",
        lambda m: f"{_parse_grouped_or_decimal(m.group(1))} phần trăm",
        out,
    )

    # Ranges like 10-20 or 2 - 5
    out = re.sub(
        r"\b(\d+(?:[.,]\d+)*)\s*-\s*(\d+(?:[.,]\d+)*)\b",
        lambda m: f"{_parse_grouped_or_decimal(m.group(1))} đến {_parse_grouped_or_decimal(m.group(2))}",
        out,
    )

    # Units attached to numbers
    unit_pattern = "|".join(re.escape(u) for u in sorted(_UNIT_MAP, key=len, reverse=True))
    out = re.sub(
        rf"(-?\d+(?:[.,]\d+)*)\s*({unit_pattern})\b",
        lambda m: f"{_parse_grouped_or_decimal(m.group(1))} {_UNIT_MAP.get(m.group(2), _UNIT_MAP.get(m.group(2).lower(), m.group(2)))}",
        out,
    )

    # Phone numbers with spaces/dots like 0912 345 678
    out = re.sub(
        r"\b(0\d{2,3})[.\s-](\d{3})[.\s-](\d{3,4})\b",
        lambda m: digits_to_vietnamese(m.group(1) + m.group(2) + m.group(3)),
        out,
    )

    # Acronyms (case-sensitive match for uppercase tokens, plus known mixed-case units)
    acronym_keys = "|".join(re.escape(k) for k in sorted(_ACRONYM_MAP, key=len, reverse=True))
    out = re.sub(
        rf"\b({acronym_keys})\b",
        lambda m: _ACRONYM_MAP[m.group(1)],
        out,
    )

    # Remaining numbers (grouped, decimal, or integers)
    out = re.sub(
        r"(?<![A-Za-zÀ-ỹ])-?\d+(?:[.,]\d+)*(?![A-Za-zÀ-ỹ])",
        lambda m: _parse_grouped_or_decimal(m.group(0)),
        out,
    )

    # Clean redundant punctuation and whitespace
    out = re.sub(r"\s+([,.;:!?])", r"\1", out)
    out = re.sub(r"([,.;:!?]){2,}", r"\1", out)
    out = re.sub(r"\s{2,}", " ", out).strip()
    return out
