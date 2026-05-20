from __future__ import annotations

import io
from typing import Iterable

import pandas as pd

from src.io_utils import auto_cast_columns, normalize_columns

CSV_ENCODINGS = ["utf-8", "gbk", "gb2312", "utf-8-sig", "gb18030"]
CSV_SEPARATORS = [",", "\t", ";"]


def _looks_like_bad_single_column(df: pd.DataFrame, header_line: str) -> bool:
    if len(df.columns) != 1:
        return False
    return any(sep in header_line for sep in CSV_SEPARATORS)


def _iter_decode_header(file_bytes: bytes, encodings: Iterable[str]) -> list[tuple[str, str]]:
    pairs: list[tuple[str, str]] = []
    for encoding in encodings:
        try:
            header_line = file_bytes.decode(encoding, errors="strict").splitlines()[0]
            pairs.append((encoding, header_line))
        except Exception:  # noqa: BLE001
            continue
    return pairs


def _parse_csv_with_detection(file_bytes: bytes) -> pd.DataFrame:
    parse_errors: list[str] = []
    header_candidates = dict(_iter_decode_header(file_bytes, CSV_ENCODINGS))
    fallback_single_col: pd.DataFrame | None = None

    for encoding in CSV_ENCODINGS:
        header_line = header_candidates.get(encoding, "")
        for sep in CSV_SEPARATORS:
            try:
                df = pd.read_csv(
                    io.BytesIO(file_bytes),
                    encoding=encoding,
                    sep=sep,
                    engine="python",
                )
            except Exception as exc:  # noqa: BLE001
                parse_errors.append(f"encoding={encoding}, sep={repr(sep)}: {exc}")
                continue

            if _looks_like_bad_single_column(df, header_line):
                if fallback_single_col is None:
                    fallback_single_col = df
                continue

            if len(df.columns) > 1:
                return df

            if fallback_single_col is None:
                fallback_single_col = df

    if fallback_single_col is not None:
        return fallback_single_col

    sample_error = "; ".join(parse_errors[:3])
    raise ValueError(
        "CSV 解析失败：已尝试多种分隔符与编码。"
        f"示例错误：{sample_error}"
    )


def upload_file(uploaded_file) -> pd.DataFrame:
    name = uploaded_file.name.lower()
    file_bytes = uploaded_file.getvalue()

    if name.endswith(".csv"):
        df = _parse_csv_with_detection(file_bytes)
    elif name.endswith(".xlsx") or name.endswith(".xls"):
        df = pd.read_excel(io.BytesIO(file_bytes))
    else:
        raise ValueError("仅支持 CSV / XLSX 文件。")

    if df.empty:
        raise ValueError("文件内容为空。")

    df = auto_cast_columns(df)
    df = normalize_columns(df)

    print(
        "[upload_file] "
        f"rows={len(df)} cols={len(df.columns)} columns={list(df.columns)}",
        flush=True,
    )
    return df
