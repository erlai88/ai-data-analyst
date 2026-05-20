from __future__ import annotations

import pandas as pd


def detect_anomalies(df: pd.DataFrame) -> dict:
    if df.empty:
        return {"summary": "No data.", "items": []}

    numeric_cols = df.select_dtypes(include="number").columns.tolist()
    if not numeric_cols:
        return {"summary": "No numeric columns for anomaly detection.", "items": []}

    items: list[dict] = []
    for col in numeric_cols[:5]:
        series = pd.to_numeric(df[col], errors="coerce").dropna()
        if len(series) < 5:
            continue

        mean = float(series.mean())
        std = float(series.std(ddof=0))
        if std <= 0:
            continue

        z = (series - mean) / std
        outliers = series[abs(z) >= 2.5]
        if not outliers.empty:
            items.append(
                {
                    "metric": col,
                    "kind": "zscore_outlier",
                    "count": int(len(outliers)),
                    "max_value": float(outliers.max()),
                    "mean": round(mean, 4),
                    "std": round(std, 4),
                }
            )

        # Rough volatility warning
        if len(series) >= 8:
            pct = series.pct_change().dropna()
            if not pct.empty and float(pct.abs().max()) >= 0.4:
                items.append(
                    {
                        "metric": col,
                        "kind": "high_volatility",
                        "max_pct_change": round(float(pct.abs().max()), 4),
                    }
                )

    if not items:
        return {"summary": "No obvious anomalies detected by current rules.", "items": []}

    return {
        "summary": f"Detected {len(items)} potential anomaly signals.",
        "items": items,
    }
