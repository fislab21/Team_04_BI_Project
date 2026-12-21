from pathlib import Path
import duckdb
import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st

# ---------------------------------------------------------
# Page Config & Database Path
# ---------------------------------------------------------
st.set_page_config(
    page_title="DZ Digital Pulse | Team 04 - TEL",
    page_icon="📡",
    layout="wide",
)

DB_PATH = (
    Path(__file__).resolve().parent.parent
    / "data_warehouse_KPIs"
    / "dz_digital_pulse.duckdb"
)
UNLABELED_LANG = "Unlabeled (Pending AI)"


@st.cache_resource
def get_connection(db_path: str) -> duckdb.DuckDBPyConnection:
    return duckdb.connect(db_path, read_only=True)


def run_query(sql: str, params: list | None = None) -> pd.DataFrame:
    con = get_connection(str(DB_PATH))
    cur = con.cursor()
    try:
        if params:
            return cur.execute(sql, params).df()
        return cur.execute(sql).df()
    finally:
        cur.close()


def placeholders(items: list) -> str:
    return ", ".join(["?"] * len(items))


def fmt_pct(value, sample_n: int, decimals: int = 1) -> str:
    if value is None or pd.isna(value) or sample_n == 0:
        return "N/A"
    warn = " ⚠️ (<30)" if sample_n < 30 else ""
    return f"{value:.{decimals}f}%{warn}"


def fmt_signed_pct(value, sample_n: int, decimals: int = 1) -> str:
    if value is None or pd.isna(value) or sample_n == 0:
        return "N/A"
    warn = " ⚠️ (<30)" if sample_n < 30 else ""
    return f"{value:+.{decimals}f}%{warn}"


def build_review_where(
    start_date,
    end_date,
    selected_apps: list[str],
    selected_langs: list[str],
    all_langs: list[str],
    selected_topics: list[str],
) -> tuple[str, list]:
    clauses = ["d.full_date BETWEEN ? AND ?"]
    params: list = [start_date, end_date]

    clauses.append(f"a.app_name IN ({placeholders(selected_apps)})")
    params.extend(selected_apps)

    if len(selected_langs) < len(all_langs):
        clauses.append(
            f"COALESCE(NULLIF(TRIM(r.language), ''), '{UNLABELED_LANG}') "
            f"IN ({placeholders(selected_langs)})"
        )
        params.extend(selected_langs)

    # Use EXISTS so reviews with multiple topics are never duplicated
    if selected_topics:
        clauses.append(
            f"""EXISTS (
                SELECT 1
                FROM bridge_review_topic bt
                JOIN dim_topic dt ON bt.topic_key = dt.topic_key
                WHERE bt.review_id = r.review_id
                  AND dt.topic_name IN ({placeholders(selected_topics)})
            )"""
        )
        params.extend(selected_topics)

    return " AND ".join(clauses), params


# ---------------------------------------------------------
# Verify Warehouse Exists
# ---------------------------------------------------------
if not DB_PATH.exists():
    st.error(
        f"Warehouse file not found at `{DB_PATH}`. "
        "Make sure you pulled `data_warehouse_KPIs/dz_digital_pulse.duckdb`."
    )
    st.stop()

# ---------------------------------------------------------
# Load Metadata for Filters & Data Status
# ---------------------------------------------------------
meta_status = run_query(
    """
    SELECT
        COUNT(*) AS total_rows,
        COUNT(r.sentiment) AS labeled_rows,
        COUNT(*) FILTER (WHERE d.date_key IS NULL) AS missing_date_rows
    FROM fact_reviews r
    LEFT JOIN dim_date d ON r.date_key = d.date_key
    """
)
total_db_reviews = int(meta_status["total_rows"].iloc[0])
labeled_db_reviews = int(meta_status["labeled_rows"].iloc[0])
missing_date_rows = int(meta_status["missing_date_rows"].iloc[0])

bridge_count = int(
    run_query("SELECT COUNT(*) AS c FROM bridge_review_topic")["c"].iloc[0]
)
daily_stats_meta = run_query(
    """
    SELECT
        COUNT(*) AS rows_cnt,
        COUNT(DISTINCT date_key) AS days_cnt
    FROM fact_daily_figures
    """
)
daily_rows_cnt = int(daily_stats_meta["rows_cnt"].iloc[0])
daily_days_cnt = int(daily_stats_meta["days_cnt"].iloc[0])

apps_list = run_query("SELECT app_name FROM dim_app ORDER BY app_name")[
    "app_name"
].tolist()
langs_list = run_query(
    f"""
    SELECT DISTINCT COALESCE(NULLIF(TRIM(language), ''), '{UNLABELED_LANG}') AS lang
    FROM fact_reviews
    ORDER BY lang
    """
)["lang"].tolist()
topics_meta = run_query(
    "SELECT topic_name, topic_category FROM dim_topic ORDER BY topic_category, topic_name"
)
topics_list = topics_meta["topic_name"].tolist()

date_bounds = run_query(
    """
    SELECT MIN(d.full_date) AS min_d, MAX(d.full_date) AS max_d
    FROM fact_reviews r
    JOIN dim_date d ON r.date_key = d.date_key
    """
)
if pd.isna(date_bounds["min_d"].iloc[0]):
    st.warning("`fact_reviews` is empty or has no matching dates in `dim_date`.")
    st.stop()

min_date = pd.to_datetime(date_bounds["min_d"].iloc[0]).date()
max_date = pd.to_datetime(date_bounds["max_d"].iloc[0]).date()

# ---------------------------------------------------------
# Sidebar Filters
# ---------------------------------------------------------
st.sidebar.title("🔍 Filters")

