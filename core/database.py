"""SQLite persistence for the vocabulary notebook and review schedule."""

from __future__ import annotations

import csv
import sqlite3
import threading
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Iterable

from core.paths import database_path

SCHEMA = """
CREATE TABLE IF NOT EXISTS entries (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    text TEXT NOT NULL,
    text_key TEXT NOT NULL,
    translation TEXT NOT NULL DEFAULT '',
    phonetic TEXT NOT NULL DEFAULT '',
    kind TEXT NOT NULL DEFAULT 'word',
    notes TEXT NOT NULL DEFAULT '',
    tags TEXT NOT NULL DEFAULT '',
    lookup_count INTEGER NOT NULL DEFAULT 1,
    review_count INTEGER NOT NULL DEFAULT 0,
    lapses INTEGER NOT NULL DEFAULT 0,
    ease REAL NOT NULL DEFAULT 2.5,
    interval_days REAL NOT NULL DEFAULT 0,
    due_at TEXT NOT NULL,
    last_reviewed_at TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE UNIQUE INDEX IF NOT EXISTS idx_entries_text_key ON entries(text_key COLLATE NOCASE);
CREATE INDEX IF NOT EXISTS idx_entries_due ON entries(due_at);
CREATE INDEX IF NOT EXISTS idx_entries_created ON entries(created_at);

CREATE TABLE IF NOT EXISTS occurrences (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    entry_id INTEGER NOT NULL REFERENCES entries(id) ON DELETE CASCADE,
    context TEXT NOT NULL DEFAULT '',
    source_app TEXT NOT NULL DEFAULT '',
    source_title TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_occurrences_entry ON occurrences(entry_id);

CREATE TABLE IF NOT EXISTS review_log (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    entry_id INTEGER NOT NULL REFERENCES entries(id) ON DELETE CASCADE,
    rating TEXT NOT NULL,
    reviewed_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_review_log_time ON review_log(reviewed_at);

CREATE TABLE IF NOT EXISTS settings (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS meta (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);
"""

DEFAULT_SETTINGS: dict[str, str] = {
    "provider": "mymemory",
    "target_lang": "zh-CN",
    "hotkey": "Alt+Q",
    "polish_hotkey": "Alt+E",
    "ocr_hotkey": "Alt+O",
    "hotkey_excluded_apps": "",
    "hotkeys_paused": "0",
    "polish_style": "fluent",
    "offline_dict": "1",
    "offline_dict_path": "",
    "auto_select": "0",
    "auto_start": "0",
    "show_orb": "1",
    "auto_save": "1",
    "auto_save_words_only": "1",
    "review_interval_min": "30",
    "review_batch_size": "5",
    "review_auto_rain": "1",
    "mymemory_email": "",
    "local_base_url": "http://127.0.0.1:8081/v1",
    "local_model": "ggml-org/gemma-4-E2B-it-GGUF:Q4_0",
    "local_api_key": "",
    "local_start_script": r"E:\Yolo\Qwen3.5_0.8B\llama.cpp\start-gemma4-e2b.bat",
    "openai_format": "openai",
    "cloud_preset": "deepseek",
    "openai_base_url": "https://api.deepseek.com/v1",
    "openai_api_key": "",
    "openai_model": "deepseek-chat",
    "polish_provider": "auto",
    "polish_provider_explicit": "0",
    "polish_protect_markup": "1",
    "polish_custom_prompt": "",
    "deepl_api_key": "",
    "orb_x": "",
    "orb_y": "",
    "window_geometry": "",
    "first_run_done": "0",
}


_POLISH_PIN_VALUES = {"local", "cloud"}
_TRUE_VALUES = {"1", "true", "yes", "on"}
_FALSE_VALUES = {"0", "false", "no", "off"}


def polish_provider_is_explicit(db, value: str | None = None) -> bool:
    """Whether the stored polish provider is a user-pinned choice.

    Databases created before the explicit-pin marker existed have no
    ``polish_provider_explicit`` row.  In that case a non-auto value is treated
    as a real choice for backwards compatibility; the migration writes an
    explicit ``0`` for the old implicit local default.
    """
    source = (
        value if value is not None else (db.get_setting("polish_provider", "auto") or "auto")
    )
    source = str(source).strip().lower()
    if source not in _POLISH_PIN_VALUES:
        return False
    raw = str(db.get_setting("polish_provider_explicit", "") or "").strip().lower()
    if not raw:
        return True
    return raw in _TRUE_VALUES


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


