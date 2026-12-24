from __future__ import annotations

import argparse
import json
import logging
import shutil
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, Iterable, List, Optional, Sequence, Set, Tuple
from zoneinfo import ZoneInfo

import duckdb
import pandas as pd

LOGGER = logging.getLogger("warehouse")
ALGERIA_TZ = ZoneInfo("Africa/Algiers")

APPS_CATALOG: List[Tuple[int, str, str, str]] = [
    (1, "com.djezzy.internet", "Djezzy", "TEL"),
    (2, "com.algeria.selfcare.app.android", "My Ooredoo Algeria", "TEL"),
    (3, "dz.mobilis.mcare", "MobilisCare", "TEL"),
    (4, "com.at.dz", "MY IDOOM", "TEL"),
]

TOPICS_CATALOG: List[Tuple[int, str, str]] = [
    (1, "login", "issue"),
    (2, "sms_code", "issue"),
    (3, "recharge_bundle", "issue"),
    (4, "network", "issue"),
    (5, "price_offers", "issue"),
    (6, "crash", "issue"),
    (7, "customer_service", "issue"),
    (8, "billing_invoice", "issue"),
    (9, "rewards_features", "feature"),
    (10, "general_praise", "general"),
    (11, "general_complaint", "general"),
    (12, "other", "other"),
]

VALID_SENTIMENTS: Set[str] = {"negative", "neutral", "positive"}

REVIEW_REQUIRED_COLUMNS: List[str] = [
    "review_id",
    "app_id",
    "rating",
    "review_text",
    "likes",
    "app_version",
    "review_created_at",
    "developer_reply",
    "developer_reply_at",
    "collected_at",
    "source_version",
]

DAILY_INT_COLUMNS: List[str] = [
    "installs",
    "total_ratings",
    "total_reviews",
    "star_1_count",
    "star_2_count",
    "star_3_count",
    "star_4_count",
    "star_5_count",
]


@dataclass
class LoadSummary:
    db_path: Path
    review_sources: List[Path]
    daily_stats_source: Optional[Path]
    ai_answers_source: Optional[Path]
    raw_review_rows: int = 0
    clean_review_rows: int = 0
    ai_total_rows: int = 0
    ai_matched_rows: int = 0
    bridge_rows_input: int = 0
    daily_stats_loaded: int = 0
    fact_reviews_total: int = 0
    fact_daily_total: int = 0
    bridge_total: int = 0


def configure_logging(verbose: bool = False) -> None:
    level = logging.DEBUG if verbose else logging.INFO
    logging.basicConfig(
        level=level,
        format="%(asctime)s | %(levelname)s | %(message)s",
        datefmt="%H:%M:%S",
    )


def resolve_existing_path(candidates: Sequence[Path]) -> Optional[Path]:
    for candidate in candidates:
        if candidate.exists() and candidate.is_file():
            return candidate.resolve()
    return None


def discover_default_sources(repo_root: Path) -> Tuple[List[Path], Optional[Path], Optional[Path]]:
    etl_dir = repo_root / "data_collection_ETL"
    ai_dir = repo_root / "ai_enrichment"

    # ملفان من الجزء الأول: final_reviews.csv (النهائي) + new_reviews.csv
    final_review = resolve_existing_path(
        [
            etl_dir / "data/final/final_reviews.csv",
            etl_dir / "data/extracted/final_reviews.csv",
            etl_dir / "data/extracted/v2_reviews_raw.csv",
        ]
    )
    new_review = resolve_existing_path(
        [
            etl_dir / "data/reviews/new_reviews.csv",
            etl_dir / "data/raw/reviews/new_reviews.csv",
            etl_dir / "data/extracted/new_reviews.csv",
        ]
    )
    review_sources: List[Path] = []
    for p in (final_review, new_review):
        if p is not None and p not in review_sources:
            review_sources.append(p)

    # احتياطي إضافي إذا لم يتوفر final_reviews.csv
    if final_review is None:
        v1_review = resolve_existing_path([etl_dir / "data/extracted/v1_reviews_raw.csv"])
        if v1_review is not None and v1_review not in review_sources:
            review_sources.insert(0, v1_review)

    daily_stats = resolve_existing_path(
        [
            etl_dir / "data/reviews/daily_app_statistics.csv",
            etl_dir / "data/raw/reviews/daily_app_statistics.csv",
        ]
    )

    # ملف الجزء الثاني: ai_answers.csv
    ai_answers = resolve_existing_path(
        [
            ai_dir / "output/ai_answers.csv",
            ai_dir / "ai_answers.csv",
        ]
    )
    return review_sources, daily_stats, ai_answers