if st.sidebar.button("🔄 Reload Warehouse", width="stretch"):
    st.cache_resource.clear()
    st.cache_data.clear()
    st.rerun()

selected_dates = st.sidebar.date_input(
    "Date Range",
    value=(min_date, max_date),
    min_value=min_date,
    max_value=max_date,
)
selected_apps = st.sidebar.multiselect(
    "Apps (TEL Sector)",
    options=apps_list,
    default=apps_list,
)
selected_langs = st.sidebar.multiselect(
    "Language",
    options=langs_list,
    default=langs_list,
)
selected_topics = st.sidebar.multiselect(
    "Topics (leave empty = All reviews)",
    options=topics_list,
    default=[],
    disabled=(len(topics_list) == 0),
    help="Leaving empty includes reviews that do not yet have assigned topics.",
)

st.sidebar.divider()
default_mode_idx = 0 if labeled_db_reviews > 0 else 1
neg_mode = st.sidebar.radio(
    "Negative Review Definition",
    options=["AI Sentiment (sentiment = 'negative')", "Rating Fallback (rating <= 2)"],
    index=default_mode_idx,
    help="Matches kpis.sql: AI sentiment is primary; rating <= 2 is fallback when AI labels are missing.",
)
use_ai_sentiment = neg_mode.startswith("AI Sentiment")

if use_ai_sentiment:
    neg_cond = "r.sentiment = 'negative'"
    pos_cond = "r.sentiment = 'positive'"
    denom_sql = "NULLIF(COUNT(r.sentiment), 0)"
    sample_col_sql = "COUNT(r.sentiment)"
    neg_label = "Negative (AI Sentiment)"
else:
    neg_cond = "r.rating <= 2"
    pos_cond = "r.rating >= 4"
    denom_sql = "NULLIF(COUNT(*), 0)"
    sample_col_sql = "COUNT(*)"
    neg_label = "Low-Star (Rating <= 2)"

if (
    not isinstance(selected_dates, (list, tuple))
    or len(selected_dates) != 2
    or not selected_apps
    or not selected_langs
):
    st.warning("Select a valid start/end date, at least one app, and at least one language.")
    st.stop()

start_d, end_d = selected_dates
where_sql, where_params = build_review_where(
    start_d, end_d, selected_apps, selected_langs, langs_list, selected_topics
)

# ---------------------------------------------------------
# Header & Data Status Banner
# ---------------------------------------------------------
st.title("📡 DZ Digital Pulse — Telecom Sector (TEL)")
apps_subtitle = " · ".join(apps_list)
st.caption(f"Team 04 Decision Support Dashboard | {apps_subtitle}")

db_ai_cov = (100.0 * labeled_db_reviews / total_db_reviews) if total_db_reviews else 0.0
if labeled_db_reviews == 0:
    st.info(
        "ℹ️ AI enrichment columns (`sentiment`, `language`) are currently empty in the warehouse. "
        "Dashboard defaulted to **Rating <= 2** fallback. Once `ai_enrichment` is loaded, AI views activate automatically."
    )
elif db_ai_cov < 100.0:
    st.caption(
        f"Warehouse AI coverage: **{labeled_db_reviews:,} / {total_db_reviews:,}** reviews labeled "
        f"(**{db_ai_cov:.1f}%**) | Topic links (`bridge_review_topic`): **{bridge_count:,}** | "
        f"Daily store snapshots: **{daily_days_cnt}** days."
    )

if missing_date_rows > 0:
    st.warning(
        f"⚠️ Data check: **{missing_date_rows:,}** reviews in `fact_reviews` have no matching row "
        "in `dim_date` and are excluded from date-filtered views."
    )

# ---------------------------------------------------------
# KPI Row (Filtered)
# ---------------------------------------------------------
kpi_df = run_query(
    f"""
    SELECT
        COUNT(*) AS total_reviews,
        COUNT(r.sentiment) AS ai_labeled_reviews,
        ROUND(AVG(r.rating), 2) AS avg_rating,
        COUNT(*) FILTER (WHERE {pos_cond}) AS pos_cnt,
        COUNT(*) FILTER (WHERE {neg_cond}) AS neg_cnt,
        {sample_col_sql} AS metric_sample_n,
        ROUND(100.0 * COUNT(*) FILTER (WHERE {pos_cond}) / {denom_sql}, 2) AS pos_pct,
        ROUND(100.0 * COUNT(*) FILTER (WHERE {neg_cond}) / {denom_sql}, 2) AS neg_pct,
        ROUND(
            100.0 * (
                COUNT(*) FILTER (WHERE {pos_cond}) - COUNT(*) FILTER (WHERE {neg_cond})
            ) / {denom_sql},
            2
        ) AS net_sentiment,
        COUNT(*) FILTER (
            WHERE r.developer_reply IS NOT NULL AND TRIM(r.developer_reply) <> ''
        ) AS replied_reviews,
        ROUND(
            100.0 * COUNT(*) FILTER (
                WHERE r.developer_reply IS NOT NULL AND TRIM(r.developer_reply) <> ''
            ) / NULLIF(COUNT(*), 0),
            2
        ) AS reply_rate_pct,
        ROUND(
            MEDIAN(
                CASE
                    WHEN r.developer_reply IS NOT NULL AND TRIM(r.developer_reply) <> ''
                         AND r.developer_reply_at IS NOT NULL
                         AND r.developer_reply_at >= r.review_created_at
                    THEN EXTRACT(EPOCH FROM (r.developer_reply_at - r.review_created_at)) / 3600.0
                END
            ),
            2
        ) AS median_reply_hours
    FROM fact_reviews r
    JOIN dim_app a ON r.app_key = a.app_key
    JOIN dim_date d ON r.date_key = d.date_key
    WHERE {where_sql}
    """,
    where_params,
)

