from __future__ import annotations

import re
from pathlib import Path

import duckdb
import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
from plotly.subplots import make_subplots
import streamlit as st

# ---------------------------------------------------------
# Page Config & Database Path
# ---------------------------------------------------------
st.set_page_config(
    page_title="DZ Digital Pulse | Telecom Apps Analytics",
    page_icon="📡",
    layout="wide",
    initial_sidebar_state="expanded",
)

DB_PATH = (
    Path(__file__).resolve().parent.parent
    / "data_warehouse_KPIs"
    / "dz_digital_pulse.duckdb"
)

APP_DISPLAY_MAP = {
    "Djezzy": "Djezzy",
    "My Ooredoo Algeria": "Ooredoo",
    "MobilisCare": "Mobilis",
    "MY IDOOM": "MY IDOOM",
}
APP_ORDER = ["Djezzy", "Ooredoo", "Mobilis", "MY IDOOM"]
UNLABELED_LANG = "Unlabeled (Pending AI)"


# ---------------------------------------------------------
# Database Helpers
# ---------------------------------------------------------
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


def display_app_name(raw_name: str) -> str:
    return APP_DISPLAY_MAP.get(raw_name, raw_name)


def parse_version_tuple(version_str: str) -> tuple[int, int, int]:
    nums = [int(n) for n in re.findall(r"\d+", str(version_str))]
    while len(nums) < 3:
        nums.append(0)
    return (nums[0], nums[1], nums[2])


def format_version_label(version_str: str) -> str:
    v = str(version_str).strip()
    if not v:
        return "v0.0"
    return v if v.lower().startswith("v") else f"v{v}"


def choose_time_granularity(start_d, end_d) -> tuple[str, str, str]:
    """Return (duckdb_trunc_unit, strftime_fmt, human_label) for clean readable charts."""
    span_days = (end_d - start_d).days
    if span_days <= 35:
        return "day", "%b %d", "Daily"
    if span_days <= 120:
        return "week", "%b %d", "Weekly"
    return "month", "%b %Y", "Monthly"


def render_html(html: str, target=st) -> None:
    """Render raw HTML without triggering CommonMark 4-space code blocks."""
    cleaned = "\n".join(line.strip() for line in html.splitlines() if line.strip())
    target.markdown(cleaned, unsafe_allow_html=True)


# ---------------------------------------------------------
# Custom CSS Styling (Matches Reference UI)
# ---------------------------------------------------------
def inject_custom_css() -> None:
    render_html(
        """
        <style>
        @import url('https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700;800&display=swap');

        html, body, [class*="css"] {
            font-family: 'Inter', 'Segoe UI', -apple-system, BlinkMacSystemFont, sans-serif;
        }

        /* Main Canvas */
        .stApp {
            background-color: #eef1f6;
            color: #1e293b;
        }

        /* Hide default Streamlit chrome & floating Deploy toolbar */
        #MainMenu,
        footer,
        [data-testid="stDecoration"],
        [data-testid="stToolbar"],
        [data-testid="stAppDeployButton"],
        .stAppDeployButton {
            display: none !important;
        }
        header[data-testid="stHeader"] {
            background: transparent !important;
            height: 0.75rem !important;
        }

        [data-testid="stMainBlockContainer"] {
            padding-top: 0.65rem !important;
            padding-bottom: 1.1rem !important;
            padding-left: 1.6rem !important;
            padding-right: 1.6rem !important;
            max-width: 100% !important;
        }
        [data-testid="stMainBlockContainer"] [data-testid="stVerticalBlock"] {
            gap: 0.6rem !important;
        }

        /* Dark Navy Sidebar */
        section[data-testid="stSidebar"] {
            background: linear-gradient(180deg, #1d3b66 0%, #162f53 60%, #122746 100%) !important;
            width: 245px !important;
            min-width: 245px !important;
            max-width: 245px !important;
            border-right: none !important;
        }
        section[data-testid="stSidebar"] > div:first-child {
            padding: 0 !important;
            height: 100vh !important;
            overflow: hidden !important;
        }
        section[data-testid="stSidebar"] [data-testid="stSidebarContent"] {
            padding: 0 !important;
            height: 100vh !important;
            display: flex !important;
            flex-direction: column !important;
        }
        section[data-testid="stSidebar"] [data-testid="stSidebarHeader"] {
            padding: 0.45rem 0.65rem 0 0.65rem !important;
            min-height: 0 !important;
            height: 1.8rem !important;
        }
        section[data-testid="stSidebar"] [data-testid="stSidebarHeader"] button {
            color: rgba(255, 255, 255, 0.7) !important;
        }
        section[data-testid="stSidebar"] [data-testid="stSidebarUserContent"] {
            padding: 0 !important;
            flex: 1 1 auto !important;
            display: flex !important;
            flex-direction: column !important;
        }
        section[data-testid="stSidebar"] [data-testid="stVerticalBlock"] {
            gap: 0 !important;
            height: 100% !important;
        }
        section[data-testid="stSidebar"] .stMarkdown {
            height: 100% !important;
        }

        .sidebar-shell {
            display: flex;
            flex-direction: column;
            justify-content: space-between;
            align-items: center;
            height: calc(100vh - 2.2rem);
            width: 100%;
            color: #ffffff;
            text-align: center;
            box-sizing: border-box;
            padding-top: 0.6rem;
        }
        .sidebar-top {
            padding: 0 1.2rem;
            display: flex;
            flex-direction: column;
            align-items: center;
            width: 100%;
        }
        .sidebar-brand-title {
            font-size: 1.38rem;
            font-weight: 800;
            letter-spacing: 0.04em;
            line-height: 1.18;
            color: #ffffff;
            margin-top: 0.65rem;
            margin-bottom: 0.55rem;
        }
        .sidebar-brand-sub {
            font-size: 0.84rem;
            font-weight: 400;
            line-height: 1.42;
            color: #d3e0ef;
            margin: 0;
        }
        .sidebar-divider {
            width: 78%;
            height: 1px;
            background: rgba(255, 255, 255, 0.22);
            margin: 1.4rem auto 0 auto;
        }
        .sidebar-middle {
            padding: 0 1.35rem;
            display: flex;
            flex-direction: column;
            align-items: center;
            margin-top: 1.4rem;
            margin-bottom: auto;
        }
        .sidebar-tagline {
            font-size: 0.85rem;
            font-weight: 400;
            line-height: 1.5;
            color: #dce7f5;
            margin-top: 1.15rem;
        }
        .sidebar-skyline {
            width: calc(100% + 2rem);
            margin-left: -1rem;
            margin-right: -1rem;
            line-height: 0;
            margin-top: auto;
            overflow: hidden;
        }

        /* Top Filter Widgets */
        div[data-testid="stDateInput"] label,
        div[data-testid="stSelectbox"] label {
            font-size: 0.84rem !important;
            font-weight: 600 !important;
            color: #1e293b !important;
            margin-bottom: 0.25rem !important;
        }
        div[data-testid="stDateInput"] label p,
        div[data-testid="stSelectbox"] label p {
            font-size: 0.84rem !important;
            font-weight: 600 !important;
            color: #1e293b !important;
        }
        div[data-testid="stDateInput"] > div > div,
        div[data-testid="stSelectbox"] > div > div {
            background-color: #ffffff !important;
            border: 1px solid #d2dbe6 !important;
            border-radius: 8px !important;
            box-shadow: 0 1px 2px rgba(15, 23, 42, 0.04) !important;
            min-height: 38px !important;
            color: #1e293b !important;
        }
        div[data-testid="stDateInput"] input {
            font-size: 0.86rem !important;
            color: #1e293b !important;
            font-weight: 500 !important;
        }

        /* KPI Strip */
        .kpi-strip {
            display: grid;
            grid-template-columns: repeat(4, 1fr);
            background: #f8fafc;
            border: 1px solid #dde4ee;
            border-radius: 10px;
            box-shadow: 0 1px 3px rgba(15, 23, 42, 0.04);
            margin: 0.35rem 0 0.75rem 0;
            overflow: hidden;
        }
        .kpi-item {
            display: flex;
            align-items: center;
            gap: 0.9rem;
            padding: 0.9rem 1.25rem;
            background: #ffffff;
            position: relative;
        }
        .kpi-item:not(:last-child)::after {
            content: "";
            position: absolute;
            right: 0;
            top: 20%;
            height: 60%;
            width: 1px;
            background: #e5ebf3;
        }
        .kpi-icon {
            flex-shrink: 0;
            display: flex;
            align-items: center;
            justify-content: center;
        }
        .kpi-text {
            display: flex;
            flex-direction: column;
            min-width: 0;
        }
        .kpi-label {
            font-size: 0.84rem;
            font-weight: 500;
            color: #475569;
            line-height: 1.25;
            white-space: nowrap;
        }
        .kpi-value {
            font-size: 1.72rem;
            font-weight: 700;
            color: #1a365d;
            line-height: 1.22;
            letter-spacing: -0.02em;
            margin-top: 0.1rem;
            white-space: nowrap;
        }
        .kpi-value-neg {
            color: #c85247;
        }

        /* Chart Cards via st.container(border=True) */
        div[data-testid="stVerticalBlockBorderWrapper"] {
            background-color: #ffffff !important;
            border: 1px solid #dce3ec !important;
            border-radius: 10px !important;
            box-shadow: 0 1px 3px rgba(15, 23, 42, 0.04) !important;
            padding: 0.75rem 1.0rem 0.45rem 1.0rem !important;
        }

        .card-header {
            display: flex;
            justify-content: space-between;
            align-items: center;
            flex-wrap: wrap;
            gap: 0.5rem;
            margin-bottom: 0.25rem;
        }
        .card-title-group {
            display: flex;
            align-items: center;
            gap: 0.5rem;
        }
        .card-title {
            font-size: 0.96rem;
            font-weight: 700;
            color: #1a365d;
            letter-spacing: -0.01em;
        }
        .card-badge {
            font-size: 0.7rem;
            font-weight: 500;
            color: #64748b;
            background: #f1f5f9;
            border: 1px solid #e2e8f0;
            border-radius: 999px;
            padding: 0.08rem 0.5rem;
        }
        .card-legend {
            display: flex;
            align-items: center;
            gap: 0.95rem;
            font-size: 0.78rem;
            color: #475569;
            font-weight: 500;
        }
        .legend-item {
            display: inline-flex;
            align-items: center;
            gap: 0.35rem;
        }
        .legend-dot {
            width: 8px;
            height: 8px;
            border-radius: 50%;
            display: inline-block;
        }
        .legend-line-circle {
            display: inline-flex;
            align-items: center;
        }
        .legend-bar {
            width: 10px;
            height: 10px;
            border-radius: 2px;
            display: inline-block;
        }

        /* Subtle Expander for Secondary BI Tools */
        div[data-testid="stExpander"] {
            background: #ffffff;
            border: 1px solid #dce3ec;
            border-radius: 10px;
            margin-top: 0.75rem;
        }
        div[data-testid="stExpander"] summary {
            font-size: 0.86rem;
            font-weight: 600;
            color: #334155;
        }
        code {
            background-color: #e8eef5 !important;
            color: #1a365d !important;
            padding: 0.08rem 0.35rem !important;
            border-radius: 4px !important;
        }

        /* Responsive KPI Strip on narrow screens */
        @media (max-width: 980px) {
            .kpi-strip {
                grid-template-columns: repeat(2, 1fr);
            }
        }
        </style>
        """
    )


