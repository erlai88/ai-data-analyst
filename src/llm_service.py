from __future__ import annotations

import json
import re

import pandas as pd
from openai import OpenAI

from src.prompts import SQL_FIX_SYSTEM_PROMPT, SQL_SYSTEM_PROMPT


class LLMService:
    def __init__(
        self,
        siliconflow_api_key: str,
        openai_api_key: str,
        model: str,
        base_url: str,
    ):
        self.model = model
        self.base_url = base_url or "https://api.siliconflow.cn/v1"
        self.api_key = siliconflow_api_key or openai_api_key
        self.provider = "SiliconFlow" if siliconflow_api_key else "OpenAI-Compatible"
        self.enabled = bool(self.api_key)
        self.client = (
            OpenAI(api_key=self.api_key, base_url=self.base_url) if self.enabled else None
        )

    @staticmethod
    def _extract_sql(text: str) -> str:
        blocks = re.findall(r"```(?:sql)?\s*(.*?)```", text, flags=re.IGNORECASE | re.DOTALL)
        raw = blocks[0] if blocks else text
        raw = raw.strip()
        raw = re.sub(r"^\s*(sql|query)\s*[:：]\s*", "", raw, flags=re.IGNORECASE)

        match = re.search(r"\b(with|select)\b", raw, flags=re.IGNORECASE)
        if match:
            raw = raw[match.start():]

        raw = raw.replace("```", "").strip()
        if ";" in raw:
            raw = raw.split(";", 1)[0]
        return raw.strip().rstrip(";")

    @staticmethod
    def _normalize_sql(sql: str) -> str:
        # Normalize quoted SQL types emitted by some models.
        return re.sub(
            r'AS\s+"(DATE|TIMESTAMP|DATETIME|DOUBLE|FLOAT|INTEGER|BIGINT|VARCHAR|TEXT)"',
            r"AS \1",
            sql,
            flags=re.IGNORECASE,
        )

    @staticmethod
    def _extract_json(text: str) -> dict:
        blocks = re.findall(r"```(?:json)?\s*(.*?)```", text, flags=re.IGNORECASE | re.DOTALL)
        candidates = blocks + [text]
        for raw in candidates:
            payload = raw.strip()
            try:
                obj = json.loads(payload)
                if isinstance(obj, dict):
                    return obj
            except Exception:  # noqa: BLE001
                continue
        raise ValueError("Model output is not valid JSON.")

    @staticmethod
    def _format_allowed_columns(allowed_columns: list[str] | None) -> str:
        cols = allowed_columns or []
        if not cols:
            return "(not provided)"
        return ", ".join(cols)

    def _chat(self, system_prompt: str, user_prompt: str) -> str:
        if not self.enabled:
            raise ValueError("LLM is unavailable: missing API key.")
        resp = self.client.chat.completions.create(
            model=self.model,
            temperature=0,
            messages=[
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
        )
        return resp.choices[0].message.content or ""

    def generate_sql(
        self,
        question: str,
        schema_text: str,
        table_name: str,
        preview_text: str = "",
        allowed_columns: list[str] | None = None,
    ) -> str:
        if not self.enabled:
            return f"SELECT * FROM {table_name} LIMIT 20"

        system_prompt = SQL_SYSTEM_PROMPT.format(table_name=table_name)
        user_prompt = f"""Question:
{question}

Table name:
{table_name}

Allowed columns (exact names, whitelist):
{self._format_allowed_columns(allowed_columns)}

Schema:
{schema_text}

Data preview (first rows):
{preview_text}
"""
        text = self._chat(system_prompt, user_prompt)
        sql = self._normalize_sql(self._extract_sql(text))
        return sql or f"SELECT * FROM {table_name} LIMIT 20"

    def repair_sql(
        self,
        question: str,
        schema_text: str,
        table_name: str,
        failed_sql: str,
        error_message: str,
        preview_text: str = "",
        allowed_columns: list[str] | None = None,
    ) -> str:
        if not self.enabled:
            return f"SELECT * FROM {table_name} LIMIT 20"

        system_prompt = SQL_FIX_SYSTEM_PROMPT.format(table_name=table_name)
        user_prompt = f"""Question:
{question}

Table name:
{table_name}

Allowed columns (exact names, whitelist):
{self._format_allowed_columns(allowed_columns)}

Schema:
{schema_text}

Data preview (first rows):
{preview_text}

Failed SQL:
{failed_sql}

Execution error:
{error_message}
"""
        text = self._chat(system_prompt, user_prompt)
        sql = self._normalize_sql(self._extract_sql(text))
        return sql or f"SELECT * FROM {table_name} LIMIT 20"

    def generate_conclusion(self, question: str, result_df: pd.DataFrame) -> dict:
        fallback = {
            "summary": f"Returned {len(result_df)} rows and {len(result_df.columns)} columns.",
            "trend": "Please review the chart trend section for directional movement.",
            "anomaly": None,
            "suggestion": "Prioritize top-dimension and time-over-time comparisons for decisions.",
        }
        if result_df.empty or not self.enabled:
            return fallback

        preview_csv = result_df.head(20).to_csv(index=False)
        system_prompt = """You are a business data analyst.
Return strict JSON with this schema:
{
  "summary": "one-sentence key takeaway",
  "trend": "trend description",
  "anomaly": "anomaly point or null",
  "suggestion": "business action suggestion"
}
No markdown, no extra keys."""
        user_prompt = f"""User question:
{question}

Query result preview (CSV):
{preview_csv}
"""
        try:
            text = self._chat(system_prompt, user_prompt)
            result = self._extract_json(text)
            return {
                "summary": str(result.get("summary") or fallback["summary"]),
                "trend": str(result.get("trend") or fallback["trend"]),
                "anomaly": result.get("anomaly"),
                "suggestion": str(result.get("suggestion") or fallback["suggestion"]),
            }
        except Exception:  # noqa: BLE001
            return fallback