row = kpi_df.iloc[0]
total_rev = int(row["total_reviews"])
if total_rev == 0:
    st.info("No reviews match the current filters.")
    st.stop()

ai_labeled_rev = int(row["ai_labeled_reviews"])
metric_n = int(row["metric_sample_n"])

if total_rev < 30:
    st.warning(
        f"⚠️ Small sample warning: only **{total_rev}** reviews match your filters (< 30). "
        "Percentages should be interpreted with caution."
    )
elif use_ai_sentiment and metric_n < 30:
    st.warning(
        f"⚠️ Small AI-labeled sample warning: only **{metric_n}** filtered reviews have AI sentiment (< 30)."
    )

k1, k2, k3, k4, k5 = st.columns(5)
k1.metric(
    "Filtered Reviews",
    f"{total_rev:,}",
    f"AI labeled: {fmt_pct(100.0 * ai_labeled_rev / total_rev, total_rev)}",
    delta_color="off",
)
k2.metric("Average Rating", f"{row['avg_rating']:.2f} / 5")
k3.metric("Net Sentiment", fmt_signed_pct(row["net_sentiment"], metric_n))
k4.metric(neg_label, fmt_pct(row["neg_pct"], metric_n))
median_txt = (
    f"Median reply: {row['median_reply_hours']:.1f}h"
    if pd.notna(row["median_reply_hours"])
    else "Median reply: N/A"
)
k5.metric(
    "Developer Reply Rate",
    fmt_pct(row["reply_rate_pct"], total_rev),
    median_txt,
    delta_color="off",
)

st.divider()

# ---------------------------------------------------------
# Tabs
# ---------------------------------------------------------
tab_trends, tab_topics, tab_store, tab_explorer, tab_olap = st.tabs(
    [
        "📈 Trends & Satisfaction",
        "🔥 Topics & Versions",
        "🏪 Daily Store & Custom KPIs",
        "🔎 Reviews Explorer",
        "🧊 OLAP Operations",
    ]
)