def render_sidebar() -> None:
    sidebar_html = """
    <div class="sidebar-shell">
        <div class="sidebar-top">
            <svg width="42" height="36" viewBox="0 0 42 36" fill="none" xmlns="http://www.w3.org/2000/svg">
                <rect x="2" y="24" width="7" height="10" rx="1.5" fill="#FFFFFF"/>
                <rect x="12" y="18" width="7" height="16" rx="1.5" fill="#FFFFFF"/>
                <rect x="22" y="11" width="7" height="23" rx="1.5" fill="#FFFFFF"/>
                <rect x="32" y="3" width="7" height="31" rx="1.5" fill="#FFFFFF"/>
            </svg>
            <div class="sidebar-brand-title">DZ DIGITAL<br/>PULSE</div>
            <p class="sidebar-brand-sub">Telecom Apps —<br/>Customer Reviews<br/>Analytics</p>
            <div class="sidebar-divider"></div>
        </div>

        <div class="sidebar-middle">
            <svg width="70" height="70" viewBox="0 0 72 72" fill="none" xmlns="http://www.w3.org/2000/svg">
                <!-- Outer Signal Waves -->
                <path d="M18 14C11.5 20.5 11.5 31.5 18 38" stroke="#FFFFFF" stroke-width="2.6" stroke-linecap="round"/>
                <path d="M54 14C60.5 20.5 60.5 31.5 54 38" stroke="#FFFFFF" stroke-width="2.6" stroke-linecap="round"/>
                <!-- Inner Signal Waves -->
                <path d="M24 19.5C20.5 23 20.5 29 24 32.5" stroke="#FFFFFF" stroke-width="2.6" stroke-linecap="round"/>
                <path d="M48 19.5C51.5 23 51.5 29 48 32.5" stroke="#FFFFFF" stroke-width="2.6" stroke-linecap="round"/>
                <!-- Emitter Dot -->
                <circle cx="36" cy="26" r="3.4" fill="#FFFFFF"/>
                <!-- Tower Structure -->
                <path d="M36 29.5L23.5 63" stroke="#FFFFFF" stroke-width="2.8" stroke-linecap="round"/>
                <path d="M36 29.5L48.5 63" stroke="#FFFFFF" stroke-width="2.8" stroke-linecap="round"/>
                <!-- Cross Braces -->
                <path d="M31.8 41H40.2" stroke="#FFFFFF" stroke-width="2.3" stroke-linecap="round"/>
                <path d="M28.2 51L43.8 51" stroke="#FFFFFF" stroke-width="2.3" stroke-linecap="round"/>
                <path d="M31.5 41.5L43.2 51" stroke="#FFFFFF" stroke-width="2.0" stroke-linecap="round"/>
                <path d="M40.5 41.5L28.8 51" stroke="#FFFFFF" stroke-width="2.0" stroke-linecap="round"/>
                <path d="M28.5 51.5L47.5 62" stroke="#FFFFFF" stroke-width="2.0" stroke-linecap="round"/>
                <path d="M43.5 51.5L24.5 62" stroke="#FFFFFF" stroke-width="2.0" stroke-linecap="round"/>
            </svg>
            <div class="sidebar-tagline">
                Understanding<br/>customer satisfaction<br/>across Algerian<br/>telecom applications.
            </div>
        </div>

        <div class="sidebar-skyline">
            <svg viewBox="0 0 245 120" width="100%" height="115" preserveAspectRatio="xMidYMax slice" xmlns="http://www.w3.org/2000/svg">
                <g fill="rgba(164, 193, 224, 0.28)">
                    <!-- Left Algiers Buildings & Mosque Dome -->
                    <rect x="0" y="96" width="16" height="24"/>
                    <rect x="18" y="88" width="14" height="32"/>
                    <rect x="34" y="92" width="18" height="28"/>
                    <path d="M38 92 C38 83, 48 83, 48 92 Z"/>
                    <rect x="55" y="78" width="12" height="42"/>
                    <rect x="69" y="86" width="16" height="34"/>
                    <!-- Maqam Echahid (Algiers Martyrs' Memorial) -->
                    <path d="M108 110 C112 72, 117 42, 122 14 L125 14 C122 44, 119 72, 118 110 Z"/>
                    <path d="M138 110 C134 72, 129 42, 124 14 L121 14 C124 44, 127 72, 128 110 Z"/>
                    <path d="M119 110 C121 75, 122 46, 123 18 L124.5 18 C124.5 46, 125 75, 127 110 Z"/>
                    <rect x="115" y="56" width="16" height="5" rx="1"/>
                    <!-- Base Hill / Esplanade -->
                    <path d="M84 112 Q123 95 162 112 L162 120 L84 120 Z"/>
                    <!-- Right Algiers Buildings & Minaret -->
                    <rect x="164" y="84" width="15" height="36"/>
                    <rect x="182" y="74" width="13" height="46"/>
                    <rect x="197" y="90" width="16" height="30"/>
                    <path d="M201 90 C201 81, 209 81, 209 90 Z"/>
                    <rect x="215" y="68" width="7" height="52"/>
                    <polygon points="215,68 218.5,60 222,68"/>
                    <rect x="225" y="86" width="20" height="34"/>
                    <rect x="0" y="112" width="245" height="8"/>
                </g>
            </svg>
        </div>
    </div>
    """
    render_html(sidebar_html, target=st.sidebar)