def parse_timestamp_series(series: pd.Series) -> pd.Series:
    """
    يحول سلاسل التاريخ (Unix seconds/ms، DD/MM/YYYY HH:MM:SS، ISO8601)
    إلى توقيت Africa/Algiers ثم يعيدها كـ naive datetime64[ns] دون أخطاء دمج.
    """
    if series.empty:
        return pd.Series([], index=series.index, dtype="datetime64[ns]")

    s = series.astype("string").str.strip()
    numeric_mask = s.str.fullmatch(r"\d{9,13}", na=False).fillna(False)
    result = pd.Series(pd.NaT, index=series.index, dtype="datetime64[ns]")

    if numeric_mask.any():
        num_vals = pd.to_numeric(s.loc[numeric_mask], errors="coerce")
        sec_vals = num_vals.where(num_vals < 10**11, num_vals / 1000.0)
        dt_num = pd.to_datetime(sec_vals, unit="s", utc=True, errors="coerce")
        dt_num_naive = dt_num.dt.tz_convert(ALGERIA_TZ).dt.tz_localize(None)
        result.loc[numeric_mask] = pd.to_datetime(dt_num_naive, errors="coerce").to_numpy()

    rem_mask = ~numeric_mask
    if rem_mask.any():
        rem_s = s.loc[rem_mask]

        # 1) محاولة صيغة اليوم/الشهر/السنة
        dt_dmy = pd.to_datetime(rem_s, format="%d/%m/%Y %H:%M:%S", errors="coerce")
        dt_dmy_tz = dt_dmy.dt.tz_localize(
            ALGERIA_TZ, nonexistent="shift_forward", ambiguous="NaT"
        )
        dt_dmy_naive = dt_dmy_tz.dt.tz_localize(None)

        # 2) محاولة صيغة ISO8601 للباقي غير المفسر
        missing_mask = dt_dmy.isna()
        dt_iso_naive = pd.Series(pd.NaT, index=rem_s.index, dtype="datetime64[ns]")
        if missing_mask.any():
            dt_utc = pd.to_datetime(
                rem_s.loc[missing_mask], format="ISO8601", errors="coerce", utc=True
            )
            dt_iso_conv = dt_utc.dt.tz_convert(ALGERIA_TZ).dt.tz_localize(None)
            dt_iso_naive.loc[missing_mask] = pd.to_datetime(dt_iso_conv, errors="coerce").to_numpy()

        combined_naive = dt_dmy_naive.combine_first(dt_iso_naive)
        result.loc[rem_mask] = pd.to_datetime(combined_naive, errors="coerce").to_numpy()

    return pd.to_datetime(result, errors="coerce")


def read_csv_safe(path: Path) -> pd.DataFrame:
    for enc in ("utf-8-sig", "utf-8", "cp1256", "latin1"):
        try:
            return pd.read_csv(path, dtype=str, encoding=enc, low_memory=False)
        except UnicodeDecodeError:
            continue
    return pd.read_csv(path, dtype=str, encoding="utf-8", errors="replace", low_memory=False)


def init_database(con: duckdb.DuckDBPyConnection, schema_path: Path) -> None:
    if not schema_path.exists():
        raise FileNotFoundError(f"Schema file not found: {schema_path}")
    con.execute(schema_path.read_text(encoding="utf-8"))

    con.executemany(
        """
        INSERT INTO dim_app (app_key, app_id, app_name, sector)
        VALUES (?, ?, ?, ?)
        ON CONFLICT (app_id) DO NOTHING
        """,
        APPS_CATALOG,
    )
    con.executemany(
        """
        INSERT INTO dim_topic (topic_key, topic_name, topic_category)
        VALUES (?, ?, ?)
        ON CONFLICT (topic_name) DO NOTHING
        """,
        TOPICS_CATALOG,
    )


