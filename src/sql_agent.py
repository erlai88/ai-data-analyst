from __future__ import annotations

import difflib
import re
import time

import duckdb
import pandas as pd

FORBIDDEN = [
    "insert ",
    "update ",
    "delete ",
    "drop ",
    "alter ",
    "create ",
    "truncate ",
    "attach ",
    "detach ",
    "copy ",
    "pragma ",
]


def _strip_comments(sql: str) -> str:
    sql = re.sub(r"/\*.*?\*/", " ", sql, flags=re.DOTALL)
    sql = re.sub(r"--.*?$", " ", sql, flags=re.MULTILINE)
    return sql


def _ensure_sql_completeness(sql: str) -> None:
    text = sql.strip()
    if not text:
        raise ValueError("SQL is empty.")

    in_single = False
    in_double = False
    escaped = False
    paren_depth = 0
    for ch in text:
        if escaped:
            escaped = False
            continue
        if ch == "\\":
            escaped = True
            continue
        if ch == "'" and not in_double:
            in_single = not in_single
            continue
        if ch == '"' and not in_single:
            in_double = not in_double
            continue
        if in_single or in_double:
            continue
        if ch == "(":
            paren_depth += 1
        elif ch == ")":
            paren_depth -= 1
            if paren_depth < 0:
                raise ValueError("SQL appears incomplete: unmatched closing parenthesis.")

    if in_single or in_double:
        raise ValueError("SQL appears incomplete: unmatched quotes.")
    if paren_depth != 0:
        raise ValueError("SQL appears incomplete: unmatched parentheses.")

    lowered = " ".join(text.lower().split())
    if lowered.endswith(","):
        raise ValueError("SQL appears incomplete: trailing comma at end.")
    if re.search(r"\b(select|from|where|join|on|having|with|as)\s*$", lowered):
        raise ValueError("SQL appears incomplete: statement ended with an unfinished clause.")
    if re.search(r"\b(group by|order by)\s*$", lowered):
        raise ValueError("SQL appears incomplete: statement ended with an unfinished clause.")


def _extract_cte_names(sql: str) -> set[str]:
    return {m.group(1).lower() for m in re.finditer(r"\b([A-Za-z_][A-Za-z0-9_]*)\s+AS\s*\(", sql, re.IGNORECASE)}


def _extract_from_join_names(sql: str) -> list[str]:
    names: list[str] = []
    for match in re.finditer(r"\b(?:FROM|JOIN)\s+([A-Za-z_][A-Za-z0-9_\"\.]*)", sql, re.IGNORECASE):
        name = match.group(1).strip().strip('"')
        names.append(name)
    return names


def _tokenize_identifier(name: str) -> set[str]:
    return {part for part in re.split(r"[_\W]+", name.lower()) if part}


def _column_similarity(missing_col: str, candidate_col: str) -> float:
    missing_norm = missing_col.lower()
    candidate_norm = candidate_col.lower()
    ratio = difflib.SequenceMatcher(None, missing_norm, candidate_norm).ratio()
    missing_tokens = _tokenize_identifier(missing_norm)
    candidate_tokens = _tokenize_identifier(candidate_norm)
    union = missing_tokens | candidate_tokens
    overlap = (len(missing_tokens & candidate_tokens) / len(union)) if union else 0.0
    substring = 1.0 if (missing_norm in candidate_norm or candidate_norm in missing_norm) else 0.0
    return ratio * 0.65 + overlap * 0.25 + substring * 0.10


def _suggest_columns(missing_col: str, available_columns: list[str], top_n: int = 3) -> list[str]:
    scored = []
    for col in available_columns:
        score = _column_similarity(missing_col, col)
        if score >= 0.28:
            scored.append((score, col))
    scored.sort(key=lambda item: item[0], reverse=True)
    return [col for _, col in scored[:top_n]]


def _extract_missing_columns_from_error(error_text: str) -> list[str]:
    patterns = [
        r'Referenced column "([^"]+)" not found',
        r'column named "([^"]+)"',
        r'Column with name ([A-Za-z_][A-Za-z0-9_]*) does not exist',
        r'Unknown column "([^"]+)"',
    ]
    missing: list[str] = []
    for pattern in patterns:
        for match in re.finditer(pattern, error_text, re.IGNORECASE):
            col = match.group(1).strip()
            if col and col not in missing:
                missing.append(col)
    return missing


def _available_columns_for_allowed_tables(
    conn: duckdb.DuckDBPyConnection,
    allowed_tables: set[str],
) -> list[str]:
    columns: list[str] = []
    for table_name in allowed_tables:
        try:
            desc = conn.sql(f'DESCRIBE SELECT * FROM "{table_name}"').fetchall()
        except Exception:  # noqa: BLE001
            continue
        for row in desc:
            col_name = str(row[0])
            if col_name not in columns:
                columns.append(col_name)
    return columns


def augment_sql_error_message(error_text: str, available_columns: list[str] | None = None) -> str:
    available = available_columns or []
    missing = _extract_missing_columns_from_error(error_text)
    if not available and not missing:
        return error_text

    lines = [error_text]
    if missing:
        lines.append("Detected missing columns in SQL:")
        for col in missing:
            suggestions = _suggest_columns(col, available, top_n=3)
            if suggestions:
                lines.append(f'- "{col}" -> maybe use: {", ".join(suggestions)}')
            else:
                lines.append(f'- "{col}" -> no close match found')
    if available:
        lines.append(f"Available columns (exact): {', '.join(available)}")
    return "\n".join(lines)