def iso(value: datetime | None = None) -> str:
    return (value or utc_now()).isoformat(timespec="seconds")


def parse_iso(value: str | None) -> datetime | None:
    if not value:
        return None
    try:
        parsed = datetime.fromisoformat(value)
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=timezone.utc)
        return parsed
    except ValueError:
        return None


def local_midnight_utc_iso() -> str:
    now_local = datetime.now().astimezone()
    midnight = now_local.replace(hour=0, minute=0, second=0, microsecond=0)
    return midnight.astimezone(timezone.utc).isoformat(timespec="seconds")


def human_time(value: str | None) -> str:
    dt = parse_iso(value)
    if not dt:
        return ""
    local = dt.astimezone()
    now = utc_now().astimezone()
    if local.date() == now.date():
        return local.strftime("%H:%M")
    if local.year == now.year:
        return local.strftime("%m/%d")
    return local.strftime("%Y/%m/%d")


def _key(text: str) -> str:
    return " ".join((text or "").split()).strip().casefold()


def _row_dict(row: sqlite3.Row | None) -> dict[str, Any] | None:
    return dict(row) if row is not None else None


class Database:
    def __init__(self, path: str | Path | None = None):
        self.path = Path(path) if path else database_path()
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self.conn = sqlite3.connect(str(self.path), check_same_thread=False, timeout=12)
        self.conn.row_factory = sqlite3.Row
        self.conn.execute("PRAGMA journal_mode=WAL")
        self.conn.execute("PRAGMA foreign_keys=ON")
        self.conn.executescript(SCHEMA)
        self._seed_settings()
        self._migrate_settings()
        self.conn.commit()

    def _seed_settings(self) -> None:
        for key, value in DEFAULT_SETTINGS.items():
            self.conn.execute(
                "INSERT OR IGNORE INTO settings(key, value) VALUES (?, ?)", (key, value)
            )

    def _migrate_settings(self) -> None:
        """One-time migrations for existing user databases."""
        row = self.conn.execute(
            "SELECT value FROM meta WHERE key = 'auto_select_default_off_v1'"
        ).fetchone()
        if row is None:
            # Previously auto_select defaulted to '1' while the 64-bit mouse hook
            # failed silently. Turn it off once so drag-selecting does not
            # unexpectedly pop up translations unless explicitly enabled.
            self.conn.execute(
                "INSERT INTO settings(key, value) VALUES ('auto_select', '0') "
                "ON CONFLICT(key) DO UPDATE SET value = '0'"
            )
            self.conn.execute(
                "INSERT INTO meta(key, value) VALUES ('auto_select_default_off_v1', '1')"
            )

        row = self.conn.execute(
            "SELECT value FROM meta WHERE key = 'polish_follow_cloud_v1'"
        ).fetchone()
        if row is None:
            # Older builds pinned polish to local even after cloud translation
            # was enabled. Move that legacy pairing to auto once; users can
            # still explicitly pin polish to local or cloud afterwards.
            provider = self.conn.execute(
                "SELECT value FROM settings WHERE key = 'provider'"
            ).fetchone()
            polish = self.conn.execute(
                "SELECT value FROM settings WHERE key = 'polish_provider'"
            ).fetchone()
            if (
                provider is not None
                and polish is not None
                and str(provider["value"]) == "openai"
                and str(polish["value"]) == "local"
            ):
                self.conn.execute(
                    "UPDATE settings SET value = 'auto' WHERE key = 'polish_provider'"
                )
                self.conn.execute(
                    "INSERT INTO settings(key, value) VALUES ('polish_provider_explicit', '0') "
                    "ON CONFLICT(key) DO UPDATE SET value = '0'"
                )
            self.conn.execute(
                "INSERT INTO meta(key, value) VALUES ('polish_follow_cloud_v1', '1')"
            )

        row = self.conn.execute(
            "SELECT value FROM meta WHERE key = 'polish_provider_explicit_v1'"
        ).fetchone()
        if row is None:
            # Older builds stored "local" as the default without recording
            # whether the user had pinned it.  Treat that legacy local value as
            # auto-follow (it still resolves to local while the translation
            # source is local, but follows cloud once the user switches).  Old
            # "cloud" values were never defaults, so keep them pinned.
            polish = self.conn.execute(
                "SELECT value FROM settings WHERE key = 'polish_provider'"
            ).fetchone()
            polish_value = str(polish["value"]).strip().lower() if polish is not None else "auto"
            if polish_value == "cloud":
                explicit_value = "1"
            else:
                explicit_value = "0"
                if polish_value == "local":
                    self.conn.execute(
                        "UPDATE settings SET value = 'auto' WHERE key = 'polish_provider'"
                    )
            self.conn.execute(
                "INSERT INTO settings(key, value) VALUES ('polish_provider_explicit', ?) "
                "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
                (explicit_value,),
            )
            self.conn.execute(
                "INSERT INTO meta(key, value) VALUES ('polish_provider_explicit_v1', '1')"
            )

    def close(self) -> None:
        with self._lock:
            self._closed = True
            self.conn.close()

    # ------------------------------------------------------------------ settings
    def get_setting(self, key: str, default: str | None = None) -> str:
        with self._lock:
            row = self.conn.execute(
                "SELECT value FROM settings WHERE key = ?", (key,)
            ).fetchone()
        if row is not None:
            return str(row["value"])
        if default is not None:
            return default
        return DEFAULT_SETTINGS.get(key, "")

    def set_setting(self, key: str, value: Any) -> None:
        if isinstance(value, bool):
            value = "1" if value else "0"
        with self._lock:
            if key == "polish_provider":
                normalized = str(value).strip().lower()
                if normalized not in {"auto", "local", "cloud"}:
                    normalized = "auto"
                value = normalized
                explicit_value = "1" if normalized in _POLISH_PIN_VALUES else "0"
                self.conn.execute(
                    "INSERT INTO settings(key, value) VALUES (?, ?) "
                    "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
                    (key, value),
                )
                self.conn.execute(
                    "INSERT INTO settings(key, value) VALUES ('polish_provider_explicit', ?) "
                    "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
                    (explicit_value,),
                )
                self.conn.commit()
                return
            if key == "polish_provider_explicit":
                raw = str(value).strip().lower()
                if raw in _TRUE_VALUES:
                    value = "1"
                elif raw in _FALSE_VALUES:
                    value = "0"
            self.conn.execute(
                "INSERT INTO settings(key, value) VALUES (?, ?) "
                "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
                (key, str(value)),
            )
            self.conn.commit()

    def get_bool(self, key: str, default: bool = False) -> bool:
        value = self.get_setting(key, "1" if default else "0")
        return str(value).strip().lower() in {"1", "true", "yes", "on"}

    def get_int(self, key: str, default: int) -> int:
        try:
            return int(float(self.get_setting(key, str(default))))
        except (TypeError, ValueError):
            return default

    def all_settings(self) -> dict[str, str]:
        with self._lock:
            rows = self.conn.execute("SELECT key, value FROM settings").fetchall()
        return {str(row["key"]): str(row["value"]) for row in rows}

    # ------------------------------------------------------------------ entries
    def add_or_update_entry(
        self,
        text: str,
        translation: str,
        *,
        kind: str = "word",
        phonetic: str = "",
        context: str = "",
        source_app: str = "",
        source_title: str = "",
        now: datetime | None = None,
    ) -> tuple[dict[str, Any], bool, int]:
        """Insert a new entry or record another encounter of an existing one.

        Returns ``(entry, is_new, lookup_count)``.
        """
        text = (text or "").strip()
        translation = (translation or "").strip()
        if not text:
            raise ValueError("entry text cannot be empty")
        now = now or utc_now()
        now_iso = iso(now)
        text_key = _key(text)

        with self._lock:
            row = self.conn.execute(
                "SELECT * FROM entries WHERE text_key = ? COLLATE NOCASE", (text_key,)
            ).fetchone()
            if row is None:
                due = now + timedelta(minutes=10)
                cur = self.conn.execute(
                    """
                    INSERT INTO entries
                        (text, text_key, translation, phonetic, kind, lookup_count,
                         due_at, created_at, updated_at)
                    VALUES (?, ?, ?, ?, ?, 1, ?, ?, ?)
                    """,
                    (text, text_key, translation, phonetic, kind, iso(due), now_iso, now_iso),
                )
                entry_id = int(cur.lastrowid)
                is_new = True
            else:
                entry_id = int(row["id"])
                is_new = False
                # Keep the richer dictionary metadata when a later translation is thinner.
                new_phonetic = phonetic or str(row["phonetic"] or "")
                new_kind = kind or str(row["kind"] or "word")
                self.conn.execute(
                    """
                    UPDATE entries
                       SET translation = COALESCE(NULLIF(?, ''), translation),
                           phonetic = ?, kind = ?, lookup_count = lookup_count + 1,
                           updated_at = ?
                     WHERE id = ?
                    """,
                    (translation, new_phonetic, new_kind, now_iso, entry_id),
                )

            self.conn.execute(
                """
                INSERT INTO occurrences(entry_id, context, source_app, source_title, created_at)
                VALUES (?, ?, ?, ?, ?)
                """,
                (entry_id, context.strip(), source_app, source_title, now_iso),
            )
            self.conn.commit()
            entry = self.conn.execute(
                """
                SELECT e.*,
                       (SELECT COUNT(*) FROM occurrences o WHERE o.entry_id = e.id) AS occurrence_count,
                       (SELECT o.context FROM occurrences o WHERE o.entry_id = e.id
                         ORDER BY o.id DESC LIMIT 1) AS latest_context
                  FROM entries e WHERE e.id = ?
                """,
                (entry_id,),
            ).fetchone()
        return dict(entry), is_new, int(entry["lookup_count"])

    def get_entry(self, entry_id: int) -> dict[str, Any] | None:
        with self._lock:
            row = self.conn.execute(
                """
                SELECT e.*,
                       (SELECT COUNT(*) FROM occurrences o WHERE o.entry_id = e.id) AS occurrence_count,
                       (SELECT o.context FROM occurrences o WHERE o.entry_id = e.id
                         ORDER BY o.id DESC LIMIT 1) AS latest_context,
                       (SELECT o.source_app FROM occurrences o WHERE o.entry_id = e.id
                         ORDER BY o.id DESC LIMIT 1) AS latest_source_app,
                       (SELECT o.source_title FROM occurrences o WHERE o.entry_id = e.id
                         ORDER BY o.id DESC LIMIT 1) AS latest_source_title
                  FROM entries e WHERE e.id = ?
                """,
                (entry_id,),
            ).fetchone()
        return _row_dict(row)

    def list_entries(
        self,
        query: str = "",
        kind: str = "all",
        *,
        limit: int = 400,
        sort: str = "recent",
    ) -> list[dict[str, Any]]:
        where = []
        params: list[Any] = []
        if query.strip():
            where.append("(e.text LIKE ? OR e.translation LIKE ? OR e.notes LIKE ?)")
            needle = f"%{query.strip()}%"
            params.extend([needle, needle, needle])
        if kind and kind != "all":
            where.append("e.kind = ?")
            params.append(kind)
        clause = "WHERE " + " AND ".join(where) if where else ""
        order = {
            "recent": "e.updated_at DESC, e.id DESC",
            "alpha": "e.text COLLATE NOCASE ASC",
            "due": "e.due_at ASC",
            "lookups": "e.lookup_count DESC, e.updated_at DESC",
        }.get(sort, "e.updated_at DESC, e.id DESC")
        with self._lock:
            rows = self.conn.execute(
                f"""
                SELECT e.*,
                       (SELECT COUNT(*) FROM occurrences o WHERE o.entry_id = e.id) AS occurrence_count,
                       (SELECT o.context FROM occurrences o WHERE o.entry_id = e.id
                         ORDER BY o.id DESC LIMIT 1) AS latest_context,
                       (SELECT o.source_app FROM occurrences o WHERE o.entry_id = e.id
                         ORDER BY o.id DESC LIMIT 1) AS latest_source_app,
                       (SELECT o.source_title FROM occurrences o WHERE o.entry_id = e.id
                         ORDER BY o.id DESC LIMIT 1) AS latest_source_title
                  FROM entries e
                  {clause}
                 ORDER BY {order}
                 LIMIT ?
                """,
                (*params, limit),
            ).fetchall()
        return [dict(row) for row in rows]

    def delete_entry(self, entry_id: int) -> None:
        with self._lock:
            self.conn.execute("DELETE FROM entries WHERE id = ?", (entry_id,))
            self.conn.commit()

    def delete_entries(self, entry_ids: Iterable[int]) -> int:
        """Delete several entries in one transaction and return the row count."""
        ids: list[int] = []
        seen: set[int] = set()
        for entry_id in entry_ids:
            try:
                value = int(entry_id)
            except (TypeError, ValueError):
                continue
            if value not in seen:
                seen.add(value)
                ids.append(value)
        if not ids:
            return 0
        total_deleted = 0
        with self._lock:
            for offset in range(0, len(ids), 500):
                chunk = ids[offset : offset + 500]
                placeholders = ",".join("?" for _ in chunk)
                cursor = self.conn.execute(
                    f"DELETE FROM entries WHERE id IN ({placeholders})", chunk
                )
                total_deleted += int(cursor.rowcount or 0)
            self.conn.commit()
        return total_deleted

    def update_entry(
        self, entry_id: int, *, translation: str | None = None, notes: str | None = None, tags: str | None = None
    ) -> None:
        fields: list[str] = []
        params: list[Any] = []
        if translation is not None:
            fields.append("translation = ?")
            params.append(translation.strip())
        if notes is not None:
            fields.append("notes = ?")
            params.append(notes.strip())
        if tags is not None:
            fields.append("tags = ?")
            params.append(tags.strip())
        if not fields:
            return
        fields.append("updated_at = ?")
        params.extend([iso(), entry_id])
        with self._lock:
            self.conn.execute(f"UPDATE entries SET {', '.join(fields)} WHERE id = ?", params)
            self.conn.commit()

    # ------------------------------------------------------------------ review
    def due_entries(self, limit: int = 20, now: datetime | None = None) -> list[dict[str, Any]]:
        now_iso = iso(now or utc_now())
        with self._lock:
            rows = self.conn.execute(
                """
                SELECT e.*,
                       (SELECT o.context FROM occurrences o WHERE o.entry_id = e.id
                         ORDER BY o.id DESC LIMIT 1) AS latest_context
                  FROM entries e
                 WHERE e.due_at <= ?
                 ORDER BY e.due_at ASC, e.id ASC
                 LIMIT ?
                """,
                (now_iso, limit),
            ).fetchall()
        return [dict(row) for row in rows]

    def next_due(self) -> dict[str, Any] | None:
        with self._lock:
            row = self.conn.execute(
                "SELECT * FROM entries ORDER BY due_at ASC LIMIT 1"
            ).fetchone()
        return _row_dict(row)

    def record_review(
        self, entry_id: int, rating: str, now: datetime | None = None
    ) -> dict[str, Any] | None:
        """Apply a light SM-2 style update.

        Ratings: ``know``, ``fuzzy``, ``forgot``.
        """
        if rating not in {"know", "fuzzy", "forgot"}:
            raise ValueError(f"unknown rating: {rating}")
        now = now or utc_now()
        with self._lock:
            row = self.conn.execute("SELECT * FROM entries WHERE id = ?", (entry_id,)).fetchone()
            if row is None:
                return None
            ease = float(row["ease"] or 2.5)
            interval = float(row["interval_days"] or 0)
            lapses = int(row["lapses"] or 0)

            if rating == "know":
                if interval <= 0:
                    interval = 1.0
                elif interval < 1:
                    interval = 1.0
                else:
                    interval = min(180.0, max(1.0, interval * max(1.3, ease)))
                ease = min(3.2, ease + 0.08)
            elif rating == "fuzzy":
                if interval <= 0:
                    interval = 0.25  # 6 hours
                else:
                    interval = min(120.0, max(0.25, interval * 1.15))
                ease = max(1.3, ease - 0.08)
            else:
                interval = 10.0 / 1440.0  # 10 minutes
                ease = max(1.3, ease - 0.22)
                lapses += 1

            due_at = now + timedelta(days=interval)
            self.conn.execute(
                """
                UPDATE entries
                   SET review_count = review_count + 1,
                       lapses = ?,
                       ease = ?,
                       interval_days = ?,
                       due_at = ?,
                       last_reviewed_at = ?,
                       updated_at = ?
                 WHERE id = ?
                """,
                (lapses, ease, interval, iso(due_at), iso(now), iso(now), entry_id),
            )
            self.conn.execute(
                "INSERT INTO review_log(entry_id, rating, reviewed_at) VALUES (?, ?, ?)",
                (entry_id, rating, iso(now)),
            )
            self.conn.commit()
        return self.get_entry(entry_id)

    # ------------------------------------------------------------------ stats
    def stats(self) -> dict[str, int]:
        today = local_midnight_utc_iso()
        now_iso = iso()
        with self._lock:
            total = self.conn.execute("SELECT COUNT(*) FROM entries").fetchone()[0]
            words = self.conn.execute("SELECT COUNT(*) FROM entries WHERE kind = 'word'").fetchone()[0]
            phrases = self.conn.execute("SELECT COUNT(*) FROM entries WHERE kind = 'phrase'").fetchone()[0]
            sentences = self.conn.execute("SELECT COUNT(*) FROM entries WHERE kind = 'sentence'").fetchone()[0]
            due = self.conn.execute(
                "SELECT COUNT(*) FROM entries WHERE due_at <= ?", (now_iso,)
            ).fetchone()[0]
            today_new = self.conn.execute(
                "SELECT COUNT(*) FROM entries WHERE created_at >= ?", (today,)
            ).fetchone()[0]
            today_reviews = self.conn.execute(
                "SELECT COUNT(*) FROM review_log WHERE reviewed_at >= ?", (today,)
            ).fetchone()[0]
            total_reviews = self.conn.execute("SELECT COUNT(*) FROM review_log").fetchone()[0]
            seen = self.conn.execute("SELECT COALESCE(SUM(lookup_count), 0) FROM entries").fetchone()[0]
        return {
            "total": int(total),
            "words": int(words),
            "phrases": int(phrases),
            "sentences": int(sentences),
            "due": int(due),
            "today_new": int(today_new),
            "today_reviews": int(today_reviews),
            "total_reviews": int(total_reviews),
            "seen": int(seen),
        }

    def review_activity(self, days: int = 7) -> list[tuple[str, int]]:
        """Return review counts for the last N local days."""
        today = datetime.now().astimezone().replace(hour=0, minute=0, second=0, microsecond=0)
        start = today - timedelta(days=days - 1)
        bins = {start.date() + timedelta(days=i): 0 for i in range(days)}
        with self._lock:
            rows = self.conn.execute(
                "SELECT reviewed_at FROM review_log WHERE reviewed_at >= ?",
                (start.astimezone(timezone.utc).isoformat(timespec="seconds"),),
            ).fetchall()
        for row in rows:
            dt = parse_iso(str(row["reviewed_at"]))
            if dt:
                key = dt.astimezone().date()
                if key in bins:
                    bins[key] += 1
        return [(d.strftime("%m/%d"), count) for d, count in bins.items()]

    # ------------------------------------------------------------------ export
    def export_csv(self, path: str | Path) -> int:
        rows = self.list_entries(limit=100000, sort="recent")
        with open(path, "w", encoding="utf-8-sig", newline="") as handle:
            writer = csv.writer(handle)
            writer.writerow(
                ["原文", "翻译", "类型", "音标", "语境", "来源", "遇见次数", "复习次数", "创建时间"]
            )
            for row in rows:
                writer.writerow(
                    [
                        row["text"],
                        row["translation"],
                        {"word": "单词", "phrase": "短语", "sentence": "句子"}.get(row["kind"], row["kind"]),
                        row.get("phonetic", ""),
                        row.get("latest_context", ""),
                        row.get("latest_source_app", ""),
                        row["lookup_count"],
                        row["review_count"],
                        row["created_at"][:10],
                    ]
                )
        return len(rows)

    def export_markdown(self, path: str | Path) -> int:
        rows = self.list_entries(limit=100000, sort="recent")
        lines = ["# 拾词 · 生词本", "", f"导出时间：{datetime.now().strftime('%Y-%m-%d %H:%M')}", ""]
        current_kind = None
        labels = {"word": "单词", "phrase": "短语", "sentence": "句子"}
        for row in sorted(rows, key=lambda r: (r["kind"], r["text"].lower())):
            if row["kind"] != current_kind:
                current_kind = row["kind"]
                lines.extend([f"## {labels.get(current_kind, current_kind)}", ""])
            phonetic = f" /{row['phonetic']}/" if row.get("phonetic") else ""
            lines.append(f"- **{row['text']}**{phonetic} — {row['translation']}")
            if row.get("latest_context"):
                context = " ".join(str(row["latest_context"]).split())
                lines.append(f"  > {context}")
        Path(path).write_text("\n".join(lines) + "\n", encoding="utf-8")
        return len(rows)

    def clear(self) -> None:
        """Remove all vocabulary entries (settings are preserved)."""
        with self._lock:
            self.conn.execute("DELETE FROM review_log")
            self.conn.execute("DELETE FROM occurrences")
            self.conn.execute("DELETE FROM entries")
            self.conn.commit()