def render_kpi_strip(
    total_reviews: int,
    neg_pct: float | None,
    avg_rating: float | None,
    avg_reply_days: float | None,
) -> None:
    total_str = f"{total_reviews:,}"
    neg_str = f"{neg_pct:.0f}%" if neg_pct is not None and pd.notna(neg_pct) else "N/A"
    rating_str = (
        f"{avg_rating:.1f} / 5"
        if avg_rating is not None and pd.notna(avg_rating)
        else "N/A"
    )
    reply_str = (
        f"{avg_reply_days:.1f} days"
        if avg_reply_days is not None and pd.notna(avg_reply_days)
        else "N/A"
    )

    kpi_html = f"""
    <div class="kpi-strip">
        <div class="kpi-item">
            <div class="kpi-icon">
                <svg width="38" height="38" viewBox="0 0 38 38" fill="none">
                    <rect x="3" y="5" width="32" height="23" rx="6" fill="#2c84e8"/>
                    <path d="M12 28L10 34L18 28H12Z" fill="#2c84e8"/>
                    <circle cx="13" cy="16.5" r="2.1" fill="#FFFFFF"/>
                    <circle cx="19" cy="16.5" r="2.1" fill="#FFFFFF"/>
                    <circle cx="25" cy="16.5" r="2.1" fill="#FFFFFF"/>
                </svg>
            </div>
            <div class="kpi-text">
                <div class="kpi-label">Total Reviews</div>
                <div class="kpi-value">{total_str}</div>
            </div>
        </div>

        <div class="kpi-item">
            <div class="kpi-icon">
                <svg width="38" height="38" viewBox="0 0 38 38" fill="none">
                    <circle cx="19" cy="19" r="15" stroke="#c95749" stroke-width="2.6" fill="#fdf2f1"/>
                    <circle cx="14" cy="15.5" r="1.8" fill="#c95749"/>
                    <circle cx="24" cy="15.5" r="1.8" fill="#c95749"/>
                    <path d="M13 25.5C14.7 22.8 16.7 21.8 19 21.8C21.3 21.8 23.3 22.8 25 25.5"
                          stroke="#c95749" stroke-width="2.4" stroke-linecap="round"/>
                </svg>
            </div>
            <div class="kpi-text">
                <div class="kpi-label">Negative Reviews</div>
                <div class="kpi-value kpi-value-neg">{neg_str}</div>
            </div>
        </div>

        <div class="kpi-item">
            <div class="kpi-icon">
                <svg width="38" height="38" viewBox="0 0 38 38" fill="none">
                    <path d="M19 4L23.4 13.1L33.4 14.5L26.2 21.5L27.9 31.4L19 26.7L10.1 31.4L11.8 21.5L4.6 14.5L14.6 13.1L19 4Z"
                          fill="#f0b429" stroke="#e2a318" stroke-width="1.2" stroke-linejoin="round"/>
                </svg>
            </div>
            <div class="kpi-text">
                <div class="kpi-label">Average Rating</div>
                <div class="kpi-value">{rating_str}</div>
            </div>
        </div>

        <div class="kpi-item">
            <div class="kpi-icon">
                <svg width="38" height="38" viewBox="0 0 38 38" fill="none">
                    <circle cx="19" cy="19" r="15" stroke="#2d7d5e" stroke-width="2.6" fill="#eef8f3"/>
                    <path d="M19 11V19.2L24.5 22.5" stroke="#2d7d5e" stroke-width="2.6" stroke-linecap="round" stroke-linejoin="round"/>
                </svg>
            </div>
            <div class="kpi-text">
                <div class="kpi-label">Average Reply Time</div>
                <div class="kpi-value">{reply_str}</div>
            </div>
        </div>
    </div>
    """
    render_html(kpi_html)


# ---------------------------------------------------------
# Initialize UI & Verify Warehouse
# ---------------------------------------------------------
inject_custom_css()
render_sidebar()

if not DB_PATH.exists():
    st.error(
        f"Warehouse file not found at `{DB_PATH}`. "
        "Make sure `data_warehouse_KPIs/dz_digital_pulse.duckdb` exists."
    )
    st.stop()

# ---------------------------------------------------------
# Load Warehouse Metadata
# ---------------------------------------------------------
meta_status = run_query(
    """
    SELECT
        COUNT(*) AS total_rows,
        COUNT(r.sentiment) AS labeled_sentiment,
        COUNT(NULLIF(TRIM(r.language), '')) AS labeled_language,
        COUNT(*) FILTER (WHERE d.date_key IS NULL) AS missing_date_rows
    FROM fact_reviews r
    LEFT JOIN dim_date d ON r.date_key = d.date_key
    """
)
total_db_reviews = int(meta_status["total_rows"].iloc[0])
labeled_db_reviews = int(meta_status["labeled_sentiment"].iloc[0])
missing_date_rows = int(meta_status["missing_date_rows"].iloc[0])
has_ai_sentiment = labeled_db_reviews > 0
has_ai_language = int(meta_status["labeled_language"].iloc[0]) > 0
bridge_count = int(
    run_query("SELECT COUNT(*) AS c FROM bridge_review_topic")["c"].iloc[0]
)
has_ai_topics = bridge_count > 0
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

