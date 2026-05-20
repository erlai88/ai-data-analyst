from __future__ import annotations

import re
from pathlib import Path

import duckdb
import pandas as pd
import streamlit as st

from src.anomaly_service import detect_anomalies
from src.chart_service import render_chart_with_fallback
from src.config import (
    MAX_RESULT_ROWS,
    OPENAI_API_KEY,
    OPENAI_BASE_URL,
    OPENAI_MODEL,
    SILICONFLOW_API_KEY,
    TABLE_NAME,
)
from src.datasource_service import init_datasource_db, list_datasources, save_datasource
from src.db_service import create_db_engine, get_table_schema, load_table_dataframe, test_connection
from src.file_service import upload_file
from src.history_service import init_history_db, list_failed_cases, list_history, save_history
from src.io_utils import build_schema_text
from src.llm_service import LLMService
from src.sql_agent import run_sql_with_meta

st.set_page_config(page_title="AI 数据分析助手", layout="wide")
st.title("AI 数据分析助手")
st.caption("MVP：数据源管理 -> 自然语言问数 -> 自动图表 -> 结构化结论")
with st.expander("当前已实现功能"):
    st.markdown(
        """
        - 文件接入：CSV / Excel 自动解析（分隔符、编码、字段类型识别）
        - 数据库接入：SQLite / MySQL / PostgreSQL 连接测试与表加载
        - 问数分析：自然语言转 SQL、自动修复、SQL 安全守卫
        - 结果展示：图表推荐、异常提示、结构化结论、结果下载
        - 产品能力：历史记录、失败案例复盘、数据源元数据目录
        """
    )


def mask_secret(text: str) -> str:
    return re.sub(r"(sk-[A-Za-z0-9_-]{8})[A-Za-z0-9_-]+", r"\1***", text)


def build_preview_for_llm(dataframe: pd.DataFrame, rows: int = 5) -> str:
    try:
        return dataframe.head(rows).to_csv(index=False)
    except Exception:  # noqa: BLE001
        return ""


def suggest_chart_config(dataframe: pd.DataFrame) -> tuple[str, str, str]:
    all_cols = dataframe.columns.tolist()
    numeric_cols = dataframe.select_dtypes(include="number").columns.tolist()
    datetime_cols = dataframe.select_dtypes(include=["datetime64[ns]", "datetimetz"]).columns.tolist()

    if not all_cols:
        return "bar", "", ""
    if datetime_cols and numeric_cols:
        x_col = datetime_cols[0]
        y_col = next((col for col in numeric_cols if col != x_col), numeric_cols[0])
        return "line", x_col, y_col
    if numeric_cols:
        y_col = numeric_cols[0]
        x_col = next((col for col in all_cols if col != y_col), all_cols[0])
        return "bar", x_col, y_col
    return "bar", all_cols[0], all_cols[0]


def register_dataset(df: pd.DataFrame) -> None:
    conn = st.session_state.conn
    try:
        conn.unregister(TABLE_NAME)
    except Exception:
        pass
    conn.register(TABLE_NAME, df)
    st.session_state.df = df


class UploadProxy:
    def __init__(self, name: str, content: bytes):
        self.name = name
        self._content = content

    def getvalue(self) -> bytes:
        return self._content


if "conn" not in st.session_state:
    st.session_state.conn = duckdb.connect(database=":memory:")
if "df" not in st.session_state:
    st.session_state.df = None
if "dataset_name" not in st.session_state:
    st.session_state.dataset_name = ""
if "last_sql" not in st.session_state:
    st.session_state.last_sql = ""
if "last_result" not in st.session_state:
    st.session_state.last_result = pd.DataFrame()
if "last_repair_count" not in st.session_state:
    st.session_state.last_repair_count = 0
if "last_conclusion" not in st.session_state:
    st.session_state.last_conclusion = {}
if "last_chart_type" not in st.session_state:
    st.session_state.last_chart_type = "bar"
if "last_anomaly_report" not in st.session_state:
    st.session_state.last_anomaly_report = {"summary": "尚未执行分析。", "items": []}
if "last_sql_meta" not in st.session_state:
    st.session_state.last_sql_meta = {}
if "question_input" not in st.session_state:
    st.session_state.question_input = ""
if "auto_submit" not in st.session_state:
    st.session_state.auto_submit = False
