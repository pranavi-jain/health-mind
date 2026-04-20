"""
database.py — SQLite connection, schema init, and CRUD helpers.
All data stays local; this module never opens a network connection.
"""

import sqlite3
import os
from pathlib import Path
from contextlib import contextmanager

DB_PATH = Path(__file__).parent.parent / "db" / "healthmind.db"
SCHEMA_PATH = Path(__file__).parent.parent / "db" / "schema.sql"


def get_db_path() -> Path:
    """Return the absolute path to the SQLite database file."""
    return DB_PATH


@contextmanager
def get_connection():
    """Context manager that yields a sqlite3 connection and auto-commits/closes."""
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(DB_PATH))
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL;")
    conn.execute("PRAGMA foreign_keys=ON;")
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def init_db() -> None:
    """Run schema.sql to create tables if they don't already exist, then migrate."""
    if not SCHEMA_PATH.exists():
        raise FileNotFoundError(f"Schema file not found: {SCHEMA_PATH}")
    schema = SCHEMA_PATH.read_text()
    with get_connection() as conn:
        conn.executescript(schema)
        _migrate_biomarkers(conn)
        _migrate_user_profile(conn)


def _migrate_user_profile(conn: sqlite3.Connection) -> None:
    """Add new contextual columns to an older user_profile table."""
    cols = {r["name"] for r in conn.execute("PRAGMA table_info(user_profile)").fetchall()}
    for col, col_type in [
        ("gender", "TEXT"),
        ("city", "TEXT"),
        ("country", "TEXT"),
        ("known_allergies", "TEXT"),
        ("local_market_access", "TEXT"),
        ("climate_zone", "TEXT"),
    ]:
        if col not in cols:
            conn.execute(f"ALTER TABLE user_profile ADD COLUMN {col} {col_type}")


def _migrate_biomarkers(conn: sqlite3.Connection) -> None:
    """Add status/source_file/created_at columns to an older biomarkers table."""
    cols = {r["name"] for r in conn.execute("PRAGMA table_info(biomarkers)").fetchall()}
    if "status" not in cols:
        conn.execute("ALTER TABLE biomarkers ADD COLUMN status TEXT")
    if "source_file" not in cols:
        conn.execute("ALTER TABLE biomarkers ADD COLUMN source_file TEXT")
    if "created_at" not in cols:
        conn.execute("ALTER TABLE biomarkers ADD COLUMN created_at TEXT")
        conn.execute("UPDATE biomarkers SET created_at = datetime('now') WHERE created_at IS NULL")


# ---------------------------------------------------------------------------
# Workouts
# ---------------------------------------------------------------------------

def insert_workouts(rows: list[dict]) -> int:
    """
    Bulk-insert workout rows, ignoring duplicates on (date, exercise_name, set_number).
    Returns the number of rows actually inserted.
    """
    if not rows:
        return 0
    sql = """
        INSERT OR IGNORE INTO workouts
            (date, source, exercise_name, set_number, weight_kg, reps, duration_mins, notes)
        VALUES
            (:date, :source, :exercise_name, :set_number, :weight_kg, :reps, :duration_mins, :notes)
    """
    with get_connection() as conn:
        cursor = conn.executemany(sql, rows)
        return cursor.rowcount


def get_workouts(days: int = 14) -> list[dict]:
    """Return workout rows for the last *days* days as plain dicts."""
    sql = """
        SELECT * FROM workouts
        WHERE date >= date('now', :offset)
        ORDER BY date DESC, exercise_name, set_number
    """
    with get_connection() as conn:
        rows = conn.execute(sql, {"offset": f"-{days} days"}).fetchall()
    return [dict(r) for r in rows]


def get_last_import_date(source: str) -> str | None:
    """Return the most recent date for a given source ('hevy' or 'samsung')."""
    sql = "SELECT MAX(date) as last_date FROM workouts WHERE source = ?"
    with get_connection() as conn:
        row = conn.execute(sql, (source,)).fetchone()
    if row and row["last_date"]:
        return row["last_date"]
    # also check health_metrics
    sql2 = "SELECT MAX(date) as last_date FROM health_metrics WHERE source = ?"
    with get_connection() as conn:
        row2 = conn.execute(sql2, (source,)).fetchone()
    return row2["last_date"] if row2 else None


# ---------------------------------------------------------------------------
# Health Metrics
# ---------------------------------------------------------------------------

def insert_metrics(rows: list[dict]) -> int:
    """
    Bulk-insert health metric rows, ignoring duplicates on (date, source, metric_type).
    Returns the number of rows actually inserted.
    """
    if not rows:
        return 0
    sql = """
        INSERT OR IGNORE INTO health_metrics
            (date, source, metric_type, value, unit)
        VALUES
            (:date, :source, :metric_type, :value, :unit)
    """
    with get_connection() as conn:
        cursor = conn.executemany(sql, rows)
        return cursor.rowcount