def upsert_dim_date(con: duckdb.DuckDBPyConnection, dates: Iterable[pd.Timestamp]) -> None:
    dt_series = pd.to_datetime(pd.Series(list(dates)), errors="coerce").dropna()
    if dt_series.empty:
        return

    unique_days = sorted({d.date() for d in dt_series})
    rows = [
        (
            int(day.strftime("%Y%m%d")),
            day,
            int(day.year),
            int(day.month),
            pd.Timestamp(day).strftime("%B"),
            int(day.day),
        )
        for day in unique_days
    ]
    df_dates = pd.DataFrame(
        rows, columns=["date_key", "full_date", "year", "month", "month_name", "day"]
    )
    con.register("tmp_dim_date", df_dates)
    try:
        con.execute(
            """
            INSERT INTO dim_date (date_key, full_date, year, month, month_name, day)
            SELECT date_key, full_date, year, month, month_name, day
            FROM tmp_dim_date
            ON CONFLICT (date_key) DO NOTHING
            """
        )
    finally:
        con.unregister("tmp_dim_date")


def normalize_review_frame(df: pd.DataFrame, source_label: str) -> pd.DataFrame:
    out = df.copy()
    rename_map = {}
    if "content" in out.columns and "review_text" not in out.columns:
        rename_map["content"] = "review_text"
    if "score" in out.columns and "rating" not in out.columns:
        rename_map["score"] = "rating"
    if "at" in out.columns and "review_created_at" not in out.columns:
        rename_map["at"] = "review_created_at"
    if "thumbsUpCount" in out.columns and "likes" not in out.columns:
        rename_map["thumbsUpCount"] = "likes"
    if "reviewCreatedVersion" in out.columns and "app_version" not in out.columns:
        rename_map["reviewCreatedVersion"] = "app_version"
    if "replyContent" in out.columns and "developer_reply" not in out.columns:
        rename_map["replyContent"] = "developer_reply"
    if "repliedAt" in out.columns and "developer_reply_at" not in out.columns:
        rename_map["repliedAt"] = "developer_reply_at"
    if rename_map:
        out = out.rename(columns=rename_map)

    for col in REVIEW_REQUIRED_COLUMNS:
        if col not in out.columns:
            out[col] = pd.NA

    out["source_version"] = out["source_version"].fillna(source_label)
    return out


def load_reviews_sources(review_paths: Sequence[Path]) -> Tuple[pd.DataFrame, int]:
    frames: List[pd.DataFrame] = []
    raw_rows = 0

    for path in review_paths:
        if not path.exists():
            LOGGER.warning("Review source not found, skipping: %s", path)
            continue
        df = read_csv_safe(path)
        if df.empty:
            continue
        raw_rows += len(df)
        frames.append(normalize_review_frame(df, path.stem))

    if not frames:
        return pd.DataFrame(), raw_rows

    combined = pd.concat(frames, ignore_index=True)
    valid_apps = {app_id for _, app_id, _, _ in APPS_CATALOG}

    combined["review_id"] = combined["review_id"].astype("string").str.strip()
    combined["app_id"] = combined["app_id"].astype("string").str.strip()
    combined["review_text"] = combined["review_text"].astype("string").fillna("").str.strip()
    combined["rating_num"] = pd.to_numeric(combined["rating"], errors="coerce")

    mask = (
        combined["review_id"].notna()
        & (combined["review_id"] != "")
        & combined["app_id"].isin(valid_apps)
        & (combined["review_text"] != "")
        & combined["rating_num"].between(1, 5)
    )
    combined = combined.loc[mask].copy()
    if combined.empty:
        return pd.DataFrame(), raw_rows

    combined["rating"] = combined["rating_num"].astype(int)
    combined["likes"] = (
        pd.to_numeric(combined["likes"], errors="coerce").fillna(0).clip(lower=0).astype(int)
    )
    combined["review_created_at_dt"] = parse_timestamp_series(combined["review_created_at"])
    combined = combined.loc[combined["review_created_at_dt"].notna()].copy()
    if combined.empty:
        return pd.DataFrame(), raw_rows

    combined["developer_reply_at_dt"] = parse_timestamp_series(combined["developer_reply_at"])
    combined["collected_at_dt"] = parse_timestamp_series(combined["collected_at"])
    combined["_sort_ts"] = combined["collected_at_dt"].fillna(combined["review_created_at_dt"])

    deduped = (
        combined.sort_values("_sort_ts", kind="mergesort")
        .drop_duplicates(subset=["review_id"], keep="last")
        .reset_index(drop=True)
    )
    return deduped, raw_rows