if "db_tables" not in st.session_state:
    st.session_state.db_tables = []
if "db_test_message" not in st.session_state:
    st.session_state.db_test_message = ""

init_history_db()
init_datasource_db()

llm = LLMService(
    siliconflow_api_key=SILICONFLOW_API_KEY,
    openai_api_key=OPENAI_API_KEY,
    model=OPENAI_MODEL,
    base_url=OPENAI_BASE_URL,
)
MAX_SQL_ATTEMPTS = 4

with st.sidebar:
    st.header("导航")
    page = st.radio(
        "切换页面",
        ["数据源管理", "问数分析", "历史记录", "异常预警", "系统配置"],
        key="nav_page",
    )
    st.divider()
    st.caption("模型状态")
    if llm.enabled:
        st.success(f"{llm.provider}: {OPENAI_MODEL}")
    else:
        st.warning("未加载 API Key")
    st.caption(f"Base URL: {OPENAI_BASE_URL}")
    if st.session_state.df is not None:
            st.caption(
            f"当前数据集：{st.session_state.dataset_name or 'uploaded_data'} "
            f"（{len(st.session_state.df):,} 行）"
        )


if page == "数据源管理":
    st.subheader("数据源管理")
    upload_tab, db_tab, catalog_tab = st.tabs(
        ["文件上传", "数据库连接", "已登记数据源"]
    )

    def persist_source(name: str, source_type: str, dataframe: pd.DataFrame, config: dict) -> None:
        schema = [
            {
                "name": col,
                "type": str(dataframe[col].dtype),
                "sample": dataframe[col].dropna().astype(str).head(3).tolist(),
            }
            for col in dataframe.columns
        ]
        sample = dataframe.head(10).to_dict(orient="records")
        save_datasource(
            {
                "name": name,
                "source_type": source_type,
                "status": "active",
                "row_count": int(len(dataframe)),
                "col_count": int(len(dataframe.columns)),
                "config": config,
                "schema": schema,
                "sample": sample,
            }
        )

    with upload_tab:
        left, right = st.columns([1, 1])
        with left:
            st.markdown("### 上传 CSV / Excel")
            upload = st.file_uploader("选择文件", type=["csv", "xlsx", "xls"])
            if upload is not None:
                try:
                    df = upload_file(upload)
                    register_dataset(df)
                    st.session_state.dataset_name = upload.name
                    persist_source(
                        name=upload.name,
                        source_type="file",
                        dataframe=df,
                        config={"filename": upload.name, "format": Path(upload.name).suffix.lower()},
                    )
                    st.success(f"加载成功：{len(df):,} 行，{len(df.columns)} 列")
                except Exception as exc:  # noqa: BLE001
                    st.error(f"加载失败：{exc}")

        with right:
            st.markdown("### 快速加载演示数据")
            st.caption("使用内置销售数据进行面试演示。")
            if st.button("Load demo_sales.csv", type="primary"):
                demo_path = Path("data") / "demo_sales.csv"
                if not demo_path.exists():
                    st.error("未找到 data/demo_sales.csv。")
                else:
                    content = demo_path.read_bytes()
                    demo_proxy = UploadProxy("demo_sales.csv", content)
                    df = upload_file(demo_proxy)
                    register_dataset(df)
                    st.session_state.dataset_name = "demo_sales.csv"
                    persist_source(
                        name="demo_sales.csv",
                        source_type="file",
                        dataframe=df,
                        config={"filename": "demo_sales.csv", "format": ".csv"},
                    )
                    st.success(f"演示数据加载成功：{len(df):,} 行，{len(df.columns)} 列")

        if st.session_state.df is not None:
            df = st.session_state.df
            st.markdown("### 数据预览")
            c1, c2, c3 = st.columns(3)
            c1.metric("行数", f"{len(df):,}")
            c2.metric("列数", len(df.columns))
            c3.metric("缺失单元格", int(df.isna().sum().sum()))
            st.dataframe(df.head(30), use_container_width=True)
            with st.expander("字段结构详情"):
                st.code(build_schema_text(df), language="text")

    with db_tab:
        st.markdown("### 连接数据库")
        db_type = st.selectbox("数据库类型", ["sqlite", "mysql", "postgresql"], key="db_type")

        config: dict[str, str] = {"db_type": db_type}
        if db_type == "sqlite":
            sqlite_path = st.text_input(
                "SQLite 文件路径",
                value="data/app_meta.db",
                key="db_sqlite_path",
            )
            config["sqlite_path"] = sqlite_path
        else:
            c1, c2 = st.columns(2)
            config["host"] = c1.text_input("Host", value="127.0.0.1", key="db_host")
            config["port"] = c2.text_input(
                "Port",
                value="3306" if db_type == "mysql" else "5432",
                key="db_port",
            )
            c3, c4 = st.columns(2)
            config["database"] = c3.text_input("数据库名", value="", key="db_database")
            config["username"] = c4.text_input("用户名", value="", key="db_username")
            config["password"] = st.text_input("密码", type="password", value="", key="db_password")

        cc1, cc2 = st.columns(2)
        if cc1.button("测试连接", key="test_connection_btn"):
            try:
                test_result = test_connection(config)
                st.session_state.db_tables = test_result.get("tables", [])
                st.session_state.db_test_message = (
                    f"连接成功，共发现 {len(st.session_state.db_tables)} 张表。"
                )
                st.success(st.session_state.db_test_message)
            except Exception as exc:  # noqa: BLE001
                st.session_state.db_tables = []
                st.session_state.db_test_message = f"连接失败：{exc}"
                st.error(st.session_state.db_test_message)

        table_name = cc2.selectbox(
            "选择要加载的数据表",
            options=st.session_state.db_tables or [""],
            key="db_table_name",
        )

        if st.button("加载选中数据表", type="primary", key="load_table_btn"):
            if not table_name:
                st.warning("请先测试连接并选择数据表。")
            else:
                try:
                    engine = create_db_engine(config)
                    try:
                        df = load_table_dataframe(engine, table_name, limit=5000)
                        schema = get_table_schema(engine, table_name)
                    finally:
                        engine.dispose()

                    register_dataset(df)
                    st.session_state.dataset_name = f"{db_type}:{table_name}"

                    safe_config = dict(config)
                    if "password" in safe_config:
                        safe_config["password"] = "***"
                    safe_config["table"] = table_name
                    persist_source(
                        name=f"{db_type}:{table_name}",
                        source_type="database",
                        dataframe=df,
                        config={**safe_config, "schema": schema},
                    )
                    st.success(
                        f"已加载 {table_name}：{len(df):,} 行，{len(df.columns)} 列"
                    )
                    st.dataframe(df.head(20), use_container_width=True)
                except Exception as exc:  # noqa: BLE001
                    st.error(f"加载数据表失败：{exc}")

    with catalog_tab:
        st.markdown("### 数据源目录")
        sources = list_datasources(limit=200)
        if not sources:
            st.info("暂无数据源元数据，请先上传文件或连接数据库。")
        else:
            catalog_df = pd.DataFrame(
                [
                    {
                        "id": s.get("id"),
                        "创建时间": s.get("created_at"),
                        "名称": s.get("name"),
                        "类型": s.get("source_type"),
                        "行数": s.get("row_count"),
                        "列数": s.get("col_count"),
                        "状态": s.get("status"),
                    }
                    for s in sources
                ]
            )
            st.dataframe(catalog_df, use_container_width=True)
            with st.expander("最新数据源结构详情"):
                latest = sources[0]
                st.write({"名称": latest.get("name"), "配置": latest.get("config_json")})
                st.json(latest.get("schema_json") or [])

