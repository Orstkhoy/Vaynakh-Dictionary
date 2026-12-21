"""SQLite storage, schema migration, FTS5 trigram indexing, and dictionary queries."""

from __future__ import annotations

import hashlib
import random
import sqlite3
import threading
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterator

from vaynakh.config import VALID_LANGUAGES, Settings
from vaynakh.dataset import (
    clean_word,
    download_default_dataset,
    find_words_file,
    load_words_from_json,
)
from vaynakh.transliteration import (
    clean_text,
    make_latin_ascii_fallback,
    norm,
    norm_latin,
)

_RELOAD_LOCK = threading.Lock()
_WAL_INITIALIZED_PATHS: set[Path] = set()
_WAL_LOCK = threading.Lock()


def utc_now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def escape_like(value: str) -> str:
    """Escape SQL LIKE wildcards so %, _, and \\ match literally with ESCAPE '\\'."""
    return value.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def fts_phrase(value: str) -> str:
    """Safely quote a literal substring for an FTS5 trigram MATCH expression."""
    return '"' + value.replace('"', '""') + '"'


def _build_fts_match(columns: tuple[str, ...], terms: tuple[str, ...]) -> str:
    """Build a safe FTS5 trigram OR expression across (column, term) pairs.

    Returns an empty string if any required term is shorter than 3 characters
    (trigram minimum), signalling the caller to fall back to escaped LIKE.
    """
    if not terms or any(len(term) < 3 for term in terms):
        return ""
    clauses: list[str] = []
    seen: set[tuple[str, str]] = set()
    for col, term in zip(columns, terms):
        pair = (col, term)
        if pair in seen:
            continue
        seen.add(pair)
        clauses.append(f"{col}:{fts_phrase(term)}")
    return " OR ".join(clauses)


def _fts_available(conn: sqlite3.Connection) -> bool:
    row = conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'dictionary_fts'"
    ).fetchone()
    return row is not None


