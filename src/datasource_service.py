from __future__ import annotations

import json
import sqlite3
from pathlib import Path
from typing import Any

DB_PATH = Path("data") / "app_meta.db"


def _ensure_parent() -> None:
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)


def init_datasource_db() -> None:
    _ensure_parent()
    conn = sqlite3.connect(DB_PATH)
    try:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS data_sources (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                created_at TEXT NOT NULL DEFAULT (datetime('now', 'localtime')),
                updated_at TEXT NOT NULL DEFAULT (datetime('now', 'localtime')),
                name TEXT NOT NULL,
                source_type TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'active',
                row_count INTEGER,
                col_count INTEGER,
                config_json TEXT,
                schema_json TEXT,
                sample_json TEXT
            )
            """
        )
        conn.execute(
            """
            CREATE INDEX IF NOT EXISTS idx_data_sources_created_at
            ON data_sources (created_at DESC)
            """
        )
        conn.commit()
    finally:
        conn.close()


def save_datasource(record: dict[str, Any]) -> int:
    _ensure_parent()
    config_json = json.dumps(record.get("config") or {}, ensure_ascii=False)
    schema_json = json.dumps(record.get("schema") or [], ensure_ascii=False)
    sample_json = json.dumps(record.get("sample") or [], ensure_ascii=False)

    conn = sqlite3.connect(DB_PATH)
    try:
        cur = conn.execute(
            """
            INSERT INTO data_sources (
                name, source_type, status, row_count, col_count,
                config_json, schema_json, sample_json, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, datetime('now', 'localtime'))
            """,
            (
                record.get("name") or "unnamed_source",
                record.get("source_type") or "file",
                record.get("status") or "active",
                int(record.get("row_count") or 0),
                int(record.get("col_count") or 0),
                config_json,
                schema_json,
                sample_json,
            ),
        )
        conn.commit()
        return int(cur.lastrowid)
    finally:
        conn.close()


def list_datasources(limit: int = 100) -> list[dict[str, Any]]:
    _ensure_parent()
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    try:
        rows = conn.execute(
            """
            SELECT * FROM data_sources
            ORDER BY id DESC
            LIMIT ?
            """,
            (limit,),
        ).fetchall()
        results: list[dict[str, Any]] = []
        for row in rows:
            item = dict(row)
            for key in ("config_json", "schema_json", "sample_json"):
                try:
                    item[key] = json.loads(item[key]) if item.get(key) else None
                except Exception:  # noqa: BLE001
                    item[key] = None
            results.append(item)
        return results
    finally:
        conn.close()