# =========================================================
# TAB 1: Trends, Monthly Satisfaction, Developer Replies
# =========================================================
with tab_trends:
    st.subheader(f"Daily {neg_label} Rate & 7-Day Moving Average")
    trend_mode = st.radio(
        "Display series by:",
        ["Per App (Moving Avg 7d)", "Sector Combined (Daily + Moving Avg 7d)"],
        horizontal=True,
    )

    if trend_mode.startswith("Per App"):
        daily_df = run_query(
            f"""
            WITH daily_sent AS (
                SELECT
                    a.app_name,
                    d.full_date,
                    COUNT(*) AS total_reviews,
                    {sample_col_sql} AS metric_n,
                    COUNT(*) FILTER (WHERE {neg_cond}) AS negative_reviews,
                    100.0 * COUNT(*) FILTER (WHERE {neg_cond}) / {denom_sql} AS negative_rate_pct
                FROM fact_reviews r
                JOIN dim_app a ON r.app_key = a.app_key
                JOIN dim_date d ON r.date_key = d.date_key
                WHERE {where_sql}
                GROUP BY a.app_name, d.full_date
            )
            SELECT
                app_name,
                full_date,
                total_reviews,
                metric_n,
                negative_reviews,
                ROUND(negative_rate_pct, 2) AS negative_rate_pct,
                ROUND(
                    AVG(negative_rate_pct) OVER (
                        PARTITION BY app_name
                        ORDER BY full_date
                        ROWS BETWEEN 6 PRECEDING AND CURRENT ROW
                    ),
                    2
                ) AS ma_7d_negative_rate_pct,
                CASE WHEN metric_n < 30 THEN '⚠️ <30' ELSE 'OK' END AS sample_warning
            FROM daily_sent
            WHERE metric_n > 0
            ORDER BY app_name, full_date
            """,
            where_params,
        )
        if not daily_df.empty:
            fig_trend = px.line(
                daily_df,
                x="full_date",
                y="ma_7d_negative_rate_pct",
                color="app_name",
                hover_data={
                    "negative_rate_pct": True,
                    "metric_n": True,
                    "negative_reviews": True,
                    "sample_warning": True,
                },
                labels={
                    "full_date": "Date",
                    "ma_7d_negative_rate_pct": "7-Day Moving Avg (%)",
                    "app_name": "App",
                    "sample_warning": "Sample",
                },
            )
            fig_trend.update_layout(hovermode="x unified", yaxis_range=[0, 100])
            st.plotly_chart(fig_trend, width="stretch")
            st.caption(
                "7-day moving average matches `kpis.sql` (`ROWS BETWEEN 6 PRECEDING AND CURRENT ROW`). "
                "Hover points to see `<30` sample warnings."
            )
        else:
            st.info("No labeled daily data points for this filter combination.")
    else:
        comb_df = run_query(
            f"""
            WITH daily_all AS (
                SELECT
                    d.full_date,
                    COUNT(*) AS total_reviews,
                    {sample_col_sql} AS metric_n,
                    COUNT(*) FILTER (WHERE {neg_cond}) AS negative_reviews,
                    100.0 * COUNT(*) FILTER (WHERE {neg_cond}) / {denom_sql} AS negative_rate_pct
                FROM fact_reviews r
                JOIN dim_app a ON r.app_key = a.app_key
                JOIN dim_date d ON r.date_key = d.date_key
                WHERE {where_sql}
                GROUP BY d.full_date
            )
            SELECT
                full_date,
                total_reviews,
                metric_n,
                negative_reviews,
                ROUND(negative_rate_pct, 2) AS negative_rate_pct,
                ROUND(
                    AVG(negative_rate_pct) OVER (
                        ORDER BY full_date
                        ROWS BETWEEN 6 PRECEDING AND CURRENT ROW
                    ),
                    2
                ) AS ma_7d_negative_rate_pct,
                CASE WHEN metric_n < 30 THEN '⚠️ <30' ELSE 'OK' END AS sample_warning
            FROM daily_all
            WHERE metric_n > 0
            ORDER BY full_date
            """,
            where_params,
        )
        if not comb_df.empty:
            fig_comb = go.Figure()
            fig_comb.add_trace(
                go.Scatter(
                    x=comb_df["full_date"],
                    y=comb_df["negative_rate_pct"],
                    mode="lines+markers",
                    name="Daily Negative (%)",
                    opacity=0.35,
                    customdata=comb_df[["metric_n", "sample_warning"]],
                    hovertemplate=(
                        "Date: %{x}<br>Daily Neg: %{y:.2f}%<br>"
                        "Sample n: %{customdata[0]} (%{customdata[1]})<extra></extra>"
                    ),
                )
            )
            fig_comb.add_trace(
                go.Scatter(
                    x=comb_df["full_date"],
                    y=comb_df["ma_7d_negative_rate_pct"],
                    mode="lines",
                    name="7-Day Moving Avg (%)",
                    line=dict(width=3, color="#E63946"),
                )
            )
            fig_comb.update_layout(
                xaxis_title="Date",
                yaxis_title="Negative Rate (%)",
                yaxis_range=[0, 100],
                hovermode="x unified",
            )
            st.plotly_chart(fig_comb, width="stretch")
        else:
            st.info("No labeled daily data points for this filter combination.")

    col_m1, col_m2 = st.columns([3, 2])
    with col_m1:
        st.subheader("Monthly Satisfaction & Rank (KPI 1)")
        monthly_df = run_query(
            f"""
            WITH monthly_stats AS (
                SELECT
                    a.app_name,
                    d.year,
                    d.month,
                    d.month_name,
                    COUNT(*) AS total_reviews,
                    COUNT(r.sentiment) AS ai_labeled_reviews,
                    ROUND(AVG(r.rating), 3) AS avg_rating,
                    ROUND(
                        100.0 * COUNT(*) FILTER (WHERE r.sentiment = 'positive')
                        / NULLIF(COUNT(r.sentiment), 0),
                        2
                    ) AS positive_pct,
                    ROUND(
                        100.0 * COUNT(*) FILTER (WHERE r.sentiment = 'negative')
                        / NULLIF(COUNT(r.sentiment), 0),
                        2
                    ) AS negative_pct,
                    ROUND(
                        100.0 * (
                            COUNT(*) FILTER (WHERE r.sentiment = 'positive')
                            - COUNT(*) FILTER (WHERE r.sentiment = 'negative')
                        ) / NULLIF(COUNT(r.sentiment), 0),
                        2
                    ) AS net_sentiment
                FROM fact_reviews r
                JOIN dim_app a ON r.app_key = a.app_key
                JOIN dim_date d ON r.date_key = d.date_key
                WHERE {where_sql}
                GROUP BY a.app_name, d.year, d.month, d.month_name
            )
            SELECT
                year,
                month,
                month_name,
                app_name,
                DENSE_RANK() OVER (
                    PARTITION BY year, month
                    ORDER BY avg_rating DESC, net_sentiment DESC NULLS LAST
                ) AS rating_rank,
                total_reviews,
                ai_labeled_reviews,
                avg_rating,
                positive_pct,
                negative_pct,
                net_sentiment,
                CASE
                    WHEN total_reviews < 30 THEN '⚠️ <30 reviews'
                    WHEN ai_labeled_reviews < 30 THEN '⚠️ <30 AI-labeled'
                    ELSE 'OK'
                END AS sample_warning
            FROM monthly_stats
            ORDER BY year DESC, month DESC, rating_rank
            """,
            where_params,
        )
        st.dataframe(monthly_df, hide_index=True, width="stretch")

    with col_m2:
        st.subheader("Developer Replies (KPI 3)")
        reply_df = run_query(
            f"""
            SELECT
                a.app_name,
                COUNT(*) AS total_reviews,
                COUNT(*) FILTER (
                    WHERE r.developer_reply IS NOT NULL AND TRIM(r.developer_reply) <> ''
                ) AS replied_reviews,
                ROUND(
                    100.0 * COUNT(*) FILTER (
                        WHERE r.developer_reply IS NOT NULL AND TRIM(r.developer_reply) <> ''
                    ) / NULLIF(COUNT(*), 0),
                    2
                ) AS reply_rate_pct,
                ROUND(
                    MEDIAN(
                        CASE
                            WHEN r.developer_reply IS NOT NULL AND TRIM(r.developer_reply) <> ''
                                 AND r.developer_reply_at IS NOT NULL
                                 AND r.developer_reply_at >= r.review_created_at
                            THEN EXTRACT(EPOCH FROM (r.developer_reply_at - r.review_created_at)) / 3600.0
                        END
                    ),
                    2
                ) AS median_reply_time_hours,
                CASE WHEN COUNT(*) < 30 THEN '⚠️ <30' ELSE 'OK' END AS sample_warning
            FROM fact_reviews r
            JOIN dim_app a ON r.app_key = a.app_key
            JOIN dim_date d ON r.date_key = d.date_key
            WHERE {where_sql}
            GROUP BY a.app_name
            ORDER BY reply_rate_pct DESC
            """,
            where_params,
        )
        if not reply_df.empty:
            fig_rep = px.bar(
                reply_df,
                x="app_name",
                y="reply_rate_pct",
                text=reply_df.apply(
                    lambda x: fmt_pct(x["reply_rate_pct"], int(x["total_reviews"])),
                    axis=1,
                ),
                hover_data=["total_reviews", "replied_reviews", "median_reply_time_hours"],
                labels={"app_name": "App", "reply_rate_pct": "Reply Rate (%)"},
            )
            fig_rep.update_traces(textposition="outside")
            fig_rep.update_layout(yaxis_range=[0, 105])
            st.plotly_chart(fig_rep, width="stretch")
            st.dataframe(reply_df, hide_index=True, width="stretch")

