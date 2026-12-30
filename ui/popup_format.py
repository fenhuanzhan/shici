"""Pure formatting and error-classification helpers for TranslationPopup (no Qt imports)."""

from __future__ import annotations

import html
import re

ERROR_TITLES: dict[str, str] = {
    "offline": "网络不可用",
    "local_service": "本地模型未响应",
    "config": "翻译源未配置",
    "service": "翻译服务出错",
}

_POS_PREFIX_RE = re.compile(
    r"^\s*(n|v|vt|vi|adj|a|adv|prep|conj|pron|int|interj|num|art|abbr|aux|modal|pl|phr)\.\s*",
    re.IGNORECASE,
)


def _split_inline_pos(line: str) -> list[str]:
    """Split lines like 'n. A；n. B' when a semicolon precedes another POS tag."""
    parts = [p.strip() for p in re.split(r"[；;]", line)]
    out: list[str] = []
    for part in parts:
        if not part:
            continue
        if out and not _POS_PREFIX_RE.match(part):
            out[-1] = f"{out[-1]}；{part}"
        else:
            out.append(part)
    return out


def parse_word_senses(translation: str) -> list[tuple[str, str]]:
    """Parse dictionary translation text into ordered ``(pos, gloss)`` pairs.

    - Supports multi-line ECDICT-style strings (``n. ...\\nv. ...``).
    - Supports single-line Youdao-style strings (``n. A；n. B``).
    - Merges repeated POS tags with ``；``.
    - Lines without a POS prefix yield ``("", text)``.
    """
    raw = (translation or "").strip()
    if not raw:
        return []

    order: list[str] = []
    grouped: dict[str, list[str]] = {}

    for line in raw.splitlines():
        cleaned = line.strip()
        if not cleaned:
            continue
        segments = _split_inline_pos(cleaned)
        for seg in segments:
            match = _POS_PREFIX_RE.match(seg)
            if match:
                pos = f"{match.group(1).lower()}."
                gloss = seg[match.end() :].strip()
                if not gloss:
                    continue
            else:
                pos = ""
                gloss = seg
            if pos not in grouped:
                order.append(pos)
                grouped[pos] = []
            if gloss not in grouped[pos]:
                grouped[pos].append(gloss)

    return [(pos, "；".join(grouped[pos])) for pos in order]


def has_pos(senses: list[tuple[str, str]]) -> bool:
    """Return True when at least one parsed sense contains a part-of-speech tag."""
    return any(bool(pos) for pos, _gloss in senses)


def render_senses_html(
    senses: list[tuple[str, str]],
    muted_color: str,
    ink_color: str,
) -> str | None:
    """Render structured POS senses as lightweight HTML table, or None when no POS exists."""
    if not has_pos(senses):
        return None
    rows: list[str] = []
    for pos, gloss in senses:
        pos_html = html.escape(pos) if pos else "&nbsp;"
        gloss_html = html.escape(gloss)
        rows.append(
            "<tr>"
            f'<td style="color:{muted_color}; font-family:\'Segoe UI\', \'Microsoft YaHei UI\'; '
            f'font-size:12px; padding-right:8px; padding-top:2px; vertical-align:top; white-space:nowrap;">'
            f"{pos_html}</td>"
            f'<td style="color:{ink_color}; padding-bottom:4px; vertical-align:top;">'
            f"{gloss_html}</td>"
            "</tr>"
        )
    return f'<table cellspacing="0" cellpadding="0">{"".join(rows)}</table>'


def classify_error(message: str, detail: str = "") -> str:
    """Classify a translation error into ``local_service``, ``config``, ``offline``, or ``service``."""
    haystack = f"{message or ''} {detail or ''}"
    lower = haystack.lower()

    if (
        "本地模型" in haystack
        or "127.0.0.1" in lower
        or "localhost" in lower
    ):
        return "local_service"

    if (
        "api key" in lower
        or "未填写" in haystack
        or "还没有填写" in haystack
        or re.search(r"\b(401|403)\b", lower)
    ):
        return "config"

    if (
        "网络" in haystack
        or "连接失败" in haystack
        or "timeout" in lower
        or "timed out" in lower
        or "connectionerror" in lower
        or "nameresolution" in lower
        or "getaddrinfo" in lower
        or "max retries" in lower
    ):
        return "offline"

    return "service"