elif page == "问数分析":
    st.subheader("自然语言问数分析")
    if st.session_state.df is None:
        st.warning("当前没有可分析的数据集，请先到「数据源管理」加载数据。")
        st.stop()

    df = st.session_state.df
    st.caption(f"当前数据集：{st.session_state.dataset_name or 'uploaded_data'}")

    quick_questions = [
        "各地区销售额对比",
        "最近三个月销售趋势",
        "哪个产品退款率最高",
        "本月销售额环比变化",
    ]
    st.caption("快捷问题")
    qcols = st.columns(4)
    for idx, q in enumerate(quick_questions):
        if qcols[idx].button(q, key=f"qbtn_{idx}"):
            st.session_state.question_input = q
            st.session_state.auto_submit = True
            st.rerun()

    st.text_area(
        "问题输入",
        key="question_input",
        placeholder="例如：最近三个月各地区销售额趋势如何？",
    )
    run_btn = st.button("生成 SQL 并执行", type="primary")
    should_run = run_btn or st.session_state.auto_submit
    if st.session_state.auto_submit:
        st.session_state.auto_submit = False

    question = st.session_state.question_input.strip()
    if should_run:
        if not question:
            st.warning("请输入问题。")
        else:
            preview_text = build_preview_for_llm(df)
            schema_text = build_schema_text(df)
            allowed_columns = df.columns.tolist()
            current_sql = ""
            try:
                with st.spinner("正在生成 SQL 并执行查询..."):
                    sql = llm.generate_sql(
                        question=question,
                        schema_text=schema_text,
                        table_name=TABLE_NAME,
                        preview_text=preview_text,
                        allowed_columns=allowed_columns,
                    )
                    current_sql = sql
                    repair_count = 0
                    result_df = None
                    sql_meta: dict = {}
                    last_error = ""

                    for attempt in range(MAX_SQL_ATTEMPTS):
                        try:
                            result_df, sql_meta = run_sql_with_meta(
                                st.session_state.conn,
                                current_sql,
                                MAX_RESULT_ROWS,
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
                            raise

                    if result_df is None:
                        raise ValueError(last_error or "查询失败：未知错误。")

                    conclusion = llm.generate_conclusion(question, result_df)
                    anomaly_report = detect_anomalies(result_df)

                st.session_state.last_sql = current_sql
                st.session_state.last_result = result_df
                st.session_state.last_repair_count = repair_count
                st.session_state.last_conclusion = conclusion
                st.session_state.last_anomaly_report = anomaly_report
                st.session_state.last_sql_meta = sql_meta

                save_history(
                    {
                        "source_name": st.session_state.dataset_name or "uploaded_data",
                        "question": question,
                        "sql_text": current_sql,
                        "row_count": int(len(result_df)),
                        "repair_count": repair_count,
                        "chart_type": st.session_state.last_chart_type,
                        "summary": str(conclusion.get("summary")),
                        "trend": str(conclusion.get("trend")),
                        "anomaly": str(conclusion.get("anomaly")),
                        "suggestion": str(conclusion.get("suggestion")),
                        "exec_ms": sql_meta.get("exec_ms"),
                        "guard_notes": f"refs={sql_meta.get('table_refs')} cast_rewrite={sql_meta.get('cast_rewrite_applied')}",
                        "status": "success",
                        "error_message": None,
                    }
                )
            except Exception as exc:  # noqa: BLE001
                st.session_state.last_repair_count = 0
                err = mask_secret(str(exc))
                st.error(f"执行失败：{err}")
                save_history(
                    {
                        "source_name": st.session_state.dataset_name or "uploaded_data",
                        "question": question,
                        "sql_text": current_sql,
                        "row_count": 0,
                        "repair_count": 0,
                        "chart_type": st.session_state.last_chart_type,
                        "summary": None,
                        "trend": None,
                        "anomaly": None,
                        "suggestion": None,
                        "exec_ms": None,
                        "guard_notes": None,
                        "status": "failed",
                        "error_message": err,
                    }
                )

    if st.session_state.last_sql:
        st.markdown("### 生成的 SQL")
        st.code(st.session_state.last_sql, language="sql")
    if st.session_state.last_repair_count > 0:
        st.caption(f"已自动修复 SQL {st.session_state.last_repair_count} 次。")
    if st.session_state.last_sql_meta:
        meta = st.session_state.last_sql_meta
        st.caption(
            f"SQL 守卫信息：refs={meta.get('table_refs')} | cast_rewrite={meta.get('cast_rewrite_applied')} | exec_ms={meta.get('exec_ms')}"
        )

    result_df = st.session_state.last_result
    if isinstance(result_df, pd.DataFrame) and not result_df.empty:
        st.markdown("### 查询结果")
        st.dataframe(result_df, use_container_width=True)
        st.download_button(
            "下载结果 CSV",
            data=result_df.to_csv(index=False).encode("utf-8-sig"),
            file_name="query_result.csv",
            mime="text/csv",
        )

        st.markdown("### 可视化图表")
        chart_options = ["bar", "line", "scatter", "area"]
        suggested_chart, suggested_x, suggested_y = suggest_chart_config(result_df)
        all_cols = result_df.columns.tolist()
        numeric_cols = result_df.select_dtypes(include="number").columns.tolist()
        y_pool = numeric_cols if numeric_cols else all_cols
        x_default = all_cols.index(suggested_x) if suggested_x in all_cols else 0
        y_default = y_pool.index(suggested_y) if suggested_y in y_pool else 0
        c1, c2, c3 = st.columns(3)
        chart_type = c1.selectbox("图表类型", chart_options, index=chart_options.index(suggested_chart))
        x_col = c2.selectbox("X 轴", all_cols, index=x_default)
        y_col = c3.selectbox("Y 轴", y_pool, index=y_default)
        st.session_state.last_chart_type = chart_type
        render_chart_with_fallback(st, result_df, chart_type, x_col, y_col)

        st.markdown("### 结构化分析结论")
        conclusion = st.session_state.last_conclusion or {}
        st.metric("核心结论", str(conclusion.get("summary") or "暂无结论"))
        st.info(f"趋势判断：{conclusion.get('trend') or 'N/A'}")
        anomaly_text = conclusion.get("anomaly")
        if anomaly_text and str(anomaly_text).strip().lower() not in {"none", "null", ""}:
            st.warning(f"异常点：{anomaly_text}")
        else:
            st.info("异常点：无")
        st.success(f"建议动作：{conclusion.get('suggestion') or '暂无'}")

elif page == "历史记录":
    st.subheader("分析历史记录")
    records = list_history(limit=200)
    if not records:
        st.info("暂无历史分析记录。")
        st.stop()

    history_df = pd.DataFrame(records)
    view_cols = [
        "id",
        "创建时间",
        "数据源",
        "问题",
        "结果行数",
        "修复次数",
        "执行耗时(ms)",
        "状态",
    ]
    history_df_show = history_df.rename(
        columns={
            "created_at": "创建时间",
            "source_name": "数据源",
            "question": "问题",
            "row_count": "结果行数",
            "repair_count": "修复次数",
            "exec_ms": "执行耗时(ms)",
            "status": "状态",
        }
    )
    st.dataframe(history_df_show[view_cols], use_container_width=True)

    st.markdown("### 最新记录详情")
    latest = records[0]
    st.code(latest.get("sql_text") or "", language="sql")
    st.write(
        {
            "summary": latest.get("summary"),
            "trend": latest.get("trend"),
            "anomaly": latest.get("anomaly"),
            "suggestion": latest.get("suggestion"),
            "执行耗时(ms)": latest.get("exec_ms"),
            "SQL守卫信息": latest.get("guard_notes"),
            "错误信息": latest.get("error_message"),
        }
    )

elif page == "异常预警":
    st.subheader("异常预警")
    current_report = st.session_state.last_anomaly_report or {"summary": "尚未执行分析。", "items": []}
    st.info(current_report.get("summary", "暂无异常报告。"))
    if current_report.get("items"):
        st.dataframe(pd.DataFrame(current_report["items"]), use_container_width=True)
    else:
        st.caption("请先执行一次问数分析后再查看异常信号。")

    st.markdown("### 最近失败案例")
    failed = list_failed_cases(limit=20)
    if failed:
        failed_df = pd.DataFrame(failed).rename(
            columns={
                "created_at": "创建时间",
                "question": "问题",
                "error_message": "错误信息",
            }
        )[["id", "创建时间", "问题", "错误信息"]]
        st.dataframe(failed_df, use_container_width=True)
    else:
        st.success("最近没有失败案例。")

elif page == "系统配置":
    st.subheader("系统配置")
    key_state = "已加载" if llm.enabled else "未加载"
    st.write(
        {
            "模型服务商": llm.provider,
            "模型": OPENAI_MODEL,
            "Base URL": OPENAI_BASE_URL,
            "API Key状态": key_state,
            "内部表名": TABLE_NAME,
            "最大返回行数": MAX_RESULT_ROWS,
        }
    )
    st.markdown("### 启动命令")
    st.code(".\\start.bat", language="powershell")
    st.code(".\\start_api.bat", language="powershell")
    st.caption("你可以通过 /ask 与 /ask-file 在其他内部网站调用本助手。")
