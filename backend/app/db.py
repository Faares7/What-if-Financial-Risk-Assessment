"""SQLite storage: CFO rules (constraints) and saved scenario results (cache)."""
import hashlib
import json
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone

from app import config

SCHEMA = """
CREATE TABLE IF NOT EXISTS constraints (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    type TEXT NOT NULL,             -- max_price_increase_pct | extra_credit_line_egp | note
    value REAL,                     -- percent, or EGP millions; NULL for notes
    text TEXT NOT NULL,             -- the CFO's own words
    summary TEXT NOT NULL,          -- how the system understood it
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS results (
    key TEXT PRIMARY KEY,
    question TEXT NOT NULL,
    report TEXT NOT NULL,
    created_at TEXT NOT NULL
);
"""


@contextmanager
def connect():
    con = sqlite3.connect(config.SQLITE_PATH)
    con.row_factory = sqlite3.Row
    try:
        con.executescript(SCHEMA)
        yield con
        con.commit()
    finally:
        con.close()


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


# ---------- CFO rules ----------

def list_constraints() -> list[dict]:
    with connect() as con:
        return [dict(r) for r in con.execute("SELECT * FROM constraints ORDER BY id")]


def add_constraint(type_: str, value: float | None, text: str, summary: str) -> dict:
    with connect() as con:
        cur = con.execute("INSERT INTO constraints (type, value, text, summary, created_at) VALUES (?, ?, ?, ?, ?)",
                          (type_, value, text, summary, _now()))
        return dict(con.execute("SELECT * FROM constraints WHERE id = ?", (cur.lastrowid,)).fetchone())


def delete_constraint(cid: int) -> None:
    with connect() as con:
        con.execute("DELETE FROM constraints WHERE id = ?", (cid,))


# ---------- Saved results ----------

CACHE_VERSION = 2   # bump when the pipeline changes, so old saved answers are not replayed


def result_key(question: str, constraints: list[dict], overrides: dict) -> str:
    rules = sorted((c["type"], c.get("value"), c["text"]) for c in constraints)
    raw = json.dumps({"v": CACHE_VERSION, "q": " ".join(question.lower().split()), "c": rules, "o": overrides},
                     sort_keys=True)
    return hashlib.sha256(raw.encode()).hexdigest()[:24]


def get_result(key: str) -> dict | None:
    with connect() as con:
        row = con.execute("SELECT report, created_at FROM results WHERE key = ?", (key,)).fetchone()
    if not row:
        return None
    return {"report": json.loads(row["report"]), "saved_at": row["created_at"]}


def save_result(key: str, question: str, report: dict) -> None:
    with connect() as con:
        con.execute("INSERT OR REPLACE INTO results (key, question, report, created_at) VALUES (?, ?, ?, ?)",
                    (key, question, json.dumps(report, ensure_ascii=False), _now()))
