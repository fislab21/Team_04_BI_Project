from __future__ import annotations

import argparse
from pathlib import Path
from typing import Dict, List, Optional
from zoneinfo import ZoneInfo

import duckdb
import pandas as pd

ALGERIA_TZ = ZoneInfo("Africa/Algiers")

APPS_CATALOG = [
    (1, "com.djezzy.internet", "Djezzy", "TEL"),
    (2, "com.algeria.selfcare.app.android", "My Ooredoo Algeria", "TEL"),
    (3, "dz.mobilis.mcare", "MobilisCare", "TEL"),
    (4, "com.at.dz", "MY IDOOM", "TEL"),
]

TOPICS_CATALOG = [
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

VALID_SENTIMENTS = {"negative", "neutral", "positive"}


def parse_timestamp_series(series: pd.Series) -> pd.Series:
    """يدعم صيغ التاريخ المختلفة (ISO، DD/MM/YYYY، Unix epoch) ويعيدها بتوقيت الجزائر."""
    s = series.astype("string").str.strip()
    numeric_mask = s.str.fullmatch(r"\d{9,13}", na=False)

    parsed = pd.Series(pd.NaT, index=series.index, dtype="datetime64[ns, Africa/Algiers]")

    if numeric_mask.any():
        num_vals = pd.to_numeric(s[numeric_mask], errors="coerce")
        sec_vals = num_vals.where(num_vals < 10**11, num_vals / 1000.0)
        dt_num = pd.to_datetime(sec_vals, unit="s", utc=True, errors="coerce").dt.tz_convert(ALGERIA_TZ)
        parsed.loc[numeric_mask] = dt_num

    rem_mask = ~numeric_mask
    if rem_mask.any():
        rem_s = s[rem_mask]
        dt_dmy = pd.to_datetime(rem_s, format="%d/%m/%Y %H:%M:%S", errors="coerce")
        dt_dmy = dt_dmy.dt.tz_localize(ALGERIA_TZ, nonexistent="shift_forward", ambiguous="NaT")

        missing_mask = dt_dmy.isna()
        dt_iso = pd.Series(pd.NaT, index=rem_s.index, dtype="datetime64[ns, Africa/Algiers]")
        if missing_mask.any():
            dt_utc = pd.to_datetime(rem_s[missing_mask], format="ISO8601", errors="coerce", utc=True)
            still_na = dt_utc.isna()
            if still_na.any():
                fallback_vals = [
                    pd.to_datetime(val, errors="coerce", utc=True) if pd.notna(val) else pd.NaT
                    for val in rem_s[missing_mask][still_na]
                ]
                dt_utc.loc[still_na] = pd.to_datetime(fallback_vals, utc=True, errors="coerce")
            dt_iso.loc[missing_mask] = dt_utc.dt.tz_convert(ALGERIA_TZ)

        dt_combined = dt_dmy.combine_first(dt_iso)
        parsed.loc[rem_mask] = dt_combined

    return parsed.dt.tz_localize(None)


def resolve_existing_path(candidates: List[Path]) -> Optional[Path]:
    for p in candidates:
        if p.exists() and p.is_file():
            return p
    return None


def init_database(con: duckdb.DuckDBPyConnection, schema_path: Path) -> None:
    sql = schema_path.read_text(encoding="utf-8")
    con.execute(sql)

    con.executemany(
        """
        INSERT INTO dim_app (app_key, app_id, app_name, sector)
        VALUES (?, ?, ?, ?)
        ON CONFLICT (app_id) DO UPDATE SET
            app_name = EXCLUDED.app_name,
            sector = EXCLUDED.sector
        """,
        APPS_CATALOG,
    )

    con.executemany(
        """
        INSERT INTO dim_topic (topic_key, topic_name, topic_category)
        VALUES (?, ?, ?)
        ON CONFLICT (topic_name) DO UPDATE SET
            topic_category = EXCLUDED.topic_category
        """,
        TOPICS_CATALOG,
    )


def upsert_dim_date(con: duckdb.DuckDBPyConnection, dates: pd.Series) -> None:
    clean_dates = pd.to_datetime(dates, errors="coerce").dropna().dt.normalize().unique()
    if len(clean_dates) == 0:
        return

    rows = []
    for d in clean_dates:
        ts = pd.Timestamp(d)
        date_key = int(ts.strftime("%Y%m%d"))
        rows.append((date_key, ts.date(), int(ts.year), int(ts.month), ts.strftime("%B"), int(ts.day)))

    df_dates = pd.DataFrame(
        rows, columns=["date_key", "full_date", "year", "month", "month_name", "day"]
    )
    con.register("tmp_dates", df_dates)
    con.execute(
        """
        INSERT INTO dim_date (date_key, full_date, year, month, month_name, day)
        SELECT date_key, full_date, year, month, month_name, day
        FROM tmp_dates
        ON CONFLICT (date_key) DO NOTHING
        """
    )
    con.unregister("tmp_dates")


def load_reviews_sources(review_paths: List[Path]) -> pd.DataFrame:
    frames: List[pd.DataFrame] = []
    for path in review_paths:
        if not path.exists():
            continue
        df = pd.read_csv(path, dtype=str)
        if df.empty:
            continue
        frames.append(df)

    if not frames:
        return pd.DataFrame()

    combined = pd.concat(frames, ignore_index=True)

    for col in [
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
    ]:
        if col not in combined.columns:
            combined[col] = pd.NA

    combined["review_id"] = combined["review_id"].astype("string").str.strip()
    combined["app_id"] = combined["app_id"].astype("string").str.strip()
    combined["review_text"] = combined["review_text"].astype("string").fillna("").str.strip()

    combined = combined[
        combined["review_id"].notna()
        & (combined["review_id"] != "")
        & combined["app_id"].isin({a[1] for a in APPS_CATALOG})
        & (combined["review_text"] != "")
    ].copy()

    combined["rating"] = pd.to_numeric(combined["rating"], errors="coerce")
    combined = combined[combined["rating"].between(1, 5)].copy()
    combined["rating"] = combined["rating"].astype(int)

    combined["likes"] = pd.to_numeric(combined["likes"], errors="coerce").fillna(0).astype(int)
    combined["review_created_at_dt"] = parse_timestamp_series(combined["review_created_at"])
    combined = combined[combined["review_created_at_dt"].notna()].copy()

    combined["developer_reply_at_dt"] = parse_timestamp_series(combined["developer_reply_at"])
    combined["collected_at_dt"] = parse_timestamp_series(combined["collected_at"])

    combined["_sort_ts"] = combined["collected_at_dt"].fillna(combined["review_created_at_dt"])
    combined = combined.sort_values("_sort_ts").drop_duplicates(subset=["review_id"], keep="last")

    return combined


def upsert_reviews_and_ai(
    con: duckdb.DuckDBPyConnection,
    reviews_df: pd.DataFrame,
    ai_path: Optional[Path],
) -> Dict[str, int]:
    summary = {"reviews_upserted": 0, "ai_rows_matched": 0, "bridge_rows_inserted": 0}
    if reviews_df.empty:
        return summary

    app_map = {app_id: app_key for app_key, app_id, _, _ in APPS_CATALOG}
    df = reviews_df.copy()
    df["app_key"] = df["app_id"].map(app_map)
    df["date_key"] = df["review_created_at_dt"].dt.strftime("%Y%m%d").astype(int)

    upsert_dim_date(con, df["review_created_at_dt"])

    df["language"] = pd.NA
    df["sentiment"] = pd.NA
    df["topics_raw"] = pd.NA
    df["model_name"] = pd.NA
    df["ai_created_at_dt"] = pd.NaT

    if ai_path and ai_path.exists():
        ai_df = pd.read_csv(ai_path, dtype=str)
        if not ai_df.empty and "review_id" in ai_df.columns:
            ai_df["review_id"] = ai_df["review_id"].astype("string").str.strip()
            ai_df = ai_df.drop_duplicates(subset=["review_id"], keep="last")
            if "sentiment" in ai_df.columns:
                ai_df.loc[~ai_df["sentiment"].isin(VALID_SENTIMENTS), "sentiment"] = pd.NA
            if "created_at" in ai_df.columns:
                ai_df["ai_created_at_dt"] = parse_timestamp_series(ai_df["created_at"])
            else:
                ai_df["ai_created_at_dt"] = pd.NaT

            ai_cols = ["review_id"]
            for c in ["language", "sentiment", "topics", "model_name", "ai_created_at_dt"]:
                if c not in ai_df.columns:
                    ai_df[c] = pd.NA
                ai_cols.append(c)

            ai_sub = ai_df[ai_cols].rename(columns={"topics": "topics_raw"})
            df = df.drop(columns=["language", "sentiment", "topics_raw", "model_name", "ai_created_at_dt"])
            df = df.merge(ai_sub, on="review_id", how="left")
            summary["ai_rows_matched"] = int(df["sentiment"].notna().sum())

    now_algeria = pd.Timestamp.now(tz=ALGERIA_TZ).tz_localize(None)

    fact_payload = pd.DataFrame(
        {
            "review_id": df["review_id"],
            "app_key": df["app_key"].astype(int),
            "date_key": df["date_key"].astype(int),
            "review_created_at": df["review_created_at_dt"],
            "rating": df["rating"].astype(int),
            "review_text": df["review_text"],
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

    con.register("tmp_reviews", fact_payload)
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
        FROM tmp_reviews
        ON CONFLICT (review_id) DO UPDATE SET
            rating = EXCLUDED.rating,
            review_text = EXCLUDED.review_text,
            likes = EXCLUDED.likes,
            app_version = COALESCE(EXCLUDED.app_version, fact_reviews.app_version),
            developer_reply = COALESCE(EXCLUDED.developer_reply, fact_reviews.developer_reply),
            developer_reply_at = COALESCE(EXCLUDED.developer_reply_at, fact_reviews.developer_reply_at),
            collected_at = COALESCE(EXCLUDED.collected_at, fact_reviews.collected_at),
            language = COALESCE(EXCLUDED.language, fact_reviews.language),
            sentiment = COALESCE(EXCLUDED.sentiment, fact_reviews.sentiment),
            model_name = COALESCE(EXCLUDED.model_name, fact_reviews.model_name),
            ai_created_at = COALESCE(EXCLUDED.ai_created_at, fact_reviews.ai_created_at),
            updated_at = EXCLUDED.updated_at
        """
    )
    con.unregister("tmp_reviews")
    summary["reviews_upserted"] = len(fact_payload)

    topic_map = {name: key for key, name, _ in TOPICS_CATALOG}
    bridge_rows = []
    for row in df[["review_id", "topics_raw"]].itertuples(index=False):
        if pd.isna(row.topics_raw) or not str(row.topics_raw).strip():
            continue
        for raw_topic in str(row.topics_raw).split("|"):
            t = raw_topic.strip()
            if t in topic_map:
                bridge_rows.append((str(row.review_id), topic_map[t]))

    if bridge_rows:
        df_bridge = pd.DataFrame(bridge_rows, columns=["review_id", "topic_key"]).drop_duplicates()
        con.register("tmp_bridge", df_bridge)
        con.execute(
            """
            INSERT INTO bridge_review_topic (review_id, topic_key)
            SELECT review_id, topic_key
            FROM tmp_bridge
            ON CONFLICT (review_id, topic_key) DO NOTHING
            """
        )
        con.unregister("tmp_bridge")
        summary["bridge_rows_inserted"] = len(df_bridge)

    return summary


def upsert_daily_figures(con: duckdb.DuckDBPyConnection, stats_path: Optional[Path]) -> int:
    if not stats_path or not stats_path.exists():
        return 0

    df = pd.read_csv(stats_path, dtype=str)
    if df.empty:
        return 0

    app_map = {app_id: app_key for app_key, app_id, _, _ in APPS_CATALOG}
    df["app_id"] = df["app_id"].astype("string").str.strip()
    df = df[df["app_id"].isin(app_map)].copy()
    df["app_key"] = df["app_id"].map(app_map).astype(int)

    df["snapshot_dt"] = pd.to_datetime(df["snapshot_date"], errors="coerce")
    df = df[df["snapshot_dt"].notna()].copy()
    df["date_key"] = df["snapshot_dt"].dt.strftime("%Y%m%d").astype(int)
    df["collected_at_dt"] = parse_timestamp_series(df["collected_at"])

    upsert_dim_date(con, df["snapshot_dt"])

    for col in [
        "installs",
        "total_ratings",
        "total_reviews",
        "star_1_count",
        "star_2_count",
        "star_3_count",
        "star_4_count",
        "star_5_count",
    ]:
        df[col] = pd.to_numeric(df.get(col), errors="coerce").astype("Int64")

    df["average_score"] = pd.to_numeric(df.get("average_score"), errors="coerce")

    payload = pd.DataFrame(
        {
            "app_key": df["app_key"],
            "date_key": df["date_key"],
            "installs": df["installs"],
            "average_score": df["average_score"],
            "total_ratings": df["total_ratings"],
            "total_reviews": df["total_reviews"],
            "app_version": df.get("app_version", pd.NA),
            "star_1_count": df["star_1_count"],
            "star_2_count": df["star_2_count"],
            "star_3_count": df["star_3_count"],
            "star_4_count": df["star_4_count"],
            "star_5_count": df["star_5_count"],
            "source": df.get("source", "google_play"),
            "collected_at": df["collected_at_dt"],
        }
    ).drop_duplicates(subset=["app_key", "date_key"], keep="last")

    con.register("tmp_daily", payload)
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
        ON CONFLICT (app_key, date_key) DO UPDATE SET
            installs = EXCLUDED.installs,
            average_score = EXCLUDED.average_score,
            total_ratings = EXCLUDED.total_ratings,
            total_reviews = EXCLUDED.total_reviews,
            app_version = EXCLUDED.app_version,
            star_1_count = EXCLUDED.star_1_count,
            star_2_count = EXCLUDED.star_2_count,
            star_3_count = EXCLUDED.star_3_count,
            star_4_count = EXCLUDED.star_4_count,
            star_5_count = EXCLUDED.star_5_count,
            source = EXCLUDED.source,
            collected_at = EXCLUDED.collected_at
        """
    )
    con.unregister("tmp_daily")
    return len(payload)


def main() -> None:
    repo_root = Path(__file__).resolve().parent.parent
    dwh_dir = Path(__file__).resolve().parent

    parser = argparse.ArgumentParser(description="Load & incrementally update DZ Digital Pulse DuckDB warehouse.")
    parser.add_argument("--db", type=Path, default=dwh_dir / "dz_digital_pulse.duckdb")
    parser.add_argument("--schema", type=Path, default=dwh_dir / "schema.sql")
    parser.add_argument("--reviews", type=Path, nargs="*", default=None)
    parser.add_argument("--daily-stats", type=Path, default=None)
    parser.add_argument("--ai-answers", type=Path, default=None)
    args = parser.parse_args()

    etl_dir = repo_root / "data_collection_ETL"

    default_reviews = [
        p
        for p in [
            resolve_existing_path([
                etl_dir / "data" / "extracted" / "v2_reviews_raw.csv",
            ]),
            resolve_existing_path([
                etl_dir / "data" / "reviews" / "new_reviews.csv",
                etl_dir / "data" / "raw" / "reviews" / "new_reviews.csv",
            ]),
        ]
        if p is not None
    ]

    review_paths = args.reviews if args.reviews is not None else default_reviews
    stats_path = args.daily_stats or resolve_existing_path([
        etl_dir / "data" / "reviews" / "daily_app_statistics.csv",
        etl_dir / "data" / "raw" / "reviews" / "daily_app_statistics.csv",
    ])
    ai_path = args.ai_answers or resolve_existing_path([
        repo_root / "ai_enrichment" / "output" / "ai_answers.csv",
        repo_root / "ai_enrichment" / "ai_answers.csv",
    ])

    con = duckdb.connect(str(args.db))
    try:
        init_database(con, args.schema)
        reviews_df = load_reviews_sources(review_paths)
        rev_summary = upsert_reviews_and_ai(con, reviews_df, ai_path)
        daily_count = upsert_daily_figures(con, stats_path)

        total_reviews = con.execute("SELECT COUNT(*) FROM fact_reviews").fetchone()[0]
        total_daily = con.execute("SELECT COUNT(*) FROM fact_daily_figures").fetchone()[0]
        total_bridge = con.execute("SELECT COUNT(*) FROM bridge_review_topic").fetchone()[0]

        print("=== Warehouse Load Summary ===")
        print(f"DB Path            : {args.db}")
        print(f"Review Sources     : {[str(p) for p in review_paths]}")
        print(f"Daily Stats Source : {stats_path}")
        print(f"AI Answers Source  : {ai_path if ai_path and ai_path.exists() else 'Not found (AI fields kept NULL)'}")
        print(f"Reviews Upserted   : {rev_summary['reviews_upserted']}")
        print(f"AI Matched Rows    : {rev_summary['ai_rows_matched']}")
        print(f"Bridge Rows Input  : {rev_summary['bridge_rows_inserted']}")
        print(f"Daily Stats Loaded : {daily_count}")
        print(f"Totals in DB       : fact_reviews={total_reviews}, fact_daily_figures={total_daily}, bridge_review_topic={total_bridge}")
    finally:
        con.close()


if __name__ == "__main__":
    main()