raw_apps = run_query("SELECT app_name FROM dim_app ORDER BY app_name")[
    "app_name"
].tolist()
# Preserve canonical display order: Djezzy, Ooredoo, Mobilis, MY IDOOM
display_to_raw = {display_app_name(a): a for a in raw_apps}
ordered_display_apps = [a for a in APP_ORDER if a in display_to_raw] + [
    d for d in display_to_raw if d not in APP_ORDER
]

langs_available = run_query(
    f"""
    SELECT DISTINCT COALESCE(NULLIF(TRIM(language), ''), '{UNLABELED_LANG}') AS lang
    FROM fact_reviews
    ORDER BY lang
    """
)["lang"].tolist()

topics_available = run_query(
    "SELECT topic_name FROM dim_topic ORDER BY topic_category, topic_name"
)["topic_name"].tolist()

date_bounds = run_query(
    """
    SELECT MIN(d.full_date) AS min_d, MAX(d.full_date) AS max_d
    FROM fact_reviews r
    JOIN dim_date d ON r.date_key = d.date_key
    """
)
if pd.isna(date_bounds["min_d"].iloc[0]):
    st.warning("No reviews with valid dates found in the warehouse.")
    st.stop()

min_date = pd.to_datetime(date_bounds["min_d"].iloc[0]).date()
max_date = pd.to_datetime(date_bounds["max_d"].iloc[0]).date()

# ---------------------------------------------------------
# Row 0: Top Filter Bar (4 Clean Columns)
# ---------------------------------------------------------
f1, f2, f3, f4 = st.columns([1.3, 1, 1, 1], gap="medium")

with f1:
    selected_dates = st.date_input(
        "Date Range",
        value=(min_date, max_date),
        min_value=min_date,
        max_value=max_date,
    )
with f2:
    selected_app_disp = st.selectbox(
        "Application",
        options=["All"] + ordered_display_apps,
        index=0,
    )
with f3:
    selected_lang = st.selectbox(
        "Language",
        options=["All"] + langs_available,
        index=0,
    )
with f4:
    selected_topic = st.selectbox(
        "Topic",
        options=["All"] + topics_available,
        index=0,
    )

if not isinstance(selected_dates, (list, tuple)) or len(selected_dates) != 2:
    st.info("Please select both a start date and an end date.")
    st.stop()

start_d, end_d = selected_dates
if start_d > end_d:
    start_d, end_d = end_d, start_d

# Build Unified Filter WHERE Clause
where_clauses = ["d.full_date BETWEEN ? AND ?"]
where_params: list = [start_d, end_d]

if selected_app_disp != "All":
    where_clauses.append("a.app_name = ?")
    where_params.append(display_to_raw[selected_app_disp])

if selected_lang != "All":
    where_clauses.append(
        f"COALESCE(NULLIF(TRIM(r.language), ''), '{UNLABELED_LANG}') = ?"
    )
    where_params.append(selected_lang)

if selected_topic != "All":
    where_clauses.append(
        """EXISTS (
            SELECT 1
            FROM bridge_review_topic bt
            JOIN dim_topic dt ON bt.topic_key = dt.topic_key
            WHERE bt.review_id = r.review_id AND dt.topic_name = ?
        )"""
    )
    where_params.append(selected_topic)

where_sql = " AND ".join(where_clauses)

# Sentiment SQL Expressions (AI primary, Rating fallback)
if has_ai_sentiment:
    pos_cond = "LOWER(r.sentiment) = 'positive'"
    neu_cond = "LOWER(r.sentiment) = 'neutral'"
    neg_cond = "LOWER(r.sentiment) = 'negative'"
    sent_denom = "NULLIF(COUNT(r.sentiment), 0)"
else:
    pos_cond = "r.rating >= 4"
    neu_cond = "r.rating = 3"
    neg_cond = "r.rating <= 2"
    sent_denom = "NULLIF(COUNT(*), 0)"

# ---------------------------------------------------------
# Row 1: KPI Cards Strip
# ---------------------------------------------------------
kpi_df = run_query(
    f"""
    SELECT
        COUNT(*) AS total_reviews,
        ROUND(100.0 * COUNT(*) FILTER (WHERE {neg_cond}) / {sent_denom}, 1) AS neg_pct,
        ROUND(AVG(r.rating), 2) AS avg_rating,
        ROUND(
            AVG(
                CASE
                    WHEN r.developer_reply IS NOT NULL AND TRIM(r.developer_reply) <> ''
                         AND r.developer_reply_at IS NOT NULL
                         AND r.developer_reply_at >= r.review_created_at
                    THEN EXTRACT(EPOCH FROM (r.developer_reply_at - r.review_created_at)) / 86400.0
                END
            ),
            2
        ) AS avg_reply_days
    FROM fact_reviews r
    JOIN dim_app a ON r.app_key = a.app_key
    JOIN dim_date d ON r.date_key = d.date_key
    WHERE {where_sql}
    """,
    where_params,
)

kpi_row = kpi_df.iloc[0]
total_rev = int(kpi_row["total_reviews"])

render_kpi_strip(
    total_reviews=total_rev,
    neg_pct=kpi_row["neg_pct"],
    avg_rating=kpi_row["avg_rating"],
    avg_reply_days=kpi_row["avg_reply_days"],
)

if total_rev == 0:
    st.info("No reviews match the selected filters. Try widening the date range or resetting filters.")
    st.stop()

# ---------------------------------------------------------
# Row 2: Reviews Over Time & Average Rating Over Time
# ---------------------------------------------------------
trunc_unit, date_fmt, gran_label = choose_time_granularity(start_d, end_d)

ts_df = run_query(
    f"""
    SELECT
        DATE_TRUNC('{trunc_unit}', d.full_date) AS period_date,
        COUNT(*) AS total_reviews,
        COUNT(*) FILTER (WHERE {pos_cond}) AS positive_cnt,
        COUNT(*) FILTER (WHERE {neu_cond}) AS neutral_cnt,
        COUNT(*) FILTER (WHERE {neg_cond}) AS negative_cnt,
        ROUND(AVG(r.rating), 2) AS avg_rating
    FROM fact_reviews r
    JOIN dim_app a ON r.app_key = a.app_key
    JOIN dim_date d ON r.date_key = d.date_key
    WHERE {where_sql}
    GROUP BY 1
    ORDER BY 1
    """,
    where_params,
)
ts_df["period_date"] = pd.to_datetime(ts_df["period_date"])
ts_df["label"] = ts_df["period_date"].dt.strftime(date_fmt)

col_left, col_right = st.columns(2, gap="medium")

