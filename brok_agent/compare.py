"""Comparisons that the model writes in its own words, such as "28.11 < 31.10", are checked by code."""
from __future__ import annotations

import re
from datetime import date

DAY = r"(?:\d{4}-\d{2}-\d{2}|\d{2}\.\d{2}(?:\.\d{4})?|\d{1,2}/\d{1,2}(?:/\d{4})?)"
NUMBER = r"\d{1,3}(?:[.,]\d{3})+"      # only whole amounts: "13.000.000 ≤ 15" may leave out the word "triệu"
END = r"(?![\d.,/%-]*\d|\s*(?:%|[+*/×x−-]\s*\d))"      # the value ends here: no longer number, no per cent, no sum
START = r"(?<![\d.,/+*×−=-])(?<![+*/×x−-]\s)"
SIGN = r"\s*(?<![-=])(<=|>=|≤|≥|<|>)\s*"
DAYS = re.compile(rf"{START}({DAY}){END}[^\d<>=≤≥\n;()]{{0,12}}{SIGN}[^\d<>=≤≥\n;()]{{0,20}}({DAY}){END}")
NUMBERS = re.compile(rf"{START}({NUMBER}){END}(?:\s?(?:đ|đồng|VND))?{SIGN}({NUMBER}){END}")


def as_day(text: str, year: int) -> date | None:
    parts = [int(p) for p in re.split(r"[-./]", text)]
    if parts[0] > 31:
        parts.reverse()
    try:
        return date(parts[2] if len(parts) > 2 else year, parts[1], parts[0])
    except ValueError:
        return None


def holds(a, sign: str, b) -> bool:
    return {"<": a < b, ">": a > b, "<=": a <= b, "≤": a <= b, ">=": a >= b, "≥": a >= b}[sign]


def wrong_comparisons(text: str) -> list[str]:
    """The comparisons in the text that are false. A date without a year takes the year of the other date."""
    wrong, days = [], []
    for m in DAYS.finditer(text):
        years = [int(y) for y in re.findall(r"\d{4}", m[1] + " " + m[3])]
        a, b = (as_day(m[k], years[0] if years else 2000) for k in (1, 3))
        if a and b:
            days.append(m.span())
            if not holds(a, m[2], b):
                wrong.append(m[0].strip())
    for m in NUMBERS.finditer(text):
        if any(m.start() < end and start < m.end() for start, end in days):
            continue
        a, b = (int(re.sub(r"\D", "", m[k])) for k in (1, 3))
        if not holds(a, m[2], b):
            wrong.append(m[0].strip())
    return list(dict.fromkeys(wrong))