def _validate_table_scope(sql: str, allowed_tables: set[str]) -> dict:
    sql_no_comments = _strip_comments(sql)
    ctes = _extract_cte_names(sql_no_comments)
    refs = _extract_from_join_names(sql_no_comments)
    violations: list[str] = []

    for ref in refs:
        short = ref.split(".")[-1].strip('"').lower()
        if short in ctes:
            continue
        if short not in allowed_tables:
            violations.append(ref)

    if violations:
        raise ValueError(
            "Table scope validation failed. SQL references unauthorized table(s): "
            + ", ".join(violations)
        )

    return {"refs": refs, "ctes": sorted(ctes)}


def validate_sql(sql: str) -> str:
    text = _strip_comments(sql).strip().rstrip(";")
    _ensure_sql_completeness(text)
    low = " ".join(text.lower().split())

    if not (low.startswith("select ") or low.startswith("with ")):
        raise ValueError("Only SELECT / WITH queries are allowed.")

    for kw in FORBIDDEN:
        if kw in low:
            raise ValueError(f"Dangerous keyword detected: {kw.strip()}")

    if ";" in text:
        raise ValueError("Multiple SQL statements are not allowed.")

    return text


def _sanitize_quoted_types(sql: str) -> str:
    # Some models output CAST(col AS "DATE"), which is invalid style for types.
    return re.sub(
        r'AS\s+"(DATE|TIMESTAMP|DATETIME|DOUBLE|FLOAT|INTEGER|BIGINT|VARCHAR|TEXT)"',
        r"AS \1",
        sql,
        flags=re.IGNORECASE,
    )


def _safe_date_expr(col_expr: str) -> str:
    # Robust date parsing for numeric date columns:
    # - yyyymmdd, Excel serial, unix second/ms, and normal date string.
    return f"""(
CASE
  WHEN TRY_CAST({col_expr} AS DOUBLE) IS NULL THEN TRY_CAST({col_expr} AS DATE)
  WHEN TRY_CAST({col_expr} AS DOUBLE) BETWEEN 19000101 AND 21001231 THEN CAST(TRY_STRPTIME(CAST(CAST({col_expr} AS BIGINT) AS VARCHAR), '%Y%m%d') AS DATE)
  WHEN TRY_CAST({col_expr} AS DOUBLE) BETWEEN 25000 AND 65000 THEN DATE '1899-12-30' + CAST({col_expr} AS BIGINT)
  WHEN TRY_CAST({col_expr} AS DOUBLE) BETWEEN 946684800 AND 4102444800 THEN CAST(TO_TIMESTAMP(CAST({col_expr} AS BIGINT)) AS DATE)
  WHEN TRY_CAST({col_expr} AS DOUBLE) BETWEEN 946684800000 AND 4102444800000 THEN CAST(TO_TIMESTAMP(CAST({col_expr} AS BIGINT) / 1000) AS DATE)
  ELSE TRY_CAST({col_expr} AS DATE)
END
)"""


def _rewrite_numeric_date_cast(sql: str) -> str:
    pattern = re.compile(
        r"CAST\(\s*(?P<col>\"[^\"]+\"|[A-Za-z_][A-Za-z0-9_]*)\s+AS\s+DATE\s*\)",
        flags=re.IGNORECASE,
    )

    def repl(match: re.Match[str]) -> str:
        col = match.group("col")
        return _safe_date_expr(col)

    return pattern.sub(repl, sql)


def run_sql_with_meta(
    conn: duckdb.DuckDBPyConnection,
    sql: str,
    max_rows: int,
    allowed_tables: set[str] | None = None,
) -> tuple[pd.DataFrame, dict]:
    started = time.perf_counter()
    allowed = {name.lower() for name in (allowed_tables or {"uploaded_data"})}

    safe_sql = validate_sql(_sanitize_quoted_types(sql))
    scope = _validate_table_scope(safe_sql, allowed)
    wrapped = f"SELECT * FROM ({safe_sql}) AS t LIMIT {max_rows}"

    meta = {
        "safe_sql": safe_sql,
        "exec_ms": None,
        "cast_rewrite_applied": False,
        "table_refs": scope["refs"],
        "cte_refs": scope["ctes"],
    }

    try:
        df = conn.sql(wrapped).df()
        meta["exec_ms"] = round((time.perf_counter() - started) * 1000, 2)
        return df, meta
    except Exception as exc:  # noqa: BLE001
        error_text = str(exc)
        cast_error_markers = [
            "DOUBLE -> DATE",
            "Conversion Error",
        ]
        if any(marker in error_text for marker in cast_error_markers):
            repaired_sql = _rewrite_numeric_date_cast(safe_sql)
            if repaired_sql != safe_sql:
                repaired_wrapped = f"SELECT * FROM ({repaired_sql}) AS t LIMIT {max_rows}"
                df = conn.sql(repaired_wrapped).df()
                meta["exec_ms"] = round((time.perf_counter() - started) * 1000, 2)
                meta["cast_rewrite_applied"] = True
                meta["safe_sql"] = repaired_sql
                return df, meta

        available_columns = _available_columns_for_allowed_tables(conn, allowed)
        enriched_error = augment_sql_error_message(error_text, available_columns)
        raise ValueError(enriched_error) from exc


def run_sql(conn: duckdb.DuckDBPyConnection, sql: str, max_rows: int) -> pd.DataFrame:
    df, _ = run_sql_with_meta(conn, sql, max_rows)
    return df