class DictionaryRepository:
    """Encapsulates all SQLite access for the Vaynakh Dictionary."""

    def __init__(self, database_path: Path) -> None:
        self.database_path = Path(database_path)

    @contextmanager
    def connect(self) -> Iterator[sqlite3.Connection]:
        conn = sqlite3.connect(self.database_path, timeout=10.0)
        conn.row_factory = sqlite3.Row
        try:
            conn.execute("PRAGMA busy_timeout = 5000")
            resolved = self.database_path.resolve()
            if resolved not in _WAL_INITIALIZED_PATHS:
                with _WAL_LOCK:
                    if resolved not in _WAL_INITIALIZED_PATHS:
                        conn.execute("PRAGMA journal_mode = WAL")
                        conn.execute("PRAGMA synchronous = NORMAL")
                        _WAL_INITIALIZED_PATHS.add(resolved)
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    def create_schema(self, conn: sqlite3.Connection) -> None:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS dictionary (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                chechen_word TEXT NOT NULL,
                chechen_latin TEXT DEFAULT '',
                english_translation TEXT DEFAULT '',
                russian_translation TEXT DEFAULT '',
                russian_latin TEXT DEFAULT '',
                part_of_speech TEXT DEFAULT '',
                pronunciation TEXT DEFAULT '',
                example_chechen TEXT DEFAULT '',
                example_chechen_latin TEXT DEFAULT '',
                example_english TEXT DEFAULT '',
                category TEXT DEFAULT 'imported',

                chechen_norm TEXT DEFAULT '',
                chechen_latin_norm TEXT DEFAULT '',
                chechen_latin_ascii TEXT DEFAULT '',
                english_norm TEXT DEFAULT '',
                russian_norm TEXT DEFAULT '',
                russian_latin_norm TEXT DEFAULT '',
                russian_latin_ascii TEXT DEFAULT '',

                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            )
            """
        )

        self._migrate_columns(conn)

        conn.execute("CREATE INDEX IF NOT EXISTS idx_chechen_norm ON dictionary(chechen_norm)")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_chechen_latin_norm ON dictionary(chechen_latin_norm)")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_chechen_latin_ascii ON dictionary(chechen_latin_ascii)")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_english_norm ON dictionary(english_norm)")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_russian_norm ON dictionary(russian_norm)")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_russian_latin_norm ON dictionary(russian_latin_norm)")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_russian_latin_ascii ON dictionary(russian_latin_ascii)")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_category_nocase ON dictionary(category COLLATE NOCASE)")

        self._ensure_fts_table(conn)

    def _migrate_columns(self, conn: sqlite3.Connection) -> None:
        columns = {
            row["name"] for row in conn.execute("PRAGMA table_info(dictionary)").fetchall()
        }
        required_columns = {
            "chechen_latin": "TEXT DEFAULT ''",
            "russian_latin": "TEXT DEFAULT ''",
            "example_chechen_latin": "TEXT DEFAULT ''",
            "chechen_latin_norm": "TEXT DEFAULT ''",
            "chechen_latin_ascii": "TEXT DEFAULT ''",
            "russian_latin_norm": "TEXT DEFAULT ''",
            "russian_latin_ascii": "TEXT DEFAULT ''",
        }
        for column, sql_type in required_columns.items():
            if column not in columns:
                print(f"Adding missing DB column: {column}")
                conn.execute(f"ALTER TABLE dictionary ADD COLUMN {column} {sql_type}")

    def _ensure_fts_table(self, conn: sqlite3.Connection) -> None:
        conn.execute(
            """
            CREATE VIRTUAL TABLE IF NOT EXISTS dictionary_fts USING fts5(
                chechen_norm,
                chechen_latin_norm,
                chechen_latin_ascii,
                english_norm,
                russian_norm,
                russian_latin_norm,
                russian_latin_ascii,
                content='dictionary',
                content_rowid='id',
                tokenize='trigram'
            )
            """
        )

    def rebuild_fts(self, conn: sqlite3.Connection) -> None:
        self._ensure_fts_table(conn)
        conn.execute("INSERT INTO dictionary_fts(dictionary_fts) VALUES('rebuild')")

    def has_words(self, conn: sqlite3.Connection) -> bool:
        return conn.execute("SELECT 1 FROM dictionary LIMIT 1").fetchone() is not None

    def insert_words_bulk(self, conn: sqlite3.Connection, words: list[dict[str, str]]) -> int:
        now = utc_now()
        inserted = 0
        seen: set[tuple[str, str, str]] = set()
        batch: list[tuple[str, ...]] = []

        insert_sql = """
            INSERT INTO dictionary (
                chechen_word,
                chechen_latin,
                english_translation,
                russian_translation,
                russian_latin,
                part_of_speech,
                pronunciation,
                example_chechen,
                example_chechen_latin,
                example_english,
                category,
                chechen_norm,
                chechen_latin_norm,
                chechen_latin_ascii,
                english_norm,
                russian_norm,
                russian_latin_norm,
                russian_latin_ascii,
                created_at,
                updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """

        for word in words:
            chechen_n = norm(word["chechen_word"])
            russian_n = norm(word["russian_translation"])
            english_n = norm(word["english_translation"])
            key = (chechen_n, russian_n, english_n)
            if key in seen:
                continue
            seen.add(key)

            chechen_lat_n = norm_latin(word["chechen_latin"])
            russian_lat_n = norm_latin(word["russian_latin"])

            batch.append(
                (
                    word["chechen_word"],
                    word["chechen_latin"],
                    word["english_translation"],
                    word["russian_translation"],
                    word["russian_latin"],
                    word["part_of_speech"],
                    word["pronunciation"],
                    word["example_chechen"],
                    word["example_chechen_latin"],
                    word["example_english"],
                    word["category"],
                    chechen_n,
                    chechen_lat_n,
                    make_latin_ascii_fallback(word["chechen_latin"]),
                    english_n,
                    russian_n,
                    russian_lat_n,
                    make_latin_ascii_fallback(word["russian_latin"]),
                    now,
                    now,
                )
            )

            if len(batch) >= 5000:
                conn.executemany(insert_sql, batch)
                inserted += len(batch)
                print(f"Imported {inserted} words ...")
                batch.clear()

        if batch:
            conn.executemany(insert_sql, batch)
            inserted += len(batch)

        self.rebuild_fts(conn)
        return inserted

    def backfill_columns(self, conn: sqlite3.Connection) -> int:
        """Backfill Latin & split ASCII columns on legacy databases upgraded in-place."""
        rows = conn.execute(
            """
            SELECT id,
                   chechen_word,
                   chechen_latin,
                   english_translation,
                   russian_translation,
                   russian_latin,
                   part_of_speech,
                   pronunciation,
                   example_chechen,
                   example_chechen_latin,
                   example_english,
                   category
            FROM dictionary
            WHERE chechen_latin = ''
               OR chechen_latin_norm = ''
               OR chechen_latin_ascii = ''
               OR (russian_translation != '' AND (russian_latin = '' OR russian_latin_norm = '' OR russian_latin_ascii = ''))
            """
        ).fetchall()

        if not rows:
            return 0

        print(f"Backfilling normalized Latin/ASCII columns for {len(rows)} rows ...")
        updated = 0
        batch: list[tuple[Any, ...]] = []
        now = utc_now()

        update_sql = """
            UPDATE dictionary
            SET chechen_latin = ?,
                russian_latin = ?,
                example_chechen_latin = ?,
                chechen_latin_norm = ?,
                chechen_latin_ascii = ?,
                russian_latin_norm = ?,
                russian_latin_ascii = ?,
                updated_at = ?
            WHERE id = ?
        """

        for row in rows:
            word = clean_word(
                {
                    "chechen_word": row["chechen_word"],
                    "chechen_latin": row["chechen_latin"],
                    "english_translation": row["english_translation"],
                    "russian_translation": row["russian_translation"],
                    "russian_latin": row["russian_latin"],
                    "part_of_speech": row["part_of_speech"],
                    "pronunciation": row["pronunciation"],
                    "example_chechen": row["example_chechen"],
                    "example_chechen_latin": row["example_chechen_latin"],
                    "example_english": row["example_english"],
                    "category": row["category"] or "imported",
                }
            )
            batch.append(
                (
                    word["chechen_latin"],
                    word["russian_latin"],
                    word["example_chechen_latin"],
                    norm_latin(word["chechen_latin"]),
                    make_latin_ascii_fallback(word["chechen_latin"]),
                    norm_latin(word["russian_latin"]),
                    make_latin_ascii_fallback(word["russian_latin"]),
                    now,
                    row["id"],
                )
            )
            if len(batch) >= 5000:
                conn.executemany(update_sql, batch)
                updated += len(batch)
                print(f"Backfilled {updated} rows ...")
                batch.clear()

        if batch:
            conn.executemany(update_sql, batch)
            updated += len(batch)

        return updated

    def fts_needs_rebuild(self, conn: sqlite3.Connection) -> bool:
        if not _fts_available(conn):
            return True
        dict_has_rows = self.has_words(conn)
        if not dict_has_rows:
            return False
        # Check whether the FTS index actually has indexed tokens.
        fts_has_rows = conn.execute("SELECT 1 FROM dictionary_fts_docsize LIMIT 1").fetchone()
        return fts_has_rows is None

    def init_db(self, settings: Settings) -> None:
        with self.connect() as conn:
            self.create_schema(conn)

            if self.has_words(conn):
                count = conn.execute("SELECT COUNT(*) FROM dictionary").fetchone()[0]
                print(f"Database already has {count} words")
                updated = self.backfill_columns(conn)
                if updated or self.fts_needs_rebuild(conn):
                    print("Building FTS5 search index ...")
                    self.rebuild_fts(conn)
                    print("FTS5 search index ready")
                return

            words_file = find_words_file(settings) or download_default_dataset(settings)
            if not words_file:
                print("No words_latin.json(.gz), words.json, or words_translated.json found.")
                print("Put your JSON file next to app.py (or set WORDS_DOWNLOAD_URL), then restart.")
                return

            words = load_words_from_json(words_file)
            inserted = self.insert_words_bulk(conn, words)
            print(f"Imported {inserted} words into {self.database_path.name}")

    def reload_from_dataset(self, settings: Settings) -> int:
        if not _RELOAD_LOCK.acquire(blocking=False):
            raise BlockingIOError("A dataset reload is already in progress")
        try:
            words_file = find_words_file(settings) or download_default_dataset(settings)
            if not words_file:
                raise FileNotFoundError(
                    "No words_latin.json(.gz), words.json, or words_translated.json found"
                )
            words = load_words_from_json(words_file)
            with self.connect() as conn:
                self.create_schema(conn)
                conn.execute("DELETE FROM dictionary")
                conn.execute("INSERT INTO dictionary_fts(dictionary_fts) VALUES('delete-all')")
                inserted = self.insert_words_bulk(conn, words)
            return inserted
        finally:
            _RELOAD_LOCK.release()

    @staticmethod
    def row_to_word(row: sqlite3.Row) -> dict[str, Any]:
        return {
            "id": row["id"],
            "chechen_word": row["chechen_word"],
            "chechen_latin": row["chechen_latin"] or "",
            "english_translation": row["english_translation"] or "",
            "russian_translation": row["russian_translation"] or "",
            "russian_latin": row["russian_latin"] or "",
            "part_of_speech": row["part_of_speech"] or "",
            "pronunciation": row["pronunciation"] or "",
            "example_chechen": row["example_chechen"] or "",
            "example_chechen_latin": row["example_chechen_latin"] or "",
            "example_english": row["example_english"] or "",
            "category": row["category"] or "imported",
            "created_at": row["created_at"],
            "updated_at": row["updated_at"],
        }

    # ------------------------------------------------------------------
    # Query methods
    # ------------------------------------------------------------------

    def count_words(self) -> int:
        with self.connect() as conn:
            return int(conn.execute("SELECT COUNT(*) FROM dictionary").fetchone()[0])

    def list_categories(self) -> dict[str, int]:
        with self.connect() as conn:
            rows = conn.execute(
                """
                SELECT category, COUNT(*) AS count
                FROM dictionary
                WHERE category != ''
                GROUP BY category
                ORDER BY count DESC, category COLLATE NOCASE
                """
            ).fetchall()
        return {row["category"]: int(row["count"]) for row in rows}

    def words_by_category(self, category_name: str, limit: int, offset: int) -> dict[str, Any]:
        cat = clean_text(category_name)
        with self.connect() as conn:
            total = int(
                conn.execute(
                    "SELECT COUNT(*) FROM dictionary WHERE category = ? COLLATE NOCASE",
                    (cat,),
                ).fetchone()[0]
            )
            rows = conn.execute(
                """
                SELECT *
                FROM dictionary
                WHERE category = ? COLLATE NOCASE
                ORDER BY chechen_latin COLLATE NOCASE, id
                LIMIT ? OFFSET ?
                """,
                (cat, limit, offset),
            ).fetchall()

        words = [self.row_to_word(row) for row in rows]
        return {
            "category": cat,
            "count": total,
            "limit": limit,
            "offset": offset,
            "has_more": offset + len(words) < total,
            "words": words,
        }

    def get_stats(self) -> dict[str, Any]:
        with self.connect() as conn:
            total = int(conn.execute("SELECT COUNT(*) FROM dictionary").fetchone()[0])
            latin_count = int(
                conn.execute("SELECT COUNT(*) FROM dictionary WHERE chechen_latin != ''").fetchone()[0]
            )
            total_categories = int(
                conn.execute(
                    "SELECT COUNT(DISTINCT category) FROM dictionary WHERE category != ''"
                ).fetchone()[0]
            )
            categories = conn.execute(
                """
                SELECT category, COUNT(*) AS count
                FROM dictionary
                GROUP BY category
                ORDER BY count DESC
                LIMIT 30
                """
            ).fetchall()

        return {
            "total_words": total,
            "words_with_chechen_latin": latin_count,
            "total_categories": total_categories,
            "top_categories": {row["category"]: int(row["count"]) for row in categories},
            "time": utc_now(),
        }

    def get_word(self, word_id: int) -> dict[str, Any] | None:
        with self.connect() as conn:
            row = conn.execute("SELECT * FROM dictionary WHERE id = ?", (word_id,)).fetchone()
        return self.row_to_word(row) if row else None

    def _pick_by_id_seed(self, conn: sqlite3.Connection, seed_value: int) -> sqlite3.Row | None:
        bounds = conn.execute("SELECT MIN(id), MAX(id) FROM dictionary").fetchone()
        if not bounds or bounds[0] is None or bounds[1] is None:
            return None
        min_id, max_id = int(bounds[0]), int(bounds[1])
        span = max_id - min_id + 1
        target_id = min_id + (seed_value % span)
        row = conn.execute(
            "SELECT * FROM dictionary WHERE id >= ? ORDER BY id LIMIT 1",
            (target_id,),
        ).fetchone()
        if row is None:
            row = conn.execute("SELECT * FROM dictionary ORDER BY id LIMIT 1").fetchone()
        return row

    def get_word_of_day(self) -> dict[str, Any] | None:
        day_key = datetime.now(timezone.utc).strftime("%Y-%m-%d")
        digest = int(hashlib.sha256(day_key.encode("utf-8")).hexdigest(), 16)
        with self.connect() as conn:
            row = self._pick_by_id_seed(conn, digest)
        if not row:
            return None
        word = self.row_to_word(row)
        word["date"] = day_key
        return word

    def get_random_word(self) -> dict[str, Any] | None:
        with self.connect() as conn:
            bounds = conn.execute("SELECT MIN(id), MAX(id) FROM dictionary").fetchone()
            if not bounds or bounds[0] is None or bounds[1] is None:
                return None
            min_id, max_id = int(bounds[0]), int(bounds[1])
            target_id = random.randint(min_id, max_id)
            row = conn.execute(
                "SELECT * FROM dictionary WHERE id >= ? ORDER BY id LIMIT 1",
                (target_id,),
            ).fetchone()
        return self.row_to_word(row) if row else None

    def search(
        self,
        query: str,
        language: str = "all",
        limit: int = 20,
        offset: int = 0,
    ) -> dict[str, Any]:
        cleaned = clean_text(query)
        lang = norm(language) or "all"
        if lang not in VALID_LANGUAGES:
            raise ValueError(f"Invalid lang: {lang}")

        q = norm(cleaned)
        q_latin = norm_latin(cleaned)
        q_ascii = make_latin_ascii_fallback(cleaned)

        q_esc = escape_like(q)
        q_lat_esc = escape_like(q_latin)
        q_asc_esc = escape_like(q_ascii)

        like = f"%{q_esc}%"
        latin_like = f"%{q_lat_esc}%"
        ascii_like = f"%{q_asc_esc}%"

        prefix = f"{q_esc}%"
        latin_prefix = f"{q_lat_esc}%"
        ascii_prefix = f"{q_asc_esc}%"

        # Build column-scoped WHERE, FTS5 MATCH (for >=3 chars), and ranking ORDER BY.
        if lang == "chechen":
            fts_match = _build_fts_match(("chechen_norm",), (q,))
            like_where = "d.chechen_norm LIKE ? ESCAPE '\\'"
            like_params = [like]
            order_sql = (
                "CASE WHEN d.chechen_norm = ? THEN 0 "
                "WHEN d.chechen_norm LIKE ? ESCAPE '\\' THEN 1 ELSE 2 END"
            )
            order_params = [q, prefix]

        elif lang == "chechen_latin":
            fts_match = _build_fts_match(
                ("chechen_latin_norm", "chechen_latin_ascii"),
                (q_latin, q_ascii),
            )
            like_where = "(d.chechen_latin_norm LIKE ? ESCAPE '\\' OR d.chechen_latin_ascii LIKE ? ESCAPE '\\')"
            like_params = [latin_like, ascii_like]
            order_sql = """
                CASE
                    WHEN d.chechen_latin_norm = ? THEN 0
                    WHEN d.chechen_latin_ascii = ? THEN 1
                    WHEN d.chechen_latin_norm LIKE ? ESCAPE '\\' THEN 2
                    WHEN d.chechen_latin_ascii LIKE ? ESCAPE '\\' THEN 3
                    ELSE 4
                END
            """
            order_params = [q_latin, q_ascii, latin_prefix, ascii_prefix]

        elif lang == "latin":
            fts_match = _build_fts_match(
                ("chechen_latin_norm", "chechen_latin_ascii", "russian_latin_norm", "russian_latin_ascii"),
                (q_latin, q_ascii, q_latin, q_ascii),
            )
            like_where = (
                "(d.chechen_latin_norm LIKE ? ESCAPE '\\' "
                "OR d.chechen_latin_ascii LIKE ? ESCAPE '\\' "
                "OR d.russian_latin_norm LIKE ? ESCAPE '\\' "
                "OR d.russian_latin_ascii LIKE ? ESCAPE '\\')"
            )
            like_params = [latin_like, ascii_like, latin_like, ascii_like]
            order_sql = """
                CASE
                    WHEN d.chechen_latin_norm = ? THEN 0
                    WHEN d.chechen_latin_ascii = ? THEN 1
                    WHEN d.russian_latin_norm = ? THEN 2
                    WHEN d.russian_latin_ascii = ? THEN 3
                    WHEN d.chechen_latin_norm LIKE ? ESCAPE '\\' THEN 4
                    WHEN d.chechen_latin_ascii LIKE ? ESCAPE '\\' THEN 5
                    WHEN d.russian_latin_norm LIKE ? ESCAPE '\\' THEN 6
                    WHEN d.russian_latin_ascii LIKE ? ESCAPE '\\' THEN 7
                    ELSE 8
                END
            """
            order_params = [
                q_latin, q_ascii, q_latin, q_ascii,
                latin_prefix, ascii_prefix, latin_prefix, ascii_prefix,
            ]

        elif lang == "english":
            fts_match = _build_fts_match(("english_norm",), (q,))
            like_where = "d.english_norm LIKE ? ESCAPE '\\'"
            like_params = [like]
            order_sql = (
                "CASE WHEN d.english_norm = ? THEN 0 "
                "WHEN d.english_norm LIKE ? ESCAPE '\\' THEN 1 ELSE 2 END"
            )
            order_params = [q, prefix]

        elif lang == "russian":
            fts_match = _build_fts_match(("russian_norm",), (q,))
            like_where = "d.russian_norm LIKE ? ESCAPE '\\'"
            like_params = [like]
            order_sql = (
                "CASE WHEN d.russian_norm = ? THEN 0 "
                "WHEN d.russian_norm LIKE ? ESCAPE '\\' THEN 1 ELSE 2 END"
            )
            order_params = [q, prefix]

        elif lang == "russian_latin":
            fts_match = _build_fts_match(
                ("russian_latin_norm", "russian_latin_ascii"),
                (q_latin, q_ascii),
            )
            like_where = "(d.russian_latin_norm LIKE ? ESCAPE '\\' OR d.russian_latin_ascii LIKE ? ESCAPE '\\')"
            like_params = [latin_like, ascii_like]
            order_sql = """
                CASE
                    WHEN d.russian_latin_norm = ? THEN 0
                    WHEN d.russian_latin_ascii = ? THEN 1
                    WHEN d.russian_latin_norm LIKE ? ESCAPE '\\' THEN 2
                    WHEN d.russian_latin_ascii LIKE ? ESCAPE '\\' THEN 3
                    ELSE 4
                END
            """
            order_params = [q_latin, q_ascii, latin_prefix, ascii_prefix]

        else:  # all
            fts_match = _build_fts_match(
                (
                    "chechen_norm",
                    "chechen_latin_norm",
                    "chechen_latin_ascii",
                    "english_norm",
                    "russian_norm",
                    "russian_latin_norm",
                    "russian_latin_ascii",
                ),
                (q, q_latin, q_ascii, q, q, q_latin, q_ascii),
            )
            like_where = (
                "(d.chechen_norm LIKE ? ESCAPE '\\' "
                "OR d.chechen_latin_norm LIKE ? ESCAPE '\\' "
                "OR d.chechen_latin_ascii LIKE ? ESCAPE '\\' "
                "OR d.english_norm LIKE ? ESCAPE '\\' "
                "OR d.russian_norm LIKE ? ESCAPE '\\' "
                "OR d.russian_latin_norm LIKE ? ESCAPE '\\' "
                "OR d.russian_latin_ascii LIKE ? ESCAPE '\\')"
            )
            like_params = [like, latin_like, ascii_like, like, like, latin_like, ascii_like]
            order_sql = """
                CASE
                    WHEN d.chechen_norm = ? THEN 0
                    WHEN d.chechen_latin_norm = ? THEN 1
                    WHEN d.english_norm = ? THEN 2
                    WHEN d.russian_norm = ? THEN 3
                    WHEN d.russian_latin_norm = ? THEN 4
                    WHEN d.chechen_latin_ascii = ? THEN 5
                    WHEN d.russian_latin_ascii = ? THEN 6
                    WHEN d.chechen_norm LIKE ? ESCAPE '\\' THEN 7
                    WHEN d.chechen_latin_norm LIKE ? ESCAPE '\\' THEN 8
                    WHEN d.english_norm LIKE ? ESCAPE '\\' THEN 9
                    WHEN d.russian_norm LIKE ? ESCAPE '\\' THEN 10
                    WHEN d.russian_latin_norm LIKE ? ESCAPE '\\' THEN 11
                    WHEN d.chechen_latin_ascii LIKE ? ESCAPE '\\' THEN 12
                    WHEN d.russian_latin_ascii LIKE ? ESCAPE '\\' THEN 13
                    ELSE 99
                END
            """
            order_params = [
                q, q_latin, q, q, q_latin, q_ascii, q_ascii,
                prefix, latin_prefix, prefix, prefix, latin_prefix, ascii_prefix, ascii_prefix,
            ]

        with self.connect() as conn:
            use_fts = bool(fts_match) and _fts_available(conn)
            if use_fts:
                total = int(
                    conn.execute(
                        "SELECT COUNT(*) FROM dictionary_fts WHERE dictionary_fts MATCH ?",
                        (fts_match,),
                    ).fetchone()[0]
                )
                rows = conn.execute(
                    f"""
                    SELECT d.*
                    FROM dictionary_fts f
                    JOIN dictionary d ON d.id = f.rowid
                    WHERE dictionary_fts MATCH ?
                    ORDER BY {order_sql}, d.chechen_word COLLATE NOCASE
                    LIMIT ? OFFSET ?
                    """,
                    [fts_match] + order_params + [limit, offset],
                ).fetchall()
            else:
                total = int(
                    conn.execute(
                        f"SELECT COUNT(*) FROM dictionary d WHERE {like_where}",
                        like_params,
                    ).fetchone()[0]
                )
                rows = conn.execute(
                    f"""
                    SELECT d.*
                    FROM dictionary d
                    WHERE {like_where}
                    ORDER BY {order_sql}, d.chechen_word COLLATE NOCASE
                    LIMIT ? OFFSET ?
                    """,
                    like_params + order_params + [limit, offset],
                ).fetchall()

        results = [self.row_to_word(row) for row in rows]
        return {
            "query": cleaned,
            "language": lang,
            "count": len(results),
            "total": total,
            "limit": limit,
            "offset": offset,
            "has_more": offset + len(results) < total,
            "results": results,
        }