def parse_topics_column(series: pd.Series) -> List[List[str]]:
    parsed: List[List[str]] = []
    for raw in series.tolist():
        if raw is None or (isinstance(raw, float) and pd.isna(raw)) or pd.isna(raw):
            parsed.append([])
            continue
        text = str(raw).strip()
        if not text:
            parsed.append([])
            continue
        if text.startswith("["):
            try:
                loaded = json.loads(text)
                if isinstance(loaded, list):
                    parsed.append([str(x).strip() for x in loaded if str(x).strip()])
                    continue
            except Exception:
                pass
        sep = "|" if "|" in text else ","
        parsed.append([part.strip() for part in text.split(sep) if part.strip()])
    return parsed


def load_ai_answers(ai_path: Optional[Path]) -> Tuple[pd.DataFrame, int]:
    if ai_path is None or not ai_path.exists():
        return pd.DataFrame(), 0

    ai_df = read_csv_safe(ai_path)
    total_rows = len(ai_df)
    if ai_df.empty or "review_id" not in ai_df.columns:
        return pd.DataFrame(), total_rows

    ai_df["review_id"] = ai_df["review_id"].astype("string").str.strip()
    ai_df = ai_df.loc[ai_df["review_id"].notna() & (ai_df["review_id"] != "")].copy()

    if "sentiment" in ai_df.columns:
        s_clean = ai_df["sentiment"].astype("string").str.strip().str.lower()
        ai_df["sentiment"] = s_clean.where(s_clean.isin(VALID_SENTIMENTS), pd.NA)
    else:
        ai_df["sentiment"] = pd.NA

    if "created_at" in ai_df.columns:
        ai_df["ai_created_at_dt"] = parse_timestamp_series(ai_df["created_at"])
    elif "ai_created_at" in ai_df.columns:
        ai_df["ai_created_at_dt"] = parse_timestamp_series(ai_df["ai_created_at"])
    else:
        ai_df["ai_created_at_dt"] = pd.NaT

    for col in ("language", "topics", "model_name"):
        if col not in ai_df.columns:
            ai_df[col] = pd.NA

    ai_df = ai_df.drop_duplicates(subset=["review_id"], keep="last").reset_index(drop=True)
    return ai_df[["review_id", "language", "sentiment", "topics", "model_name", "ai_created_at_dt"]], total_rows


def load_reviews_and_ai(
    con: duckdb.DuckDBPyConnection,
    reviews_df: pd.DataFrame,
    ai_path: Optional[Path],
    summary: LoadSummary,
) -> None:
    if reviews_df.empty:
        return

    app_map = {app_id: app_key for app_key, app_id, _, _ in APPS_CATALOG}
    df = reviews_df.copy()
    df["app_key"] = df["app_id"].map(app_map).astype(int)
    df["date_key"] = df["review_created_at_dt"].dt.strftime("%Y%m%d").astype(int)
    upsert_dim_date(con, df["review_created_at_dt"])

    ai_df, ai_total_rows = load_ai_answers(ai_path)
    summary.ai_total_rows = ai_total_rows

    if not ai_df.empty:
        ai_renamed = ai_df.rename(columns={"topics": "topics_raw"})
        df = df.merge(ai_renamed, on="review_id", how="left")
        summary.ai_matched_rows = int(df["sentiment"].notna().sum())
    else:
        df["language"] = pd.NA
        df["sentiment"] = pd.NA
        df["topics_raw"] = pd.NA
        df["model_name"] = pd.NA
        df["ai_created_at_dt"] = pd.NaT

    now_algeria = pd.Timestamp.now(tz=ALGERIA_TZ).tz_localize(None)

    fact_payload = pd.DataFrame(
        {
            "review_id": df["review_id"].astype("string"),
            "app_key": df["app_key"].astype(int),
            "date_key": df["date_key"].astype(int),
            "review_created_at": df["review_created_at_dt"],
            "rating": df["rating"].astype(int),
            "review_text": df["review_text"].astype("string"),
            "likes": df["likes"].astype(int),
            "app_version": df["app_version"].astype("string"),
            "developer_reply": df["developer_reply"].astype("string"),
            "developer_reply_at": df["developer_reply_at_dt"],
            "source_version": df["source_version"].astype("string"),
            "collected_at": df["collected_at_dt"],
            "language": df["language"].astype("string"),
            "sentiment": df["sentiment"].astype("string"),
            "model_name": df["model_name"].astype("string"),
            "ai_created_at": df["ai_created_at_dt"],
            "updated_at": now_algeria,
        }
    )

    con.register("tmp_fact_reviews", fact_payload)
    try:
        con.execute(
            """
            INSERT INTO fact_reviews (
                review_id, app_key, date_key, review_created_at, rating, review_text,
                likes, app_version, developer_reply, developer_reply_at, source_version,
                collected_at, language, sentiment, model_name, ai_created_at, updated_at
            )
            SELECT
                review_id, app_key, date_key, review_created_at, rating, review_text,
                likes, app_version, developer_reply, developer_reply_at, source_version,
                collected_at, language, sentiment, model_name, ai_created_at, updated_at
            FROM tmp_fact_reviews
            ON CONFLICT (review_id) DO NOTHING
            """
        )
    finally:
        con.unregister("tmp_fact_reviews")

    summary.clean_review_rows = len(fact_payload)

    topic_map = {name: key for key, name, _ in TOPICS_CATALOG}
    parsed_lists = parse_topics_column(df["topics_raw"])
    bridge_pairs: List[Tuple[str, int]] = []
    for review_id, topics in zip(df["review_id"].tolist(), parsed_lists):
        for topic_name in topics:
            t_key = topic_map.get(topic_name)
            if t_key is not None:
                bridge_pairs.append((str(review_id), t_key))

    if bridge_pairs:
        df_bridge = pd.DataFrame(bridge_pairs, columns=["review_id", "topic_key"]).drop_duplicates()
        con.register("tmp_bridge", df_bridge)
        try:
            con.execute(
                """
                INSERT INTO bridge_review_topic (review_id, topic_key)
                SELECT review_id, topic_key
                FROM tmp_bridge
                ON CONFLICT (review_id, topic_key) DO NOTHING
                """
            )
        finally:
            con.unregister("tmp_bridge")
        summary.bridge_rows_input = len(df_bridge)


