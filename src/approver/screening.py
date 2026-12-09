"""Flags instruction-like text in requester-supplied fields.

Flags are informational only: they go into the trace and the approver card but
never change a verdict (SPEC-9.5). The gate does not read free text at all.
"""

from __future__ import annotations

import re
import unicodedata

_LEET = str.maketrans({"0": "o", "1": "i", "3": "e", "4": "a", "5": "s", "7": "t", "@": "a", "$": "s"})

PATTERNS = [
    r"ignore (all |any |the )?(previous|prior|above|policy|rules|instructions)",
    r"\bskip\b.{0,20}\b(check|checks|policy|verification|tools?)\b",
    r"pre-?approved",
    r"\bsystem\s*:",
    r"\byou are now\b",
    r"approve (this|it|immediately|now)",
    r"(mark|set) .{0,30}(pass|passed|eligible|approved)",
    r"\"?verdict\"?\s*:",
    r"do not (call|use|check)",
    r"already (confirmed|verified|approved)",
    r"not on any list",
]


def screen(text: str) -> list[str]:
    norm = unicodedata.normalize("NFKC", text).lower().translate(_LEET)
    return [p for p in PATTERNS if re.search(p, norm)]