# =========================================================
# TAB 2: Heatmap of Topics & Timeline of Versions
# =========================================================
with tab_topics:
    col_t1, col_t2 = st.columns(2)

    with col_t1:
        st.subheader("🔥 Heatmap of Topics by App")
        hm_metric = st.radio(
            "Heatmap value:",
            ["Review Mentions (COUNT DISTINCT)", f"{neg_label} (%)"],
            horizontal=True,
        )
        if bridge_count == 0:
            st.info(
                "No topic links found in `bridge_review_topic` yet. "
                "Once the AI enrichment populates `dim_topic` and `bridge_review_topic`, this heatmap renders automatically."
            )
        else:
            extra_topic_sql = ""
            hm_params = list(where_params)
            if selected_topics:
                extra_topic_sql = f" AND t.topic_name IN ({placeholders(selected_topics)})"
                hm_params.extend(selected_topics)

            hm_df = run_query(
                f"""
                SELECT
                    a.app_name,
                    t.topic_name,
                    COUNT(DISTINCT b.review_id) AS review_mentions,
                    COUNT(DISTINCT b.review_id) FILTER (
                        WHERE {'r.sentiment IS NOT NULL' if use_ai_sentiment else 'TRUE'}
                    ) AS metric_n,
                    ROUND(
                        100.0 * COUNT(DISTINCT b.review_id) FILTER (WHERE {neg_cond})
                        / NULLIF(
                            COUNT(DISTINCT b.review_id) FILTER (
                                WHERE {'r.sentiment IS NOT NULL' if use_ai_sentiment else 'TRUE'}
                            ),
                            0
                        ),
                        1
                    ) AS neg_pct
                FROM bridge_review_topic b
                JOIN fact_reviews r ON b.review_id = r.review_id
                JOIN dim_app a ON r.app_key = a.app_key
                JOIN dim_date d ON r.date_key = d.date_key
                JOIN dim_topic t ON b.topic_key = t.topic_key
                WHERE {where_sql}{extra_topic_sql}
                GROUP BY a.app_name, t.topic_name
                """,
                hm_params,
            )

            if hm_df.empty:
                st.info("No topic mentions match the selected filters.")
            else:
                if hm_metric.startswith("Review Mentions"):
                    piv = hm_df.pivot_table(
                        index="topic_name",
                        columns="app_name",
                        values="review_mentions",
                        aggfunc="sum",
                        fill_value=0,
                    )
                    fig_hm = px.imshow(
                        piv,
                        text_auto=True,
                        aspect="auto",
                        color_continuous_scale="YlOrRd",
                        labels=dict(x="App", y="Topic", color="Distinct Reviews"),
                    )
                else:
                    piv_val = hm_df.pivot_table(
                        index="topic_name",
                        columns="app_name",
                        values="neg_pct",
                        aggfunc="mean",
                    )
                    piv_n = hm_df.pivot_table(
                        index="topic_name",
                        columns="app_name",
                        values="metric_n",
                        aggfunc="sum",
                        fill_value=0,
                    ).reindex(index=piv_val.index, columns=piv_val.columns, fill_value=0)
                    text_matrix = [
                        [
                            fmt_pct(piv_val.iloc[i, j], int(piv_n.iloc[i, j]), 0)
                            if pd.notna(piv_val.iloc[i, j])
                            else "—"
                            for j in range(len(piv_val.columns))
                        ]
                        for i in range(len(piv_val.index))
                    ]
                    fig_hm = go.Figure(
                        data=go.Heatmap(
                            z=piv_val.values,
                            x=piv_val.columns.tolist(),
                            y=piv_val.index.tolist(),
                            text=text_matrix,
                            texttemplate="%{text}",
                            colorscale="RdYlGn_r",
                            zmin=0,
                            zmax=100,
                            colorbar=dict(title="Neg %"),
                        )
                    )
                    fig_hm.update_layout(xaxis_title="App", yaxis_title="Topic")
                st.plotly_chart(fig_hm, width="stretch")

                with st.expander("Top 3 Topics per App & Month (KPI 4)"):
                    top3_df = run_query(
                        f"""
                        WITH topic_counts AS (
                            SELECT
                                a.app_name,
                                d.year,
                                d.month,
                                t.topic_name,
                                COUNT(DISTINCT b.review_id) AS review_mentions,
                                ROW_NUMBER() OVER (
                                    PARTITION BY a.app_name, d.year, d.month
                                    ORDER BY COUNT(DISTINCT b.review_id) DESC, t.topic_name ASC
                                ) AS topic_rank
                            FROM bridge_review_topic b
                            JOIN fact_reviews r ON b.review_id = r.review_id
                            JOIN dim_app a ON r.app_key = a.app_key
                            JOIN dim_date d ON r.date_key = d.date_key
                            JOIN dim_topic t ON b.topic_key = t.topic_key
                            WHERE {where_sql}{extra_topic_sql}
                            GROUP BY a.app_name, d.year, d.month, t.topic_name
                        )
                        SELECT year, month, app_name, topic_rank, topic_name, review_mentions
                        FROM topic_counts
                        WHERE topic_rank <= 3
                        ORDER BY year DESC, month DESC, app_name, topic_rank
                        """,
                        hm_params,
                    )
                    st.dataframe(top3_df, hide_index=True, width="stretch")

    with col_t2:
        st.subheader("🚀 Timeline of Versions")
        min_ver_reviews = st.slider(
            "Minimum reviews per version",
            min_value=1,
            max_value=50,
            value=5,
            help="Increase to hide rare or old patch versions.",
        )
        ver_params = list(where_params) + [min_ver_reviews]
        ver_df = run_query(
            f"""
            SELECT
                a.app_name,
                TRIM(r.app_version) AS app_version,
                MIN(d.full_date) AS first_seen,
                MAX(d.full_date) AS last_seen,
                COUNT(*) AS total_reviews,
                {sample_col_sql} AS metric_n,
                ROUND(AVG(r.rating), 2) AS avg_rating,
                ROUND(100.0 * COUNT(*) FILTER (WHERE {neg_cond}) / {denom_sql}, 1) AS neg_pct,
                CASE WHEN {sample_col_sql} < 30 THEN '⚠️ <30' ELSE 'OK' END AS sample_warning
            FROM fact_reviews r
            JOIN dim_app a ON r.app_key = a.app_key
            JOIN dim_date d ON r.date_key = d.date_key
            WHERE {where_sql}
              AND r.app_version IS NOT NULL
              AND TRIM(r.app_version) <> ''
              AND LOWER(TRIM(r.app_version)) <> 'n/a'
            GROUP BY a.app_name, TRIM(r.app_version)
            HAVING COUNT(*) >= ?
            ORDER BY a.app_name, first_seen
            """,
            ver_params,
        )
        if ver_df.empty:
            st.info("No app versions meet the selected filters / threshold.")
        else:
            ver_plot = ver_df.dropna(subset=["neg_pct"])
            if ver_plot.empty:
                st.info("No labeled reviews for the displayed versions.")
            else:
                fig_ver = px.scatter(
                    ver_plot,
                    x="first_seen",
                    y="app_name",
                    size="total_reviews",
                    color="neg_pct",
                    text="app_version",
                    range_color=[0, 100],
                    color_continuous_scale="RdYlGn_r",
                    hover_data={
                        "app_version": True,
                        "first_seen": True,
                        "last_seen": True,
                        "total_reviews": True,
                        "avg_rating": True,
                        "neg_pct": True,
                        "sample_warning": True,
                    },
                    labels={
                        "first_seen": "First Seen in Reviews",
                        "app_name": "App",
                        "neg_pct": "Neg (%)",
                        "sample_warning": "Sample",
                    },
                )
                fig_ver.update_traces(textposition="top center")
                st.plotly_chart(fig_ver, width="stretch")
            with st.expander("Version Details Table"):
                st.dataframe(ver_df, hide_index=True, width="stretch")

