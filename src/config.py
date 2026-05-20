from __future__ import annotations

import os
from dotenv import load_dotenv

load_dotenv()

def read_env(name: str) -> str:
    # Defensive fallback: some editors may save .env with BOM.
    return os.getenv(name, "") or os.getenv(f"\ufeff{name}", "")


SILICONFLOW_API_KEY = read_env("SILICONFLOW_API_KEY")
OPENAI_API_KEY = read_env("OPENAI_API_KEY")
LLM_API_KEY = SILICONFLOW_API_KEY or OPENAI_API_KEY

OPENAI_MODEL = read_env("OPENAI_MODEL") or "Qwen/Qwen2.5-72B-Instruct"
OPENAI_BASE_URL = read_env("OPENAI_BASE_URL") or "https://api.siliconflow.cn/v1"

API_HOST = read_env("API_HOST") or "0.0.0.0"
API_PORT = int(read_env("API_PORT") or "8000")
API_CORS_ORIGINS_RAW = read_env("API_CORS_ORIGINS") or "*"
API_CORS_ORIGINS = [item.strip() for item in API_CORS_ORIGINS_RAW.split(",") if item.strip()]
if not API_CORS_ORIGINS:
    API_CORS_ORIGINS = ["*"]

TABLE_NAME = "uploaded_data"
MAX_RESULT_ROWS = 500