def get_metrics(days: int = 14, metric_type: str | None = None) -> list[dict]:
    """Return health metric rows for the last *days* days."""
    params: list = [f"-{days} days"]
    sql = "SELECT * FROM health_metrics WHERE date >= date('now', ?)"
    if metric_type:
        sql += " AND metric_type = ?"
        params.append(metric_type)
    sql += " ORDER BY date DESC"
    with get_connection() as conn:
        rows = conn.execute(sql, params).fetchall()
    return [dict(r) for r in rows]


# ---------------------------------------------------------------------------
# User Profile
# ---------------------------------------------------------------------------

_PROFILE_FIELDS = [
    "name", "age", "gender", "weight_kg", "height_cm",
    "city", "country", "goals", "preferences",
    "known_allergies", "local_market_access", "climate_zone",
]


def save_profile(profile: dict) -> None:
    """Upsert the user profile (there is only ever one row)."""
    row = {k: profile.get(k) for k in _PROFILE_FIELDS}
    set_clause = ", ".join(f"{f}=:{f}" for f in _PROFILE_FIELDS)
    cols = ", ".join(_PROFILE_FIELDS)
    placeholders = ", ".join(f":{f}" for f in _PROFILE_FIELDS)
    with get_connection() as conn:
        existing = conn.execute("SELECT id FROM user_profile LIMIT 1").fetchone()
        if existing:
            conn.execute(
                f"UPDATE user_profile SET {set_clause}, updated_at=datetime('now') WHERE id=:id",
                {**row, "id": existing["id"]},
            )
        else:
            conn.execute(
                f"INSERT INTO user_profile ({cols}) VALUES ({placeholders})",
                row,
            )


def get_profile() -> dict | None:
    """Return the user profile as a dict, or None if not set."""
    with get_connection() as conn:
        row = conn.execute("SELECT * FROM user_profile LIMIT 1").fetchone()
    return dict(row) if row else None


# ---------------------------------------------------------------------------
# Chat History
# ---------------------------------------------------------------------------

def save_message(role: str, content: str) -> None:
    """Persist a single chat message to the database."""
    sql = "INSERT INTO chat_history (role, content) VALUES (?, ?)"
    with get_connection() as conn:
        conn.execute(sql, (role, content))


# ---------------------------------------------------------------------------
# Biomarkers
# ---------------------------------------------------------------------------

def _compute_status(value, ref_low, ref_high) -> str:
    """Return 'below_range', 'above_range', or 'normal' based on reference bounds."""
    if value is None:
        return "normal"
    if ref_low is not None and value < ref_low:
        return "below_range"
    if ref_high is not None and value > ref_high:
        return "above_range"
    return "normal"


def insert_biomarkers(rows: list[dict]) -> int:
    """
    Bulk-insert biomarker rows. Auto-computes `status` from value vs reference range.
    Replaces existing rows on (test_date, marker_name) conflict.
    """
    if not rows:
        return 0
    enriched = []
    for r in rows:
        r = dict(r)
        r.setdefault("status", _compute_status(r.get("value"), r.get("reference_low"), r.get("reference_high")))
        r.setdefault("source_file", None)
        enriched.append(r)
    sql = """
        INSERT OR REPLACE INTO biomarkers
            (test_date, marker_name, value, unit, reference_low, reference_high, status, source_file)
        VALUES
            (:test_date, :marker_name, :value, :unit, :reference_low, :reference_high, :status, :source_file)
    """
    with get_connection() as conn:
        cursor = conn.executemany(sql, enriched)
        return cursor.rowcount


def get_biomarkers(days: int | None = None) -> list[dict]:
    """Return biomarker rows, optionally filtered to the last *days* days."""
    if days is not None:
        sql = """
            SELECT * FROM biomarkers
            WHERE test_date >= date('now', ?)
            ORDER BY test_date DESC, marker_name
        """
        params: list = [f"-{days} days"]
    else:
        sql = "SELECT * FROM biomarkers ORDER BY test_date DESC, marker_name"
        params = []
    with get_connection() as conn:
        rows = conn.execute(sql, params).fetchall()
    return [dict(r) for r in rows]


def get_latest_biomarker_report() -> list[dict]:
    """Return all biomarkers from the most recent test_date."""
    sql = """
        SELECT * FROM biomarkers
        WHERE test_date = (SELECT MAX(test_date) FROM biomarkers)
        ORDER BY marker_name
    """
    with get_connection() as conn:
        rows = conn.execute(sql).fetchall()
    return [dict(r) for r in rows]


def get_biomarker_report_dates() -> list[str]:
    """Return distinct test_dates in descending order."""
    sql = "SELECT DISTINCT test_date FROM biomarkers ORDER BY test_date DESC"
    with get_connection() as conn:
        rows = conn.execute(sql).fetchall()
    return [r["test_date"] for r in rows]


def get_recent_messages(limit: int = 20) -> list[dict]:
    """Return the *limit* most recent chat messages, oldest first."""
    sql = """
        SELECT role, content, created_at FROM chat_history
        ORDER BY created_at DESC
        LIMIT ?
    """
    with get_connection() as conn:
        rows = conn.execute(sql, (limit,)).fetchall()
    return list(reversed([dict(r) for r in rows]))