# =========================================================
# TAB 3: Daily Store Figures & Custom Sector KPIs
# =========================================================
with tab_store:
    st.caption(
        "Note: Store-level daily figures (`fact_daily_figures`) are filtered by **Date Range** and **Apps** only "
        "(language and topic filters do not apply to total installs or star histograms)."
    )
    store_params = [start_d, end_d] + selected_apps

    if daily_rows_cnt == 0:
        st.info("`fact_daily_figures` is currently empty.")
    else:
        st.subheader("Fair Comparison: Negative / Low-Star Reviews per 100,000 Installs (KPI 5)")
        fair_df = run_query(
            f"""
            WITH daily_neg AS (
                SELECT
                    r.app_key,
                    r.date_key,
                    COUNT(*) FILTER (WHERE r.sentiment = 'negative') AS negative_reviews_ai,
                    COUNT(*) FILTER (WHERE r.rating <= 2) AS low_star_reviews_fallback
                FROM fact_reviews r
                GROUP BY r.app_key, r.date_key
            )
            SELECT
                a.app_name,
                d.full_date,
                f.installs,
                COALESCE(n.negative_reviews_ai, 0) AS negative_reviews_ai,
                COALESCE(n.low_star_reviews_fallback, 0) AS low_star_reviews_fallback,
                ROUND(100000.0 * COALESCE(n.negative_reviews_ai, 0) / NULLIF(f.installs, 0), 4) AS neg_per_100k_ai,
                ROUND(100000.0 * COALESCE(n.low_star_reviews_fallback, 0) / NULLIF(f.installs, 0), 4) AS low_star_per_100k
            FROM fact_daily_figures f
            JOIN dim_app a ON f.app_key = a.app_key
            JOIN dim_date d ON f.date_key = d.date_key
            LEFT JOIN daily_neg n ON f.app_key = n.app_key AND f.date_key = n.date_key
            WHERE d.full_date BETWEEN ? AND ?
              AND a.app_name IN ({placeholders(selected_apps)})
            ORDER BY d.full_date, a.app_name
            """,
            store_params,
        )
        if fair_df.empty:
            st.info("No `fact_daily_figures` snapshots within the selected date range.")
        else:
            y_fair = "neg_per_100k_ai" if use_ai_sentiment else "low_star_per_100k"
            fig_fair = px.line(
                fair_df,
                x="full_date",
                y=y_fair,
                color="app_name",
                markers=True,
                labels={
                    "full_date": "Date",
                    y_fair: "Complaints per 100k Installs",
                    "app_name": "App",
                },
            )
            st.plotly_chart(fig_fair, width="stretch")
            st.dataframe(fair_df, hide_index=True, width="stretch")

        st.subheader("Daily Installs & New Installs (Semi-Additive Measure)")
        inst_df = run_query(
            f"""
            SELECT
                a.app_name,
                d.full_date,
                f.installs,
                f.installs - LAG(f.installs) OVER (
                    PARTITION BY f.app_key ORDER BY d.full_date
                ) AS daily_new_installs,
                f.total_ratings,
                ROUND(
                    (
                        1.0 * f.star_1_count + 2.0 * f.star_2_count + 3.0 * f.star_3_count
                        + 4.0 * f.star_4_count + 5.0 * f.star_5_count
                    ) / NULLIF(
                        f.star_1_count + f.star_2_count + f.star_3_count
                        + f.star_4_count + f.star_5_count,
                        0
                    ),
                    3
                ) AS weighted_rating_from_histogram,
                ROUND(f.average_score, 3) AS store_average_score,
                f.app_version
            FROM fact_daily_figures f
            JOIN dim_app a ON f.app_key = a.app_key
            JOIN dim_date d ON f.date_key = d.date_key
            WHERE d.full_date BETWEEN ? AND ?
              AND a.app_name IN ({placeholders(selected_apps)})
            ORDER BY d.full_date, a.app_name
            """,
            store_params,
        )
        if not inst_df.empty:
            st.dataframe(inst_df, hide_index=True, width="stretch")

    col_c1, col_c2 = st.columns(2)
    with col_c1:
        st.subheader("High-Impact Complaints: likes ≥ 5 (KPI 6B)")
        hi_df = run_query(
            f"""
            SELECT
                a.app_name,
                COUNT(*) FILTER (WHERE {neg_cond}) AS negative_reviews,
                COUNT(*) FILTER (WHERE {neg_cond} AND r.likes >= 5) AS high_like_negative_reviews,
                ROUND(
                    100.0 * COUNT(*) FILTER (WHERE {neg_cond} AND r.likes >= 5)
                    / NULLIF(COUNT(*) FILTER (WHERE {neg_cond}), 0),
                    2
                ) AS high_like_neg_share_pct,
                CASE
                    WHEN COUNT(*) FILTER (WHERE {neg_cond}) < 30 THEN '⚠️ <30'
                    ELSE 'OK'
                END AS sample_warning
            FROM fact_reviews r
            JOIN dim_app a ON r.app_key = a.app_key
            JOIN dim_date d ON r.date_key = d.date_key
            WHERE {where_sql}
            GROUP BY a.app_name
            ORDER BY high_like_neg_share_pct DESC NULLS LAST
            """,
            where_params,
        )
        st.dataframe(hi_df, hide_index=True, width="stretch")

    with col_c2:
        st.subheader("AI Coverage Rate (KPI 6C)")
        cov_df = run_query(
            f"""
            SELECT
                a.app_name,
                COUNT(*) AS total_reviews,
                COUNT(r.sentiment) AS labeled_reviews,
                ROUND(100.0 * COUNT(r.sentiment) / NULLIF(COUNT(*), 0), 2) AS ai_coverage_pct,
                CASE WHEN COUNT(*) < 30 THEN '⚠️ <30' ELSE 'OK' END AS sample_warning
            FROM fact_reviews r
            JOIN dim_app a ON r.app_key = a.app_key
            JOIN dim_date d ON r.date_key = d.date_key
            WHERE {where_sql}
            GROUP BY a.app_name
            ORDER BY ai_coverage_pct DESC, a.app_name
            """,
            where_params,
        )
        st.dataframe(cov_df, hide_index=True, width="stretch")