with col_left:
    with st.container(border=True):
        render_html(
            f"""
            <div class="card-header">
                <div class="card-title-group">
                    <svg width="18" height="18" viewBox="0 0 24 24" fill="none">
                        <path d="M3 17L9 11L13 15L21 7" stroke="#2c6eb5" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round"/>
                        <path d="M16 7H21V12" stroke="#2c6eb5" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round"/>
                    </svg>
                    <span class="card-title">Reviews Over Time</span>
                </div>
                <div class="card-legend">
                    <span class="legend-item"><span class="legend-dot" style="background:#2b8a64;"></span>Positive</span>
                    <span class="legend-item"><span class="legend-dot" style="background:#8f9ca8;"></span>Neutral</span>
                    <span class="legend-item"><span class="legend-dot" style="background:#c85a4a;"></span>Negative</span>
                </div>
            </div>
            """
        )

        fig_rev = go.Figure()
        fig_rev.add_trace(
            go.Scatter(
                x=ts_df["label"],
                y=ts_df["positive_cnt"],
                mode="lines+markers",
                name="Positive",
                line=dict(color="#2b8a64", width=2.2),
                marker=dict(size=6, color="#2b8a64"),
                hovertemplate="%{x}<br>Positive: <b>%{y:,}</b><extra></extra>",
            )
        )
        fig_rev.add_trace(
            go.Scatter(
                x=ts_df["label"],
                y=ts_df["neutral_cnt"],
                mode="lines+markers",
                name="Neutral",
                line=dict(color="#8f9ca8", width=2.0),
                marker=dict(size=5.5, color="#8f9ca8"),
                hovertemplate="%{x}<br>Neutral: <b>%{y:,}</b><extra></extra>",
            )
        )
        fig_rev.add_trace(
            go.Scatter(
                x=ts_df["label"],
                y=ts_df["negative_cnt"],
                mode="lines+markers",
                name="Negative",
                line=dict(color="#c85a4a", width=2.2),
                marker=dict(size=6, color="#c85a4a"),
                hovertemplate="%{x}<br>Negative: <b>%{y:,}</b><extra></extra>",
            )
        )
        fig_rev.update_layout(
            height=195,
            margin=dict(l=38, r=12, t=6, b=26),
            paper_bgcolor="rgba(0,0,0,0)",
            plot_bgcolor="rgba(0,0,0,0)",
            showlegend=False,
            hovermode="x unified",
            font=dict(family="Inter, Segoe UI, sans-serif", size=11, color="#475569"),
            xaxis=dict(
                showgrid=False,
                linecolor="#cbd5e1",
                tickfont=dict(size=10.5, color="#475569"),
            ),
            yaxis=dict(
                showgrid=True,
                gridcolor="#e6ecf3",
                zeroline=False,
                rangemode="tozero",
                tickfont=dict(size=10.5, color="#64748b"),
            ),
        )
        st.plotly_chart(fig_rev, width="stretch", config={"displayModeBar": False})

with col_right:
    with st.container(border=True):
        render_html(
            """
            <div class="card-header">
                <div class="card-title-group">
                    <svg width="18" height="18" viewBox="0 0 24 24" fill="none">
                        <path d="M12 2.5L14.9 8.4L21.4 9.3L16.7 13.9L17.8 20.4L12 17.3L6.2 20.4L7.3 13.9L2.6 9.3L9.1 8.4L12 2.5Z"
                              fill="#2574b8"/>
                    </svg>
                    <span class="card-title">Average Rating Over Time</span>
                </div>
                <div class="card-legend">
                    <span class="legend-item"><span class="legend-dot" style="background:#2574b8;"></span>Average Rating</span>
                </div>
            </div>
            """
        )

        fig_rat = go.Figure()
        fig_rat.add_trace(
            go.Scatter(
                x=ts_df["label"],
                y=ts_df["avg_rating"],
                mode="lines+markers",
                name="Average Rating",
                line=dict(color="#2574b8", width=2.4),
                marker=dict(size=6.5, color="#2574b8"),
                hovertemplate="%{x}<br>Average Rating: <b>%{y:.2f} / 5</b><extra></extra>",
            )
        )
        fig_rat.update_layout(
            height=195,
            margin=dict(l=34, r=12, t=6, b=26),
            paper_bgcolor="rgba(0,0,0,0)",
            plot_bgcolor="rgba(0,0,0,0)",
            showlegend=False,
            hovermode="x unified",
            font=dict(family="Inter, Segoe UI, sans-serif", size=11, color="#475569"),
            xaxis=dict(
                showgrid=False,
                linecolor="#cbd5e1",
                tickfont=dict(size=10.5, color="#475569"),
            ),
            yaxis=dict(
                range=[1.0, 5.05],
                tickvals=[1.0, 2.0, 3.0, 4.0, 5.0],
                tickformat=".1f",
                showgrid=True,
                gridcolor="#e6ecf3",
                zeroline=False,
                tickfont=dict(size=10.5, color="#64748b"),
            ),
        )
        st.plotly_chart(fig_rat, width="stretch", config={"displayModeBar": False})

# ---------------------------------------------------------
# Row 3: Most Reported Topics by Application (Heatmap)
# ---------------------------------------------------------
with st.container(border=True):
    render_html(
        """
        <div class="card-header">
            <div class="card-title-group">
                <svg width="17" height="17" viewBox="0 0 24 24" fill="none">
                    <rect x="3" y="3" width="5" height="5" rx="1" fill="#1a365d"/>
                    <rect x="10" y="3" width="5" height="5" rx="1" fill="#1a365d"/>
                    <rect x="17" y="3" width="4" height="5" rx="1" fill="#1a365d"/>
                    <rect x="3" y="10" width="5" height="5" rx="1" fill="#1a365d"/>
                    <rect x="10" y="10" width="5" height="5" rx="1" fill="#1a365d"/>
                    <rect x="17" y="10" width="4" height="5" rx="1" fill="#1a365d"/>
                    <rect x="3" y="17" width="5" height="4" rx="1" fill="#1a365d"/>
                    <rect x="10" y="17" width="5" height="4" rx="1" fill="#1a365d"/>
                    <rect x="17" y="17" width="4" height="4" rx="1" fill="#1a365d"/>
                </svg>
                <span class="card-title">Most Reported Topics by Application</span>
            </div>
        </div>
        """
    )

    if not has_ai_topics:
        st.info(
            "No topic links found in `bridge_review_topic` yet. "
            "Once AI enrichment populates `dim_topic` and `bridge_review_topic`, this heatmap renders automatically."
        )
    else:
        hm_df = run_query(
            f"""
            SELECT
                a.app_name,
                t.topic_name AS topic,
                COUNT(DISTINCT b.review_id) AS mentions
            FROM bridge_review_topic b
            JOIN fact_reviews r ON b.review_id = r.review_id
            JOIN dim_app a ON r.app_key = a.app_key
            JOIN dim_date d ON r.date_key = d.date_key
            JOIN dim_topic t ON b.topic_key = t.topic_key
            WHERE {where_sql}
            GROUP BY a.app_name, t.topic_name
            """,
            where_params,
        )
        if hm_df.empty:
            st.info("No topic mentions found for the current filters.")
        else:
            hm_df["app_disp"] = hm_df["app_name"].map(display_app_name)
            top_topics = (
                hm_df.groupby("topic")["mentions"]
                .sum()
                .sort_values(ascending=False)
                .head(6)
                .index.tolist()
            )
            hm_df = hm_df[hm_df["topic"].isin(top_topics)]
            topic_order = top_topics
            active_apps = (
                [selected_app_disp]
                if selected_app_disp != "All"
                else [a for a in ordered_display_apps if a in hm_df["app_disp"].unique()]
            )
            piv = (
                hm_df.pivot_table(
                    index="topic",
                    columns="app_disp",
                    values="mentions",
                    aggfunc="sum",
                    fill_value=0,
                )
                .reindex(index=topic_order, columns=active_apps, fill_value=0)
            )
            piv_display = piv.iloc[::-1]

            fig_hm = go.Figure(
                data=go.Heatmap(
                    z=piv_display.values,
                    x=piv_display.columns.tolist(),
                    y=piv_display.index.tolist(),
                    colorscale=[
                        [0.0, "#ded9d0"],
                        [0.16, "#d9b49b"],
                        [0.42, "#ca8265"],
                        [0.72, "#b54f3c"],
                        [1.0, "#8f2a20"],
                    ],
                    xgap=2,
                    ygap=2,
                    colorbar=dict(
                        thickness=13,
                        len=0.92,
                        outlinewidth=0,
                        tickfont=dict(size=10.5, color="#475569"),
                    ),
                    hovertemplate=(
                        "<b>%{x}</b> — %{y}<br>"
                        "Reported Reviews: <b>%{z:,}</b><extra></extra>"
                    ),
                )
            )
            hm_height = max(145, 34 * len(piv_display.index) + 34)
            fig_hm.update_layout(
                height=hm_height,
                margin=dict(l=92, r=30, t=24, b=6),
                paper_bgcolor="rgba(0,0,0,0)",
                plot_bgcolor="rgba(0,0,0,0)",
                font=dict(family="Inter, Segoe UI, sans-serif", size=11.5, color="#334155"),
                xaxis=dict(
                    side="top",
                    tickfont=dict(size=11.5, color="#334155"),
                    showgrid=False,
                    ticks="",
                ),
                yaxis=dict(
                    tickfont=dict(size=11.5, color="#334155"),
                    showgrid=False,
                    ticks="",
                ),
            )
            st.plotly_chart(fig_hm, width="stretch", config={"displayModeBar": False})

