from __future__ import annotations

import io
import re
import pandas as pd


def normalize_columns(df: pd.DataFrame) -> pd.DataFrame:
    seen: dict[str, int] = {}
    new_cols: list[str] = []

    for col in df.columns:
        base = re.sub(r"\W+", "_", str(col).strip())
        base = base.strip("_") or "col"
        idx = seen.get(base, 0)
        seen[base] = idx + 1
        new_cols.append(base if idx == 0 else f"{base}_{idx}")

    df.columns = new_cols
    return df


def auto_cast_columns(df: pd.DataFrame) -> pd.DataFrame:
    date_keywords = ("date", "time", "day", "month", "year", "日期", "时间", "月份", "年月")

    def is_date_like_name(col_name: str) -> bool:
        name = str(col_name).lower()
        return any(token in name for token in date_keywords)

    def convert_numeric_date_column(series: pd.Series) -> pd.Series | None:
        values = pd.to_numeric(series, errors="coerce")
        valid = values.dropna()
        if valid.empty:
            return None

        # Case 1: yyyymmdd (e.g. 20240421)
        yyyymmdd_mask = valid.between(19000101, 21001231)
        if yyyymmdd_mask.mean() >= 0.8:
            as_int = pd.to_numeric(series, errors="coerce").round().astype("Int64")
            as_text = as_int.astype("string")
            parsed = pd.to_datetime(as_text, format="%Y%m%d", errors="coerce")
            if parsed.notna().mean() >= 0.6:
                return parsed

        # Case 2: Excel serial date (roughly between 1970~2065)
        excel_mask = valid.between(25000, 65000)
        if excel_mask.mean() >= 0.8:
            parsed = pd.to_datetime(values, unit="D", origin="1899-12-30", errors="coerce")
            if parsed.notna().mean() >= 0.6:
                return parsed

        # Case 3: Unix timestamp seconds / milliseconds
        sec_mask = valid.between(946684800, 4102444800)  # 2000~2100
        if sec_mask.mean() >= 0.8:
            parsed = pd.to_datetime(values, unit="s", errors="coerce")
            if parsed.notna().mean() >= 0.6:
                return parsed

        ms_mask = valid.between(946684800000, 4102444800000)  # 2000~2100 in ms
        if ms_mask.mean() >= 0.8:
            parsed = pd.to_datetime(values, unit="ms", errors="coerce")
            if parsed.notna().mean() >= 0.6:
                return parsed

        return None

    for col in df.columns:
        series = df[col]
        # Heuristic: if column name suggests date/time and values are numeric, cast proactively.
        if is_date_like_name(col) and pd.api.types.is_numeric_dtype(series):
            converted = convert_numeric_date_column(series)
            if converted is not None:
                df[col] = converted
                continue

        if series.dtype != "object":
            continue

        non_null = series.dropna().astype(str).str.strip()
        if non_null.empty:
            continue

        numeric_candidate = non_null.str.replace(",", "", regex=False).str.replace("%", "", regex=False)
        numeric_parsed = pd.to_numeric(numeric_candidate, errors="coerce")
        if numeric_parsed.notna().mean() >= 0.9:
            cleaned_full = (
                series.astype(str)
                .str.replace(",", "", regex=False)
                .str.replace("%", "", regex=False)
            )
            df[col] = pd.to_numeric(cleaned_full, errors="coerce")
            continue

        datetime_parsed = pd.to_datetime(non_null, errors="coerce")
        if datetime_parsed.notna().mean() >= 0.9:
            df[col] = pd.to_datetime(series, errors="coerce")

    return df


def _read_csv_with_fallback(file_bytes: bytes) -> pd.DataFrame:
    encodings = ["utf-8", "utf-8-sig", "gb18030", "gbk", "cp936", "latin1"]
    errors: list[str] = []

    for encoding in encodings:
        try:
            return pd.read_csv(io.BytesIO(file_bytes), encoding=encoding)
        except Exception as exc:  # noqa: BLE001
            errors.append(f"{encoding}: {exc}")

    sample_errors = "; ".join(errors[:2])
    raise ValueError(
        "CSV 解码失败，请尝试另存为 UTF-8 编码后再上传。"
        f"示例错误：{sample_errors}"
    )


def load_dataframe(uploaded_file) -> pd.DataFrame:
    name = uploaded_file.name.lower()
    file_bytes = uploaded_file.getvalue()

    if name.endswith(".csv"):
        df = _read_csv_with_fallback(file_bytes)
    elif name.endswith(".xlsx") or name.endswith(".xls"):
        df = pd.read_excel(io.BytesIO(file_bytes))
    else:
        raise ValueError("仅支持 CSV / XLSX 文件。")

    if df.empty:
        raise ValueError("文件内容为空。")

    df = auto_cast_columns(df)
    return normalize_columns(df)


def build_schema_text(df: pd.DataFrame) -> str:
    lines: list[str] = []
    for col in df.columns:
        dtype = str(df[col].dtype)
        sample_vals = df[col].dropna().astype(str).head(3).tolist()
        null_ratio = (df[col].isna().mean() * 100) if len(df[col]) else 0
        lines.append(
            f"- {col} ({dtype}), null={null_ratio:.1f}%, sample={sample_vals}"
        )
    return "\n".join(lines)