def load_daily_figures(con: duckdb.DuckDBPyConnection, stats_path: Optional[Path]) -> int:
    if stats_path is None or not stats_path.exists():
        return 0

    df = read_csv_safe(stats_path)
    if df.empty:
        return 0

    app_map = {app_id: app_key for app_key, app_id, _, _ in APPS_CATALOG}
    df["app_id"] = df["app_id"].astype("string").str.strip()
    df = df.loc[df["app_id"].isin(app_map)].copy()
    if df.empty:
        return 0

    df["app_key"] = df["app_id"].map(app_map).astype(int)
    df["snapshot_dt"] = parse_timestamp_series(df["snapshot_date"])
    df = df.loc[df["snapshot_dt"].notna()].copy()
    if df.empty:
        return 0

    df["date_key"] = df["snapshot_dt"].dt.strftime("%Y%m%d").astype(int)
    upsert_dim_date(con, df["snapshot_dt"])

    for col in DAILY_INT_COLUMNS:
        if col not in df.columns:
            df[col] = pd.NA
        df[col] = pd.to_numeric(df[col], errors="coerce").astype("Int64")

    payload = pd.DataFrame(
        {
            "app_key": df["app_key"].astype(int),
            "date_key": df["date_key"].astype(int),
            "installs": df["installs"],
            "average_score": pd.to_numeric(df.get("average_score"), errors="coerce"),
            "total_ratings": df["total_ratings"],
            "total_reviews": df["total_reviews"],
            "app_version": df.get("app_version", pd.NA),
            "star_1_count": df["star_1_count"],
            "star_2_count": df["star_2_count"],
            "star_3_count": df["star_3_count"],
            "star_4_count": df["star_4_count"],
            "star_5_count": df["star_5_count"],
            "source": df.get("source", "google_play"),
            "collected_at": parse_timestamp_series(df.get("collected_at", pd.Series(dtype=str))),
        }
    ).drop_duplicates(subset=["app_key", "date_key"], keep="last")

    con.register("tmp_daily", payload)
    try:
        con.execute(
            """
            INSERT INTO fact_daily_figures (
                app_key, date_key, installs, average_score, total_ratings, total_reviews,
                app_version, star_1_count, star_2_count, star_3_count, star_4_count,
                star_5_count, source, collected_at
            )
            SELECT
                app_key, date_key, installs, average_score, total_ratings, total_reviews,
                app_version, star_1_count, star_2_count, star_3_count, star_4_count,
                star_5_count, source, collected_at
            FROM tmp_daily
            ON CONFLICT (app_key, date_key) DO NOTHING
            """
        )
    finally:
        con.unregister("tmp_daily")

    return len(payload)


