from __future__ import annotations

import re

from openai import OpenAI

from src.prompts import SQL_FIX_SYSTEM_PROMPT, SQL_SYSTEM_PROMPT


class LLMClient:
    def __init__(self, api_key: str, model: str, base_url: str):
        self.model = model
        self.base_url = base_url
        self.enabled = bool(api_key)
        if self.enabled:
            kwargs = {"api_key": api_key}
            if base_url:
                kwargs["base_url"] = base_url
            self.client = OpenAI(**kwargs)
        else:
            self.client = None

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
    def _format_allowed_columns(allowed_columns: list[str] | None) -> str:
        cols = allowed_columns or []
        if not cols:
            return "(not provided)"
        return ", ".join(cols)

    def _chat_sql(self, system_prompt: str, user_prompt: str, fallback_sql: str) -> str:
        if not self.enabled:
            return fallback_sql

        resp = self.client.chat.completions.create(
            model=self.model,
            temperature=0,
            messages=[
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
        )

        content = resp.choices[0].message.content or ""
        sql = self._extract_sql(content)
        return sql or fallback_sql

    def generate_sql(
        self,
        question: str,
        schema_text: str,
        table_name: str,
        preview_text: str = "",
        allowed_columns: list[str] | None = None,
    ) -> str:
        fallback_sql = f"SELECT * FROM {table_name} LIMIT 20"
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
        return self._chat_sql(system_prompt, user_prompt, fallback_sql)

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
        fallback_sql = f"SELECT * FROM {table_name} LIMIT 20"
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
        return self._chat_sql(system_prompt, user_prompt, fallback_sql)
