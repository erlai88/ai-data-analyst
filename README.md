# AI Data Analyst Assistant

![Python](https://img.shields.io/badge/Python-3.11-blue)
![Streamlit](https://img.shields.io/badge/Streamlit-1.56-red)
![Pandas](https://img.shields.io/badge/Pandas-3.0.2-150458)
![Plotly](https://img.shields.io/badge/Plotly-6.7.0-3f4f75)
![SiliconFlow API](https://img.shields.io/badge/LLM-SiliconFlow-00b96b)

Natural-language data analysis app powered by Streamlit + DuckDB + LLM.

You can upload CSV/XLSX files, ask questions in plain language, generate SQL automatically, visualize results, and get structured business conclusions.

## Screenshots
- `[screenshot]` Upload and dataset profile: `docs/screenshots/upload-page.png`
- `[screenshot]` SQL generation and query result: `docs/screenshots/query-result-page.png`
- `[screenshot]` Chart and structured conclusion panel: `docs/screenshots/chart-page.png`

## Quick Start (3 Steps)
1. Install dependencies and create `.env`:
```powershell
cd C:\Users\86195\ai-personal-homepage\ai-data-analyst
copy .env.example .env
```
2. Fill `SILICONFLOW_API_KEY` in `.env`.
3. Start app:
```powershell
.\start.bat
```
Or one-click open:
```powershell
.\open_assistant.bat
```

## Run as API (for other websites)
```powershell
.\start_api.bat
```

API base URL:
- `http://localhost:8000`

Core endpoints:
- `GET /health`
- `POST /ask` (JSON records)
- `POST /ask-file` (multipart file upload)

### Example: `POST /ask`
```json
{
  "question": "Compare sales by region",
  "records": [
    {"date":"2024-01","region":"华东","sales_amount":12000},
    {"date":"2024-01","region":"华南","sales_amount":9000}
  ],
  "max_rows": 200
}
```

### Example: browser `fetch`
```javascript
const resp = await fetch("http://localhost:8000/ask", {
  method: "POST",
  headers: { "Content-Type": "application/json" },
  body: JSON.stringify({
    question: "各地区销售额对比",
    records: dataRows
  })
});
const data = await resp.json();
console.log(data.sql, data.conclusion, data.data);
```

## Core Features
- CSV/XLSX upload with separator/encoding auto-detection.
- NL -> SQL generation with schema-aware prompting.
- SQL safety guard (SELECT/WITH only, forbidden keyword checks).
- Auto SQL repair retry on execution errors.
- Rule-based chart recommendation and safe rendering fallback.
- Structured conclusion output:
  - `summary`
  - `trend`
  - `anomaly`
  - `suggestion`

## Design Highlights
- **Schema constraints**: model is prompted with strict table/column constraints.
- **Security checks**: SQL validation blocks destructive operations.
- **Chart robustness**: one-column/invalid chart scenarios fallback to table.
- **Demo-ready UX**: quick question buttons and one-click startup script.
- **Productized modules**: Data Sources / Analysis / History / Alerts / Settings.
- **Source catalog**: schema/sample metadata persisted for each loaded source.

## Demo Data
Use `data/demo_sales.csv` (100 rows) for interview demos:
- Better sales in East China
- December growth spike
- Product A has highest margin
- One month with abnormal refund rate

## HR Demo Flow (Recommended)
1. Start with `open_assistant.bat`.
2. In **Data Sources**, click **Load demo_sales.csv**.
3. In **Analysis**, click quick questions:
   - `各地区销售额对比`
   - `最近三个月销售趋势`
4. Show:
   - Generated SQL
   - Chart output
   - Structured conclusion
5. Switch to **History** and **Alerts** to show productization and bad-case tracking.

## Troubleshooting
- If API key seems ignored, make sure `.env` is UTF-8 **without BOM**.
- If startup fails due to busy port, close old Streamlit processes and rerun `start.bat`.