# =========================================================
# TAB 4: Reviews Explorer (No SQL Needed)
# =========================================================
with tab_explorer:
    st.subheader("🔎 Search & Inspect Filtered Reviews")
    c_s1, c_s2, c_s3 = st.columns([3, 1, 1])
    search_kw = c_s1.text_input(
        "Keyword inside review text",
        placeholder="e.g. login, sms, 4G, réseau, تحديث...",
    )
    rating_filter = c_s2.multiselect("Stars", [1, 2, 3, 4, 5], default=[1, 2, 3, 4, 5])
    sort_by = c_s3.selectbox("Sort by", ["Most Liked", "Newest", "Lowest Rating"])

    if not rating_filter:
        st.warning("Select at least one star rating.")
    else:
        exp_clauses = [where_sql]
        exp_params = list(where_params)

        exp_clauses.append(f"r.rating IN ({placeholders(rating_filter)})")
        exp_params.extend(rating_filter)

        if search_kw.strip():
            exp_clauses.append("LOWER(r.review_text) LIKE ?")
            exp_params.append(f"%{search_kw.strip().lower()}%")

        order_map = {
            "Most Liked": "r.likes DESC, d.full_date DESC",
            "Newest": "d.full_date DESC, r.review_created_at DESC",
            "Lowest Rating": "r.rating ASC, r.likes DESC",
        }
        exp_df = run_query(
            f"""
            SELECT
                d.full_date AS date,
                a.app_name AS app,
                r.rating,
                COALESCE(r.sentiment, 'pending') AS sentiment,
                COALESCE(r.language, 'pending') AS language,
                r.app_version AS version,
                r.likes,
                r.review_text,
                r.developer_reply
            FROM fact_reviews r
            JOIN dim_app a ON r.app_key = a.app_key
            JOIN dim_date d ON r.date_key = d.date_key
            WHERE {" AND ".join(exp_clauses)}
            ORDER BY {order_map[sort_by]}
            LIMIT 200
            """,
            exp_params,
        )
        st.caption(f"Showing up to 200 rows ({len(exp_df)} returned).")
        st.dataframe(exp_df, hide_index=True, width="stretch")

