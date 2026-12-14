"""Text normalisation and classification helpers."""

from __future__ import annotations

import re
import unicodedata

_CJK_RE = re.compile(r"[\u3040-\u30ff\u3400-\u4dbf\u4e00-\u9fff\uac00-\ud7af]")
_EN_WORD_RE = re.compile(r"[A-Za-z]+(?:['’\-][A-Za-z]+)*")


def clean_selection(text: str, max_chars: int = 2000) -> str:
    """Normalise a raw selection while preserving intentional line breaks."""
    if not text:
        return ""
    text = text.replace("\x00", "").replace("\r\n", "\n").replace("\r", "\n")
    text = unicodedata.normalize("NFKC", text)
    lines = [re.sub(r"[ \t\f\v]+", " ", line).strip() for line in text.split("\n")]
    text = "\n".join(line for line in lines if line)
    text = re.sub(r"\n{3,}", "\n\n", text).strip()
    if len(text) > max_chars:
        cut = text[:max_chars]
        if " " in cut[-80:]:
            cut = cut[: cut.rfind(" ")]
        text = cut.rstrip() + "…"
    return text


def one_line(text: str, limit: int = 160) -> str:
    text = re.sub(r"\s+", " ", (text or "").replace("\n", " ")).strip()
    return text if len(text) <= limit else text[: limit - 1].rstrip() + "…"


def classify_text(text: str) -> str:
    """Return one of ``word``, ``phrase`` or ``sentence``."""
    text = (text or "").strip()
    if not text:
        return "word"
    stripped = text.strip(" \t\n\"'“”‘’()[]{}<>《》")
    cjk_count = len(_CJK_RE.findall(stripped))
    words = _EN_WORD_RE.findall(stripped)

    if cjk_count:
        punctuation = any(ch in stripped for ch in "。！？!?；;，,")
        if cjk_count <= 4 and not punctuation and len(stripped) <= 12:
            return "word"
        if cjk_count <= 16 and not punctuation:
            return "phrase"
        return "sentence"

    if len(words) <= 1 and len(stripped) <= 40 and "\n" not in stripped:
        return "word"
    if len(words) <= 5 and len(stripped) <= 70 and not re.search(r"[.!?。！？]\s*$", stripped):
        return "phrase"
    return "sentence"


def detect_language(text: str) -> str:
    """Very small language guess used by translation providers.

    OCR often picks up a Chinese label next to an English paragraph.  Count
    the dominant script instead of treating any single CJK glyph as Chinese.
    """
    if re.search(r"[\u3040-\u30ff]", text):
        return "ja"
    if re.search(r"[\uac00-\ud7af]", text):
        return "ko"
    cjk_count = len(_CJK_RE.findall(text))
    latin_count = len(re.findall(r"[A-Za-z]", text))
    if cjk_count and latin_count > max(12, cjk_count * 2):
        return "en"
    if cjk_count:
        return "zh-CN"
    if re.search(r"[\u0400-\u04ff]", text):
        return "ru"
    return "en"


def target_for(source_lang: str, preferred: str = "zh-CN") -> str:
    if source_lang.lower().startswith(preferred.split("-")[0].lower()):
        return "en" if preferred.lower().startswith("zh") else "zh-CN"
    return preferred
