"""PII detection by column name and value masking."""
from __future__ import annotations

import re
from typing import Any

PII_NAME = re.compile(
    r"(e_?mail|phone|mobile|fax|ssn|social_?sec|passport|first_?name|last_?name|full_?name|surname|"
    r"given_?name|birth|dob|address|street|zip|postal|ip_?addr|iban|card_?n|credit|tax_?id|license)", re.I)


def is_pii_column(name: str) -> bool:
    return bool(PII_NAME.search(name))


def mask_value(value: Any) -> Any:
    if value is None or isinstance(value, bool):
        return value
    s = str(value)
    if "@" in s:
        local, _, domain = s.partition("@")
        tail = re.search(r"\d+$", local)       # keep the row counter so masked UNIQUE emails stay distinct
        return local[:1] + "***" + (tail.group(0) if tail else "") + "@" + domain
    if len(s) <= 1:
        return "*"
    if any(ch.isdigit() for ch in s):
        keep = s[-2:] if len(s) > 4 else ""
        return re.sub(r"\d", "*", s[:-2] if keep else s) + keep
    return s[:1] + "*" * min(len(s) - 1, 5)