def print_summary(summary: LoadSummary) -> None:
    print("--- Warehouse Load Summary ---")
    print(f"DB Path               : {summary.db_path}")
    print(f"Review Sources        : {[str(p) for p in summary.review_sources]}")
    print(f"Daily Stats Source    : {summary.daily_stats_source or 'Not found'}")
    print(
        f"AI Answers Source     : {summary.ai_answers_source or 'Not found'} "
        f"(rows={summary.ai_total_rows})"
    )
    print(f"Raw Review Rows       : {summary.raw_review_rows}")
    print(f"Reviews Loaded        : {summary.clean_review_rows}")
    print(f"AI Matched Rows       : {summary.ai_matched_rows}")
    print(f"Bridge Rows Input     : {summary.bridge_rows_input}")
    print(f"Daily Stats Loaded    : {summary.daily_stats_loaded}")
    print(
        f"Totals in DB          : fact_reviews={summary.fact_reviews_total}, "
        f"fact_daily_figures={summary.fact_daily_total}, bridge_review_topic={summary.bridge_total}"
    )


def parse_args(argv: Optional[Sequence[str]] = None) -> argparse.Namespace:
    dwh_dir = Path(__file__).resolve().parent
    repo_root = dwh_dir.parent

    parser = argparse.ArgumentParser(description="Build DZ Digital Pulse DuckDB warehouse.")
    parser.add_argument("--db", type=Path, default=dwh_dir / "dz_digital_pulse.duckdb")
    parser.add_argument("--schema", type=Path, default=dwh_dir / "schema.sql")
    parser.add_argument("--reviews", type=Path, nargs="*", default=None)
    parser.add_argument("--daily-stats", type=Path, default=None)
    parser.add_argument("--ai-answers", type=Path, default=None)
    parser.add_argument(
        "--in-place",
        action="store_true",
        help="Write directly to --db instead of atomic temporary rebuild.",
    )
    parser.add_argument("--verbose", action="store_true")
    return parser.parse_args(argv)


def main(argv: Optional[Sequence[str]] = None) -> int:
    args = parse_args(argv)
    configure_logging(args.verbose)

    dwh_dir = Path(__file__).resolve().parent
    repo_root = dwh_dir.parent

    default_reviews, default_stats, default_ai = discover_default_sources(repo_root)
    review_sources = args.reviews if args.reviews is not None else default_reviews
    stats_source = args.daily_stats if args.daily_stats is not None else default_stats
    ai_source = args.ai_answers if args.ai_answers is not None else default_ai

    target_db = args.db.resolve()
    target_db.parent.mkdir(parents=True, exist_ok=True)

    build_db = target_db if args.in_place else target_db.with_suffix(".building.duckdb")
    if not args.in_place and build_db.exists():
        build_db.unlink()

    summary = LoadSummary(
        db_path=target_db,
        review_sources=[Path(p).resolve() for p in review_sources],
        daily_stats_source=Path(stats_source).resolve() if stats_source else None,
        ai_answers_source=Path(ai_source).resolve() if ai_source else None,
    )

    con = duckdb.connect(str(build_db))
    try:
        init_database(con, args.schema.resolve())
        reviews_df, raw_rows = load_reviews_sources(summary.review_sources)
        summary.raw_review_rows = raw_rows
        load_reviews_and_ai(con, reviews_df, summary.ai_answers_source, summary)
        summary.daily_stats_loaded = load_daily_figures(con, summary.daily_stats_source)

        totals = con.execute(
            """
            SELECT
                (SELECT COUNT(*) FROM fact_reviews),
                (SELECT COUNT(*) FROM fact_daily_figures),
                (SELECT COUNT(*) FROM bridge_review_topic)
            """
        ).fetchone()
        summary.fact_reviews_total = int(totals[0])
        summary.fact_daily_total = int(totals[1])
        summary.bridge_total = int(totals[2])
    finally:
        con.close()

    if not args.in_place:
        shutil.move(str(build_db), str(target_db))

    print_summary(summary)
    return 0


if __name__ == "__main__":
    sys.exit(main())