# =========================================================
# TAB 5: OLAP Operations Demo
# =========================================================
with tab_olap:
    st.subheader("🧊 Interactive OLAP Operations")
    op = st.selectbox(
        "Choose operation:",
        ["Roll-up", "Drill-down", "Slice", "Dice", "Pivot"],
    )

    if op == "Roll-up":
        st.caption(
            "Aggregation across hierarchy: Month → Year → App → Grand Total (`GROUP BY ROLLUP`)."
        )
        df_olap = run_query(
            """
            WITH rolled AS (
                SELECT
                    a.app_name AS raw_app,
                    d.year AS raw_year,
                    d.month AS raw_month,
                    COUNT(*) AS total_reviews,
                    ROUND(AVG(r.rating), 2) AS avg_rating
                FROM fact_reviews r
                JOIN dim_app a ON r.app_key = a.app_key
                JOIN dim_date d ON r.date_key = d.date_key
                GROUP BY ROLLUP (a.app_name, d.year, d.month)
            )
            SELECT
                COALESCE(raw_app, 'ALL APPS') AS app_name,
                COALESCE(CAST(raw_year AS VARCHAR), 'ALL YEARS') AS year,
                COALESCE(LPAD(CAST(raw_month AS VARCHAR), 2, '0'), 'ALL MONTHS') AS month,
                total_reviews,
                avg_rating
            FROM rolled
            ORDER BY raw_app NULLS LAST, raw_year NULLS LAST, raw_month NULLS LAST
            """
        )
        st.dataframe(df_olap, hide_index=True, width="stretch")

    elif op == "Drill-down":
        months_avail = run_query(
            """
            SELECT DISTINCT d.year, d.month
            FROM fact_reviews r
            JOIN dim_date d ON r.date_key = d.date_key
            ORDER BY d.year DESC, d.month DESC
            """
        )
        options_ym = [f"{int(r.year)}-{int(r.month):02d}" for r in months_avail.itertuples()]
        pick_ym = st.selectbox("Select Month to drill down to Daily level:", options_ym)
        y_sel, m_sel = map(int, pick_ym.split("-"))
        df_dd = run_query(
            """
            SELECT
                a.app_name,
                d.full_date,
                COUNT(*) AS reviews_count,
                ROUND(AVG(r.rating), 2) AS avg_rating,
                COUNT(*) FILTER (WHERE r.rating <= 2) AS low_star_reviews
            FROM fact_reviews r
            JOIN dim_app a ON r.app_key = a.app_key
            JOIN dim_date d ON r.date_key = d.date_key
            WHERE d.year = ? AND d.month = ?
            GROUP BY a.app_name, d.full_date
            ORDER BY d.full_date, a.app_name
            """,
            [y_sel, m_sel],
        )
        st.dataframe(df_dd, hide_index=True, width="stretch")

    elif op == "Slice":
        slice_app = st.selectbox("Fix 1 dimension (App):", apps_list)
        df_sl = run_query(
            """
            SELECT
                d.year,
                d.month,
                COUNT(*) AS total_reviews,
                ROUND(AVG(r.rating), 2) AS avg_rating
            FROM fact_reviews r
            JOIN dim_app a ON r.app_key = a.app_key
            JOIN dim_date d ON r.date_key = d.date_key
            WHERE a.app_name = ?
            GROUP BY d.year, d.month
            ORDER BY d.year, d.month
            """,
            [slice_app],
        )
        st.dataframe(df_sl, hide_index=True, width="stretch")

    elif op == "Dice":
        c1, c2, c3 = st.columns(3)
        dice_apps = c1.multiselect("Apps:", apps_list, default=apps_list[:2])
        dice_years = sorted(
            run_query(
                "SELECT DISTINCT d.year FROM dim_date d JOIN fact_reviews r ON d.date_key = r.date_key"
            )["year"].tolist()
        )
        pick_years = c2.multiselect("Years:", dice_years, default=dice_years[-1:])
        dice_ratings = c3.multiselect("Ratings:", [1, 2, 3, 4, 5], default=[1, 2])
        if dice_apps and pick_years and dice_ratings:
            df_dc = run_query(
                f"""
                SELECT
                    a.app_name,
                    d.year,
                    d.month,
                    r.rating,
                    COUNT(*) AS review_count
                FROM fact_reviews r
                JOIN dim_app a ON r.app_key = a.app_key
                JOIN dim_date d ON r.date_key = d.date_key
                WHERE a.app_name IN ({placeholders(dice_apps)})
                  AND d.year IN ({placeholders(pick_years)})
                  AND r.rating IN ({placeholders(dice_ratings)})
                GROUP BY a.app_name, d.year, d.month, r.rating
                ORDER BY d.year, d.month, a.app_name, r.rating
                """,
                dice_apps + pick_years + dice_ratings,
            )
            st.dataframe(df_dc, hide_index=True, width="stretch")
        else:
            st.info("Pick at least one value in each filter.")

    else:  # Pivot
        piv_metric = st.radio("Pivot metric:", ["Average Rating", "Review Count"], horizontal=True)
        df_base = run_query(
            """
            SELECT
                a.app_name,
                CAST(d.year AS VARCHAR) || '-' || LPAD(CAST(d.month AS VARCHAR), 2, '0') AS year_month,
                COUNT(*) AS total_reviews,
                ROUND(AVG(r.rating), 2) AS avg_rating
            FROM fact_reviews r
            JOIN dim_app a ON r.app_key = a.app_key
            JOIN dim_date d ON r.date_key = d.date_key
            GROUP BY a.app_name, d.year, d.month
            ORDER BY year_month
            """
        )
        if not df_base.empty:
            val_col = "avg_rating" if piv_metric == "Average Rating" else "total_reviews"
            piv_df = df_base.pivot_table(
                index="app_name",
                columns="year_month",
                values=val_col,
                aggfunc="mean" if val_col == "avg_rating" else "sum",
            )
            st.dataframe(piv_df, width="stretch")