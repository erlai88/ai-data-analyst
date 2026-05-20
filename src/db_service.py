from __future__ import annotations

from pathlib import Path
from typing import Any
from urllib.parse import quote_plus

import pandas as pd
from sqlalchemy import MetaData, Table, create_engine, inspect, text
from sqlalchemy.engine import Engine


def _sqlite_url(path: str) -> str:
    p = Path(path).expanduser().resolve()
    return f"sqlite:///{p.as_posix()}"


def build_db_url(config: dict[str, Any]) -> str:
    db_type = (config.get("db_type") or "sqlite").lower()
    if db_type == "sqlite":
        sqlite_path = config.get("sqlite_path") or "data/app_meta.db"
        return _sqlite_url(sqlite_path)

    host = config.get("host") or "127.0.0.1"
    port = config.get("port") or ("3306" if db_type == "mysql" else "5432")
    database = config.get("database") or ""
    username = config.get("username") or ""
    password = config.get("password") or ""

    user_enc = quote_plus(str(username))
    pwd_enc = quote_plus(str(password))
    if db_type == "mysql":
        return f"mysql+pymysql://{user_enc}:{pwd_enc}@{host}:{port}/{database}"
    if db_type in {"postgres", "postgresql"}:
        return f"postgresql+psycopg://{user_enc}:{pwd_enc}@{host}:{port}/{database}"
    raise ValueError(f"不支持的数据库类型：{db_type}")


def create_db_engine(config: dict[str, Any]) -> Engine:
    db_url = build_db_url(config)
    return create_engine(db_url, pool_pre_ping=True, future=True)


def test_connection(config: dict[str, Any]) -> dict[str, Any]:
    engine = create_db_engine(config)
    try:
        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))
        tables = list_tables(engine)
        return {"ok": True, "tables": tables}
    finally:
        engine.dispose()


def list_tables(engine: Engine) -> list[str]:
    inspector = inspect(engine)
    table_names = inspector.get_table_names()
    return sorted(table_names)


def get_table_schema(engine: Engine, table_name: str) -> list[dict[str, Any]]:
    inspector = inspect(engine)
    columns = inspector.get_columns(table_name)
    schema = []
    for col in columns:
        schema.append(
            {
                "name": col.get("name"),
                "type": str(col.get("type")),
                "nullable": bool(col.get("nullable", True)),
            }
        )
    return schema


def load_table_dataframe(engine: Engine, table_name: str, limit: int = 5000) -> pd.DataFrame:
    metadata = MetaData()
    table = Table(table_name, metadata, autoload_with=engine)
    query = table.select().limit(int(limit))
    with engine.connect() as conn:
        df = pd.read_sql_query(query, conn)
    return df