# ---------------------------------------------------------
# Row 4: Application Version Timeline (Combo Chart)
# ---------------------------------------------------------
with st.container(border=True):
    # Pick a consistent anchor app for the version progression line when viewing "All"
    # so the version curve progresses cleanly instead of jumping across different apps' schemas.
    if selected_app_disp != "All":
        anchor_raw_app = display_to_raw[selected_app_disp]
        anchor_disp_app = selected_app_disp
    else:
        lead_app_df = run_query(
            f"""
            SELECT a.app_name, COUNT(*) AS cnt
            FROM fact_reviews r
            JOIN dim_app a ON r.app_key = a.app_key
            JOIN dim_date d ON r.date_key = d.date_key
            WHERE {where_sql}
              AND r.app_version IS NOT NULL
              AND TRIM(r.app_version) <> ''
              AND LOWER(TRIM(r.app_version)) <> 'n/a'
            GROUP BY a.app_name
            ORDER BY cnt DESC
            LIMIT 1
            """,
            where_params,
        )
        anchor_raw_app = (
            lead_app_df["app_name"].iloc[0] if not lead_app_df.empty else raw_apps[0]
        )
        anchor_disp_app = display_app_name(anchor_raw_app)

    ver_legend_label = (
        f"App Version ({anchor_disp_app})" if selected_app_disp == "All" else "App Version"
    )
    render_html(
        f"""
        <div class="card-header">
            <div class="card-title-group">
                <svg width="18" height="18" viewBox="0 0 24 24" fill="none">
                    <path d="M12 3L2 8.5L12 14L22 8.5L12 3Z" fill="#2c6eb5"/>
                    <path d="M2 13L12 18.5L22 13" stroke="#1a365d" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"/>
                    <path d="M2 17.5L12 22L22 17.5" stroke="#64748b" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"/>
                </svg>
                <span class="card-title">Application Version Timeline</span>
            </div>
            <div class="card-legend">
                <span class="legend-item">
                    <svg width="22" height="10" viewBox="0 0 22 10">
                        <line x1="0" y1="5" x2="22" y2="5" stroke="#2574b8" stroke-width="2"/>
                        <circle cx="11" cy="5" r="3.4" fill="#ffffff" stroke="#2574b8" stroke-width="1.8"/>
                    </svg>
                    {ver_legend_label}
                </span>
                <span class="legend-item">
                    <span class="legend-bar" style="background:#a9bdd4;"></span>Review Volume
                </span>
            </div>
        </div>
        """
    )

    ver_period_df = run_query(
        f"""
        WITH per_bucket_ver AS (
            SELECT
                DATE_TRUNC('{trunc_unit}', d.full_date) AS period_date,
                TRIM(r.app_version) AS app_version,
                COUNT(*) AS ver_cnt
            FROM fact_reviews r
            JOIN dim_app a ON r.app_key = a.app_key
            JOIN dim_date d ON r.date_key = d.date_key
            WHERE {where_sql}
              AND a.app_name = ?
              AND r.app_version IS NOT NULL
              AND TRIM(r.app_version) <> ''
              AND LOWER(TRIM(r.app_version)) <> 'n/a'
            GROUP BY 1, 2
        ),
        dominant_ver AS (
            SELECT
                period_date,
                app_version AS top_version
            FROM per_bucket_ver
            QUALIFY ROW_NUMBER() OVER (PARTITION BY period_date ORDER BY ver_cnt DESC, app_version DESC) = 1
        ),
        vol_bucket AS (
            SELECT
                DATE_TRUNC('{trunc_unit}', d.full_date) AS period_date,
                COUNT(*) AS review_volume,
                COUNT(DISTINCT NULLIF(TRIM(r.app_version), '')) AS active_versions
            FROM fact_reviews r
            JOIN dim_app a ON r.app_key = a.app_key
            JOIN dim_date d ON r.date_key = d.date_key
            WHERE {where_sql}
            GROUP BY 1
        )
        SELECT
            v.period_date,
            v.review_volume,
            dv.top_version,
            v.active_versions
        FROM vol_bucket v
        LEFT JOIN dominant_ver dv ON v.period_date = dv.period_date
        ORDER BY v.period_date
        """,
        where_params + [anchor_raw_app] + where_params,
    )

    if ver_period_df.empty:
        st.info("No version timeline data available for this selection.")
    else:
        ver_period_df["period_date"] = pd.to_datetime(ver_period_df["period_date"])
        ver_period_df["label"] = ver_period_df["period_date"].dt.strftime(date_fmt)

        # Map unique versions in ascending semantic order to clean evenly spaced Y ticks
        valid_versions = [
            v for v in ver_period_df["top_version"].dropna().unique().tolist() if str(v).strip()
        ]
        sorted_versions = sorted(valid_versions, key=parse_version_tuple)
        ver_to_idx = {v: i for i, v in enumerate(sorted_versions)}
        ver_period_df["ver_idx"] = ver_period_df["top_version"].map(ver_to_idx)
        ver_period_df["ver_label"] = ver_period_df["top_version"].apply(
            lambda v: format_version_label(v) if pd.notna(v) else "N/A"
        )

        fig_ver = make_subplots(specs=[[{"secondary_y": True}]])

        # Review Volume bars on secondary (right) axis
        fig_ver.add_trace(
            go.Bar(
                x=ver_period_df["label"],
                y=ver_period_df["review_volume"],
                name="Review Volume",
                marker=dict(color="rgba(163, 185, 211, 0.72)", line=dict(width=0)),
                width=0.38,
                hovertemplate="%{x}<br>Review Volume: <b>%{y:,}</b><extra></extra>",
            ),
            secondary_y=True,
        )

        # App Version line on primary (left) axis
        if sorted_versions:
            fig_ver.add_trace(
                go.Scatter(
                    x=ver_period_df["label"],
                    y=ver_period_df["ver_idx"],
                    mode="lines+markers",
                    name="App Version",
                    line=dict(color="#2574b8", width=2.2),
                    marker=dict(
                        size=7,
                        color="#ffffff",
                        line=dict(color="#2574b8", width=2.0),
                    ),
                    customdata=ver_period_df[["ver_label", "active_versions"]],
                    hovertemplate=(
                        "%{x}<br>Main Version: <b>%{customdata[0]}</b>"
                        "<br>Active Versions: %{customdata[1]}<extra></extra>"
                    ),
                ),
                secondary_y=False,
            )

        # Keep at most 5 clean Y-axis version ticks
        if len(sorted_versions) <= 5:
            tick_indices = list(range(len(sorted_versions)))
        else:
            step = max(1, (len(sorted_versions) - 1) // 4)
            tick_indices = list(range(0, len(sorted_versions), step))
            if (len(sorted_versions) - 1) not in tick_indices:
                tick_indices.append(len(sorted_versions) - 1)
        tick_labels = [format_version_label(sorted_versions[i]) for i in tick_indices]

        fig_ver.update_layout(
            height=168,
            margin=dict(l=48, r=42, t=6, b=24),
            paper_bgcolor="rgba(0,0,0,0)",
            plot_bgcolor="rgba(0,0,0,0)",
            showlegend=False,
            hovermode="x unified",
            barmode="overlay",
            font=dict(family="Inter, Segoe UI, sans-serif", size=11, color="#475569"),
            xaxis=dict(
                showgrid=False,
                linecolor="#cbd5e1",
                tickfont=dict(size=10.5, color="#475569"),
            ),
        )
        fig_ver.update_yaxes(
            tickvals=tick_indices,
            ticktext=tick_labels,
            range=[-0.4, max(0.6, len(sorted_versions) - 0.6)],
            showgrid=True,
            gridcolor="#e6ecf3",
            zeroline=False,
            tickfont=dict(size=10.5, color="#475569"),
            secondary_y=False,
        )
        max_vol = int(ver_period_df["review_volume"].max()) if not ver_period_df.empty else 10
        nice_steps = [5, 10, 25, 50, 100, 250, 500, 1000, 2000, 5000, 10000]
        vol_step = next((s for s in nice_steps if s * 3 >= max_vol), 10000)
        vol_top = max(vol_step * 3, ((max_vol + vol_step - 1) // vol_step) * vol_step)
        vol_ticks = list(range(0, vol_top + 1, vol_step))
        vol_tick_labels = [
            "0" if v == 0 else (f"{v // 1000}K" if v >= 1000 and v % 1000 == 0 else f"{v:,}")
            for v in vol_ticks
        ]
        fig_ver.update_yaxes(
            showgrid=False,
            zeroline=False,
            range=[0, vol_top * 1.05],
            tickvals=vol_ticks,
            ticktext=vol_tick_labels,
            tickfont=dict(size=10.5, color="#64748b"),
            secondary_y=True,
        )
        st.plotly_chart(fig_ver, width="stretch", config={"displayModeBar": False})

# ---------------------------------------------------------
# Optional Secondary BI Tools (Collapsed by Default)
# Preserves all course KPIs (KPI 1-6), Reviews Explorer, & OLAP
# ---------------------------------------------------------
with st.expander(
    "More BI Tools — KPIs 1–6, Developer Replies, Reviews Explorer & OLAP",
    expanded=False,
):
    db_ai_cov = (100.0 * labeled_db_reviews / total_db_reviews) if total_db_reviews else 0.0
    tool_head_1, tool_head_2 = st.columns([5, 1])
    tool_head_1.caption(
        f"Warehouse AI coverage: **{labeled_db_reviews:,} / {total_db_reviews:,}** "
        f"(**{db_ai_cov:.1f}%**) · Topic links (`bridge_review_topic`): **{bridge_count:,}** · "
        f"Daily store snapshots: **{daily_days_cnt}** days · Granularity: **{gran_label}**"
    )
    if tool_head_2.button("🔄 Reload Warehouse", width="stretch"):
        st.cache_resource.clear()
        st.cache_data.clear()
        st.rerun()

    if missing_date_rows > 0:
        st.warning(
            f"⚠️ Data check: **{missing_date_rows:,}** reviews in `fact_reviews` have no matching row "
            "in `dim_date` and are excluded from date-filtered views."
        )
    if total_rev < 30:
        st.warning(
            f"⚠️ Small sample warning: only **{total_rev}** reviews match your current filters (< 30). "
            "Percentages should be interpreted with caution."
        )

    default_mode_idx = 0 if has_ai_sentiment else 1
    neg_mode = st.radio(
        "Negative Review Definition (for KPIs 2–6):",
        options=["AI Sentiment (sentiment = 'negative')", "Rating Fallback (rating <= 2)"],
        index=default_mode_idx,
        horizontal=True,
        help="Matches kpis.sql: AI sentiment is primary; rating <= 2 is fallback when AI labels are missing.",
    )
    use_ai_kpis = neg_mode.startswith("AI Sentiment")
    if use_ai_kpis:
        kpi_neg_cond = "r.sentiment = 'negative'"
        kpi_pos_cond = "r.sentiment = 'positive'"
        kpi_denom_sql = "NULLIF(COUNT(r.sentiment), 0)"
        kpi_sample_col_sql = "COUNT(r.sentiment)"
        kpi_neg_label = "Negative (AI Sentiment)"
    else:
        kpi_neg_cond = "r.rating <= 2"
        kpi_pos_cond = "r.rating >= 4"
        kpi_denom_sql = "NULLIF(COUNT(*), 0)"
        kpi_sample_col_sql = "COUNT(*)"
        kpi_neg_label = "Low-Star (Rating <= 2)"

    t_trends_kpi, t_topics_kpi, t_store_kpi, t_exp, t_olap = st.tabs(
        [
            "📈 KPIs 1–3: Trends, Rank & Replies",
            "🔥 KPI 4: Top Topics & Versions",
            "🏪 KPIs 5–6: Daily Store & Custom KPIs",
            "🔎 Reviews Explorer",
            "🧊 OLAP Operations",
        ]
    )

    # =====================================================
    # TAB 1: KPI 2 (7d MA), KPI 1 (Monthly Rank), KPI 3 (Replies)
    # =====================================================
    with t_trends_kpi:
        st.subheader(f"Daily {kpi_neg_label} Rate & 7-Day Moving Average (KPI 2)")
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
                        {kpi_sample_col_sql} AS metric_n,
                        COUNT(*) FILTER (WHERE {kpi_neg_cond}) AS negative_reviews,
                        100.0 * COUNT(*) FILTER (WHERE {kpi_neg_cond}) / {kpi_denom_sql} AS negative_rate_pct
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
                fig_trend.update_layout(
                    hovermode="x unified",
                    yaxis_range=[0, 100],
                    paper_bgcolor="rgba(0,0,0,0)",
                    plot_bgcolor="rgba(0,0,0,0)",
                )
                st.plotly_chart(fig_trend, width="stretch", config={"displayModeBar": False})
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
                        {kpi_sample_col_sql} AS metric_n,
                        COUNT(*) FILTER (WHERE {kpi_neg_cond}) AS negative_reviews,
                        100.0 * COUNT(*) FILTER (WHERE {kpi_neg_cond}) / {kpi_denom_sql} AS negative_rate_pct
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
                        line=dict(color="#64748b"),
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
                        line=dict(width=3, color="#c85a4a"),
                    )
                )
                fig_comb.update_layout(
                    xaxis_title="Date",
                    yaxis_title="Negative Rate (%)",
                    yaxis_range=[0, 100],
                    hovermode="x unified",
                    paper_bgcolor="rgba(0,0,0,0)",
                    plot_bgcolor="rgba(0,0,0,0)",
                )
                st.plotly_chart(fig_comb, width="stretch", config={"displayModeBar": False})
            else:
                st.info("No labeled daily data points for this filter combination.")

        col_m1, col_m2 = st.columns([3, 2], gap="medium")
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
                    hover_data=[
                        "total_reviews",
                        "replied_reviews",
                        "median_reply_time_hours",
                    ],
                    labels={"app_name": "App", "reply_rate_pct": "Reply Rate (%)"},
                    color_discrete_sequence=["#2c84e8"],
                )
                fig_rep.update_traces(textposition="outside")
                fig_rep.update_layout(
                    height=260,
                    yaxis_range=[0, 112],
                    margin=dict(l=30, r=10, t=12, b=30),
                    paper_bgcolor="rgba(0,0,0,0)",
                    plot_bgcolor="rgba(0,0,0,0)",
                )
                st.plotly_chart(fig_rep, width="stretch", config={"displayModeBar": False})
                st.dataframe(reply_df, hide_index=True, width="stretch")

    # =====================================================
    # TAB 2: KPI 4 (Top 3 Topics) & Version Bubble Timeline
    # =====================================================
    with t_topics_kpi:
        col_t1, col_t2 = st.columns(2, gap="medium")

        with col_t1:
            st.subheader("Top 3 Topics per App & Month (KPI 4)")
            if not has_ai_topics:
                st.info(
                    "No topic links found in `bridge_review_topic` yet. "
                    "Once AI enrichment populates `dim_topic` and `bridge_review_topic`, KPI 4 renders automatically."
                )
            else:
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
                        WHERE {where_sql}
                        GROUP BY a.app_name, d.year, d.month, t.topic_name
                    )
                    SELECT year, month, app_name, topic_rank, topic_name, review_mentions
                    FROM topic_counts
                    WHERE topic_rank <= 3
                    ORDER BY year DESC, month DESC, app_name, topic_rank
                    """,
                    where_params,
                )
                st.dataframe(top3_df, hide_index=True, width="stretch")

        with col_t2:
            st.subheader("Version Releases Bubble Timeline & Details")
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
                    {kpi_sample_col_sql} AS metric_n,
                    ROUND(AVG(r.rating), 2) AS avg_rating,
                    ROUND(100.0 * COUNT(*) FILTER (WHERE {kpi_neg_cond}) / {kpi_denom_sql}, 1) AS neg_pct,
                    CASE WHEN {kpi_sample_col_sql} < 30 THEN '⚠️ <30' ELSE 'OK' END AS sample_warning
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
                    fig_ver_bub = px.scatter(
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
                    fig_ver_bub.update_traces(textposition="top center")
                    fig_ver_bub.update_layout(
                        paper_bgcolor="rgba(0,0,0,0)",
                        plot_bgcolor="rgba(0,0,0,0)",
                    )
                    st.plotly_chart(fig_ver_bub, width="stretch", config={"displayModeBar": False})
                st.dataframe(ver_df, hide_index=True, width="stretch")

    # =====================================================
    # TAB 3: KPI 5 (Daily Store) & KPI 6B / 6C (Custom)
    # =====================================================
    with t_store_kpi:
        st.caption(
            "Note: Store-level daily figures (`fact_daily_figures`) are filtered by **Date Range** and **Application** only."
        )
        store_apps = (
            [display_to_raw[selected_app_disp]]
            if selected_app_disp != "All"
            else raw_apps
        )
        store_params = [start_d, end_d] + store_apps

        if daily_rows_cnt == 0:
            st.info("`fact_daily_figures` is currently empty.")
        else:
            st.subheader(
                "Fair Comparison: Negative / Low-Star Reviews per 100,000 Installs (KPI 5)"
            )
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
                  AND a.app_name IN ({placeholders(store_apps)})
                ORDER BY d.full_date, a.app_name
                """,
                store_params,
            )
            if fair_df.empty:
                st.info("No `fact_daily_figures` snapshots within the selected date range.")
            else:
                y_fair = "neg_per_100k_ai" if use_ai_kpis else "low_star_per_100k"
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
                fig_fair.update_layout(
                    paper_bgcolor="rgba(0,0,0,0)",
                    plot_bgcolor="rgba(0,0,0,0)",
                )
                st.plotly_chart(fig_fair, width="stretch", config={"displayModeBar": False})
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
                  AND a.app_name IN ({placeholders(store_apps)})
                ORDER BY d.full_date, a.app_name
                """,
                store_params,
            )
            if not inst_df.empty:
                st.dataframe(inst_df, hide_index=True, width="stretch")

        col_c1, col_c2 = st.columns(2, gap="medium")
        with col_c1:
            st.subheader("High-Impact Complaints: likes ≥ 5 (KPI 6B)")
            hi_df = run_query(
                f"""
                SELECT
                    a.app_name,
                    COUNT(*) FILTER (WHERE {kpi_neg_cond}) AS negative_reviews,
                    COUNT(*) FILTER (WHERE {kpi_neg_cond} AND r.likes >= 5) AS high_like_negative_reviews,
                    ROUND(
                        100.0 * COUNT(*) FILTER (WHERE {kpi_neg_cond} AND r.likes >= 5)
                        / NULLIF(COUNT(*) FILTER (WHERE {kpi_neg_cond}), 0),
                        2
                    ) AS high_like_neg_share_pct,
                    CASE
                        WHEN COUNT(*) FILTER (WHERE {kpi_neg_cond}) < 30 THEN '⚠️ <30'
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

    # =====================================================
    # TAB 4: Reviews Explorer
    # =====================================================
    with t_exp:
        c_s1, c_s2, c_s3 = st.columns([3, 1, 1])
        search_kw = c_s1.text_input(
            "Keyword inside review text",
            placeholder="e.g. login, sms, 4G, réseau, تحديث...",
        )
        rating_filter = c_s2.multiselect(
            "Stars", [1, 2, 3, 4, 5], default=[1, 2, 3, 4, 5]
        )
        sort_by = c_s3.selectbox("Sort by", ["Most Liked", "Newest", "Lowest Rating"])

        if not rating_filter:
            st.warning("Select at least one star rating.")
        else:
            exp_clauses = [where_sql, f"r.rating IN ({placeholders(rating_filter)})"]
            exp_params = list(where_params) + rating_filter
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

    # =====================================================
    # TAB 5: Interactive OLAP Operations
    # =====================================================
    with t_olap:
        op = st.selectbox(
            "Choose OLAP operation:",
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
            slice_app = st.selectbox("Fix 1 dimension (App):", raw_apps)
            df_sl = run_query(
                """
                SELECT d.year, d.month, COUNT(*) AS total_reviews, ROUND(AVG(r.rating), 2) AS avg_rating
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
            dice_apps = c1.multiselect("Apps:", raw_apps, default=raw_apps[:2])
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
                    SELECT a.app_name, d.year, d.month, r.rating, COUNT(*) AS review_count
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
        else:
            piv_metric = st.radio(
                "Pivot metric:", ["Average Rating", "Review Count"], horizontal=True
            )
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
                piv_olap = df_base.pivot_table(
                    index="app_name",
                    columns="year_month",
                    values=val_col,
                    aggfunc="mean" if val_col == "avg_rating" else "sum",
                )
                st.dataframe(piv_olap, width="stretch")
