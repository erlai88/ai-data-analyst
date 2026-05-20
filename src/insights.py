from __future__ import annotations

import pandas as pd


def quick_insight(df: pd.DataFrame) -> str:
    if df.empty:
        return "Current result is empty."

    lines: list[str] = [f"Returned {len(df)} rows and {len(df.columns)} columns."]
    numeric = df.select_dtypes(include="number")
    non_numeric = [col for col in df.columns if col not in numeric.columns]

    if not numeric.empty:
        stats: list[str] = []
        for col in numeric.columns[:3]:
            stats.append(
                f"{col}: mean {numeric[col].mean():.2f}, max {numeric[col].max():.2f}"
            )
        lines.append("Numeric summary: " + "; ".join(stats))
    if non_numeric:
        cat_col = non_numeric[0]
        top_values = df[cat_col].astype(str).value_counts(dropna=True).head(3).to_dict()
        if top_values:
            lines.append(f"Top values in {cat_col}: {top_values}")
    if numeric.empty and not non_numeric:
        lines.append("No numeric columns in result. Try aggregation questions.")

    return "\n".join(lines)
