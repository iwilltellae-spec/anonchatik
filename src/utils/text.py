"""Утилиты текста."""
from __future__ import annotations

import re

_ASTERISK = re.compile(r"\s*\*[^*\n]{1,200}\*\s*")


def strip_asterisks(text: str) -> str:
    out = _ASTERISK.sub(" ", text)
    out = re.sub(r"[ \t]{2,}", " ", out)
    out = re.sub(r" *\n *", "\n", out)
    return out.strip()


def split_messages(text: str, max_parts: int = 6) -> list[str]:
    raw_parts = [p.strip() for p in text.split("\n\n") if p.strip()]
    if not raw_parts:
        return [text.strip()] if text.strip() else []

    parts: list[str] = []
    for p in raw_parts:
        if len(p) <= 140:
            parts.append(p)
            continue
        sentences = re.split(r"(?<=[.!?…])\s+", p)
        cur = ""
        for s in sentences:
            if not cur:
                cur = s
            elif len(cur) + 1 + len(s) <= 140:
                cur += " " + s
            else:
                parts.append(cur.strip())
                cur = s
        if cur.strip():
            parts.append(cur.strip())

    if len(parts) > max_parts:
        head = parts[: max_parts - 1]
        tail = " ".join(parts[max_parts - 1:])
        parts = head + [tail]
    return parts


def typing_pause(text: str) -> float:
    return max(1.5, min(4.5, 0.8 + len(text) * 0.05))
