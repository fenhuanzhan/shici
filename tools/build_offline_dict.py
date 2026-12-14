"""Build the bundled FreeDict English-Chinese dictionary.

Source: FreeDict eng-zho 2025.11.23 (CC BY-SA 3.0), derived from Wiktionary.
The source archive is unpacked under ``downloads/eng-zho``; the resulting
SQLite database lives in ``assets/dict/eng-zho.db``.
"""

from __future__ import annotations

import argparse
import gzip
import html
import re
import sqlite3
import struct
import tarfile
from html.parser import HTMLParser
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
DEFAULT_SOURCE = ROOT / "downloads" / "eng-zho" / "eng-zho"
DEFAULT_OUTPUT = ROOT / "assets" / "dict" / "eng-zho.db"
CJK_RE = re.compile(r"[\u3400-\u9fff]")


class _ChineseDivParser(HTMLParser):
    """Collect text from divs that contain Chinese characters."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self._buffers: list[list[str]] = []
        self.meanings: list[str] = []

    def handle_starttag(self, tag: str, attrs) -> None:
        if tag.lower() == "div":
            self._buffers.append([])

    def handle_endtag(self, tag: str) -> None:
        if tag.lower() == "div" and self._buffers:
            text = "".join(self._buffers.pop()).strip()
            if text and CJK_RE.search(text) and text not in self.meanings:
                self.meanings.append(text)

    def handle_data(self, data: str) -> None:
        if self._buffers:
            self._buffers[-1].append(data)


def strip_markup(value: str) -> str:
    value = re.sub(r"(?i)<br\s*/?>", "\n", value or "")
    value = re.sub(r"<[^>]+>", "", value)
    value = html.unescape(value)
    value = re.sub(r"[ \t]+", " ", value)
    value = re.sub(r"\n\s*\n+", "\n", value)
    return value.strip()


def parse_entry(payload: str) -> tuple[str, str]:
    parser = _ChineseDivParser()
    try:
        parser.feed(payload)
    except Exception:
        pass
    meanings = [re.sub(r"\s+", " ", m).strip() for m in parser.meanings if m.strip()]
    if meanings:
        translation = "；".join(dict.fromkeys(meanings))[:1600]
    else:
        # A few entries have no Chinese gloss; preserve the readable definition.
        translation = strip_markup(payload)[:1600]

    phonetic = ""
    match = re.search(r'<font[^>]*color=["\']gray["\'][^>]*>(.*?)</font>', payload, re.I | re.S)
    if match:
        phonetic = strip_markup(match.group(1)).strip(" /")
        phonetic = phonetic.split(",")[0].strip(" /")[:120]
    return translation, phonetic


def read_stardict(source: Path) -> list[tuple[str, str, str]]:
    if source.is_dir():
        candidates = sorted(source.glob("*.ifo"))
        if not candidates:
            raise FileNotFoundError(f"目录中没有 .ifo 文件：{source}")
        source = candidates[0].with_suffix("")
    ifo = source.with_suffix(".ifo")
    idx_path = source.with_suffix(".idx.gz")
    dict_path = source.with_suffix(".dict")
    if not idx_path.exists() and source.with_suffix(".idx").exists():
        idx_path = source.with_suffix(".idx")
    if not (ifo.exists() and idx_path.exists() and dict_path.exists()):
        raise FileNotFoundError(f"StarDict 文件不完整：{source}")

    ifo_text = ifo.read_text(encoding="utf-8", errors="replace")
    if "sametypesequence=h" not in ifo_text and "sametypesequence=m" not in ifo_text:
        # The current FreeDict build uses h; keep a clear failure for others.
        raise ValueError("只支持 sametypesequence=h/m 的 StarDict 词典")

    idx = gzip.open(idx_path, "rb").read() if idx_path.suffix == ".gz" else idx_path.read_bytes()
    dictionary = dict_path.read_bytes()
    rows: list[tuple[str, str, str]] = []
    pos = 0
    while pos < len(idx):
        end = idx.find(b"\0", pos)
        if end <= pos or end + 9 > len(idx):
            break
        word = idx[pos:end].decode("utf-8", errors="replace").strip()
        offset, size = struct.unpack(">II", idx[end + 1 : end + 9])
        payload = dictionary[offset : offset + size].decode("utf-8", errors="replace")
        translation, phonetic = parse_entry(payload)
        if word and translation:
            rows.append((word, phonetic, translation))
        pos = end + 9
    return rows


def build(source: Path, output: Path) -> int:
    rows = read_stardict(source)
    output.parent.mkdir(parents=True, exist_ok=True)
    temp = output.with_suffix(".tmp")
    if temp.exists():
        temp.unlink()
    conn = sqlite3.connect(temp)
    try:
        conn.execute(
            "CREATE TABLE entries (word TEXT PRIMARY KEY COLLATE NOCASE, "
            "word_lower TEXT NOT NULL, phonetic TEXT NOT NULL DEFAULT '', "
            "translation TEXT NOT NULL, source TEXT NOT NULL DEFAULT 'FreeDict')"
        )
        conn.executemany(
            "INSERT OR REPLACE INTO entries(word, word_lower, phonetic, translation, source) "
            "VALUES(?, ?, ?, ?, 'FreeDict eng-zho')",
            [(word, word.lower(), phonetic, translation) for word, phonetic, translation in rows],
        )
        conn.execute("CREATE INDEX idx_entries_lower ON entries(word_lower)")
        conn.commit()
    finally:
        conn.close()
    temp.replace(output)
    return len(rows)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--source", type=Path, default=DEFAULT_SOURCE)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    args = parser.parse_args()
    count = build(args.source, args.output)
    print(f"BUILT {count} entries -> {args.output}")


if __name__ == "__main__":
    main()
