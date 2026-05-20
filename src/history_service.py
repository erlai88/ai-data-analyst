from __future__ import annotations

import sqlite3
from pathlib import Path
from typing import Any

DB_PATH = Path("data") / "app_meta.db"


def _ensure_parent() -> None:
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)


def init_history_db() -> None:
    _ensure_parent()
    conn = sqlite3.connect(DB_PATH)
    try:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS analysis_history (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                created_at TEXT NOT NULL DEFAULT (datetime('now', 'localtime')),
                source_name TEXT,
                question TEXT,
                sql_text TEXT,
                row_count INTEGER,
                repair_count INTEGER,
                chart_type TEXT,
                summary TEXT,
                trend TEXT,
                anomaly TEXT,
                suggestion TEXT,
                exec_ms REAL,
                guard_notes TEXT,
                status TEXT NOT NULL DEFAULT 'success',
                error_message TEXT
            )
            """
        )
        # Lightweight migration for existing DB.
        existing_cols = {
            row[1]
            for row in conn.execute("PRAGMA table_info(analysis_history)").fetchall()
        }
        if "exec_ms" not in existing_cols:
            conn.execute("ALTER TABLE analysis_history ADD COLUMN exec_ms REAL")
        if "guard_notes" not in existing_cols:
            conn.execute("ALTER TABLE analysis_history ADD COLUMN guard_notes TEXT")
        conn.commit()
    finally:
        conn.close()


def save_history(record: dict[str, Any]) -> None:
    _ensure_parent()
    conn = sqlite3.connect(DB_PATH)
    try:
        conn.execute(
            """
            INSERT INTO analysis_history (
                source_name, question, sql_text, row_count, repair_count, chart_type,
                summary, trend, anomaly, suggestion, exec_ms, guard_notes, status, error_message
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                record.get("source_name"),
                record.get("question"),
                record.get("sql_text"),
                record.get("row_count"),
                record.get("repair_count"),
                record.get("chart_type"),
                record.get("summary"),
                record.get("trend"),
                record.get("anomaly"),
                record.get("suggestion"),
                record.get("exec_ms"),
                record.get("guard_notes"),
                record.get("status", "success"),
                record.get("error_message"),
            ),
        )
        conn.commit()
    finally:
        conn.close()


def list_history(limit: int = 100) -> list[dict[str, Any]]:
    _ensure_parent()
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    try:
        rows = conn.execute(
            """
            SELECT * FROM analysis_history
            ORDER BY id DESC
            LIMIT ?
            """,
            (limit,),
        ).fetchall()
        return [dict(row) for row in rows]
    finally:
        conn.close()


def list_failed_cases(limit: int = 50) -> list[dict[str, Any]]:
    _ensure_parent()
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    try:
        rows = conn.execute(
            """
            SELECT * FROM analysis_history
            WHERE status = 'failed'
            ORDER BY id DESC
            LIMIT ?
            """,
            (limit,),
        ).fetchall()
        return [dict(row) for row in rows]
    finally:
        conn.close()
