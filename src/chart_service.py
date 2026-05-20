from __future__ import annotations

import pandas as pd
import plotly.express as px


def _truncate_label(label: str, max_len: int = 20) -> str:
    if len(label) <= max_len:
        return label
    return f"{label[: max_len - 3]}..."


def render_chart_with_fallback(st, dataframe: pd.DataFrame, chart_type: str, x_col: str, y_col: str) -> None:
    if dataframe.shape[1] <= 1:
        st.error("图表未渲染：当前结果只有 1 列，请检查 CSV 分隔符或编码。")
        st.dataframe(dataframe, use_container_width=True)
        return

    if x_col not in dataframe.columns or y_col not in dataframe.columns:
        st.error("图表未渲染：选择的坐标轴字段不存在。")
        st.dataframe(dataframe, use_container_width=True)
        return

    try:
        if chart_type == "bar":
            fig = px.bar(dataframe, x=x_col, y=y_col)
        elif chart_type == "line":
            fig = px.line(dataframe, x=x_col, y=y_col, markers=True)
        elif chart_type == "scatter":
            fig = px.scatter(dataframe, x=x_col, y=y_col)
        elif chart_type == "area":
            fig = px.area(dataframe, x=x_col, y=y_col)
        else:
            raise ValueError(f"不支持的图表类型：{chart_type}")

        fig.update_layout(
            xaxis_title=_truncate_label(str(x_col), 20),
            yaxis_title=_truncate_label(str(y_col), 20),
        )

        x_unique_count = dataframe[x_col].nunique(dropna=True)
        if x_unique_count > 10:
            fig.update_xaxes(tickangle=45)

        st.plotly_chart(fig, use_container_width=True)
    except Exception as exc:  # noqa: BLE001
        st.warning(f"图表渲染失败，已降级为表格展示。错误：{exc}")
        st.dataframe(dataframe, use_container_width=True)
