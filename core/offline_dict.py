"""A tiny local dictionary, used before online services for English words.

The bundled database is built from FreeDict eng-zho (CC BY-SA 3.0).  Users can
also point the app at an ECDICT ``stardict.db`` file from Settings.
"""

from __future__ import annotations

import sqlite3
import threading
from pathlib import Path

from core.paths import app_data_dir, resource_path

BUNDLED_DICT = resource_path("assets/dict/eng-zho.db")


class OfflineDictionary:
    """Look up English headwords in SQLite dictionaries.

    Two schemas are supported:
    * the bundled FreeDict database (``entries`` table)
    * ECDICT / StarDict SQLite databases (``stardict`` table)
    """

    def __init__(self, bundled: Path | None = None):
        self.bundled = Path(bundled or BUNDLED_DICT)
        self._conn: sqlite3.Connection | None = None
        self._path: Path | None = None
        self._lock = threading.RLock()

    @property
    def available(self) -> bool:
        return self.bundled.exists()

    def _connect(self, path: Path) -> sqlite3.Connection | None:
        if not path.exists():
            return None
        if self._conn is not None and self._path == path:
            return self._conn
        if self._conn is not None:
            try:
                self._conn.close()
            except Exception:
                pass
        conn = sqlite3.connect(str(path), check_same_thread=False)
        conn.row_factory = sqlite3.Row
        self._conn = conn
        self._path = path
        return conn

    @staticmethod
    def _inflection_candidates(word: str) -> list[str]:
        lower = word.lower()
        candidates = [word]
        if lower != word:
            candidates.insert(0, lower)
        for suffix, replacements in (
            ("'s", ("",)),
            ("’s", ("",)),
            ("ies", ("y",)),
            ("ied", ("y",)),
            ("es", ("", "e")),
            ("s", ("",)),
            ("ing", ("", "e")),
            ("ed", ("", "e")),
            ("er", ("", "e")),
            ("est", ("", "e")),
        ):
            if lower.endswith(suffix) and len(lower) > len(suffix) + 2:
                stem = lower[: -len(suffix)]
                for rep in replacements:
                    candidates.append(stem + rep)
                if suffix in {"ing", "ed", "er", "est"} and len(stem) >= 3 and stem[-1] == stem[-2]:
                    candidates.append(stem[:-1])
        return list(dict.fromkeys(candidates))

    @staticmethod
    def discover_ecdict() -> Path | None:
        """Scan common application folders for an ECDICT ``stardict.db`` file."""
        roots = [
            app_data_dir(),
            resource_path("assets/dict"),
            Path(__file__).resolve().parents[1] / "downloads",
            Path.home() / "Downloads",
        ]
        names = ("stardict.db", "ecdict.db", "ecdict-sqlite.db")
        for root in roots:
            if not root.exists():
                continue
            for name in names:
                candidate = root / name
                if candidate.is_file():
                    return candidate
        return None

    def inspect(self, path: str | Path) -> dict[str, object]:
        p = Path(path)
        if not p.is_file():
            return {"valid": False, "schema": "", "count": 0}
        try:
            conn = sqlite3.connect(str(p), timeout=3)
            try:
                for table in ("entries", "stardict"):
                    cols = {r[1] for r in conn.execute(f"PRAGMA table_info({table})")}
                    if cols:
                        cnt = int(conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0])
                        return {"valid": cnt > 0, "schema": table, "count": cnt}
            finally:
                conn.close()
        except Exception:
            pass
        return {"valid": False, "schema": "", "count": 0}

    def lookup(self, word: str, extra_path: str = "") -> tuple[str, str, str] | None:
        word = (word or "").strip().strip(".,;:!?()[]{}<>\"'“”‘’")
        if not word:
            return None
        candidates = self._inflection_candidates(word)
        discovered = Path(extra_path) if extra_path else self.discover_ecdict()
        with self._lock:
            paths = [discovered] if discovered else []
            if self.bundled not in paths:
                paths.append(self.bundled)
            for path in paths:
                conn = self._connect(path)
                if conn is None:
                    continue
                try:
                    cols = {row[1] for row in conn.execute("PRAGMA table_info(entries)")}
                    if cols:
                        key_col = "word_lower" if "word_lower" in cols else "word"
                        for candidate in candidates:
                            row = conn.execute(
                                f"SELECT word, phonetic, translation FROM entries "
                                f"WHERE {key_col} = ? COLLATE NOCASE LIMIT 1",
                                (candidate,),
                            ).fetchone()
                            if row:
                                provider = (
                                    "FreeDict 离线词典"
                                    if path == self.bundled
                                    else "ECDICT 离线词典"
                                )
                                return (
                                    str(row["translation"]).strip(),
                                    str(row["phonetic"] or "").strip(),
                                    provider,
                                )
                        continue
                    # ECDICT schema: stardict(word, phonetic, translation, ...)
                    for candidate in candidates:
                        row = conn.execute(
                            "SELECT word, phonetic, translation FROM stardict "
                            "WHERE word = ? COLLATE NOCASE LIMIT 1",
                            (candidate,),
                        ).fetchone()
                        if row:
                            return (
                                str(row["translation"]).strip(),
                                str(row["phonetic"] or "").strip(),
                                "ECDICT 离线词典",
                            )
                except Exception:
                    continue
        return None

    def count(self, extra_path: str = "") -> int:
        with self._lock:
            conn = self._connect(Path(extra_path) if extra_path else self.bundled)
            if conn is None:
                return 0
            try:
                return int(conn.execute("SELECT COUNT(*) FROM entries").fetchone()[0])
            except Exception:
                try:
                    return int(conn.execute("SELECT COUNT(*) FROM stardict").fetchone()[0])
                except Exception:
                    return 0

    def close(self) -> None:
        with self._lock:
            if self._conn is not None:
                try:
                    self._conn.close()
                except Exception:
                    pass
                self._conn = None
                self._path = None
