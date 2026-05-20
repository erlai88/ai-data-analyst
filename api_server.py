from __future__ import annotations

import re
from typing import Any

import duckdb
import pandas as pd
from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field

from src.config import (
    API_CORS_ORIGINS,
    MAX_RESULT_ROWS,
    OPENAI_API_KEY,
    OPENAI_BASE_URL,
    OPENAI_MODEL,
    SILICONFLOW_API_KEY,
    TABLE_NAME,
)
from src.file_service import upload_file
from src.io_utils import auto_cast_columns, build_schema_text, normalize_columns
from src.llm_service import LLMService
from src.sql_agent import run_sql_with_meta


class AskRequest(BaseModel):
    question: str = Field(..., min_length=1)
    records: list[dict[str, Any]] = Field(..., min_length=1)
    max_rows: int | None = Field(default=None, ge=1, le=5000)


class UploadProxy:
    def __init__(self, name: str, content: bytes):
        self.name = name
        self._content = content

    def getvalue(self) -> bytes:
        return self._content


app = FastAPI(title="AI Data Analyst API", version="1.0.0")
app.add_middleware(
    CORSMiddleware,
    allow_origins=API_CORS_ORIGINS,
    allow_methods=["*"],
    allow_headers=["*"],
)

llm = LLMService(
    siliconflow_api_key=SILICONFLOW_API_KEY,
    openai_api_key=OPENAI_API_KEY,
    model=OPENAI_MODEL,
    base_url=OPENAI_BASE_URL,
)
MAX_SQL_ATTEMPTS = 4


def mask_secret(text: str) -> str:
    return re.sub(r"(sk-[A-Za-z0-9_-]{8})[A-Za-z0-9_-]+", r"\1***", text)


def build_preview_for_llm(dataframe: pd.DataFrame, rows: int = 5) -> str:
    try:
        return dataframe.head(rows).to_csv(index=False)
    except Exception:  # noqa: BLE001
        return ""


def _run_pipeline(df: pd.DataFrame, question: str, max_rows: int | None = None) -> dict[str, Any]:
    if df.empty:
        raise HTTPException(status_code=400, detail="Input dataset is empty.")

    row_limit = max_rows or MAX_RESULT_ROWS
    dataframe = normalize_columns(auto_cast_columns(df.copy()))
    schema_text = build_schema_text(dataframe)
    preview_text = build_preview_for_llm(dataframe)
    allowed_columns = dataframe.columns.tolist()

    conn = duckdb.connect(database=":memory:")
    try:
        conn.register(TABLE_NAME, dataframe)
        sql = llm.generate_sql(
            question=question,
            schema_text=schema_text,
            table_name=TABLE_NAME,
            preview_text=preview_text,
            allowed_columns=allowed_columns,
        )

        repair_count = 0
        current_sql = sql
        result_df = None
        sql_meta: dict[str, Any] = {}
        last_error = ""

        for attempt in range(MAX_SQL_ATTEMPTS):
            try:
                result_df, sql_meta = run_sql_with_meta(
                    conn,
                    current_sql,
                    row_limit,
                    allowed_tables={TABLE_NAME},
                )
                break
            except Exception as exc:  # noqa: BLE001
                last_error = str(exc)
                if llm.enabled and attempt < (MAX_SQL_ATTEMPTS - 1):
                    repair_count += 1
                    current_sql = llm.repair_sql(
                        question=question,
                        schema_text=schema_text,
                        table_name=TABLE_NAME,
                        failed_sql=current_sql,
                        error_message=last_error,
                        preview_text=preview_text,
                        allowed_columns=allowed_columns,
                    )
                    continue
                raise HTTPException(status_code=400, detail=f"Query failed: {mask_secret(last_error)}")

        if result_df is None:
            raise HTTPException(status_code=400, detail="Query failed with unknown error.")

        conclusion = llm.generate_conclusion(question, result_df)
        return {
            "question": question,
            "sql": current_sql,
            "repair_count": repair_count,
            "row_count": int(len(result_df)),
            "columns": result_df.columns.tolist(),
            "data": result_df.to_dict(orient="records"),
            "conclusion": conclusion,
            "sql_meta": sql_meta,
            "llm": {
                "enabled": llm.enabled,
                "provider": llm.provider,
                "model": OPENAI_MODEL,
                "base_url": OPENAI_BASE_URL,
            },
        }
    finally:
        conn.close()


@app.get("/health")
def health() -> dict[str, Any]:
    return {
        "ok": True,
        "llm_enabled": llm.enabled,
        "provider": llm.provider,
        "model": OPENAI_MODEL,
    }


@app.post("/ask")
def ask(req: AskRequest) -> dict[str, Any]:
    try:
        df = pd.DataFrame(req.records)
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(status_code=400, detail=f"Invalid records payload: {exc}")
    return _run_pipeline(df=df, question=req.question, max_rows=req.max_rows)


@app.post("/ask-file")
async def ask_file(
    question: str = Form(...),
    file: UploadFile = File(...),
    max_rows: int | None = Form(default=None),
) -> dict[str, Any]:
    content = await file.read()
    if not content:
        raise HTTPException(status_code=400, detail="Uploaded file is empty.")
    proxy = UploadProxy(name=file.filename or "upload.csv", content=content)
    try:
        df = upload_file(proxy)
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(status_code=400, detail=f"File parse failed: {exc}")
    return _run_pipeline(df=df, question=question, max_rows=max_rows)
