from __future__ import annotations

from pathlib import Path
import duckdb


def run_tests(db_path: Path) -> None:
    if not db_path.exists():
        raise FileNotFoundError(f"Database not found: {db_path}")

    con = duckdb.connect(str(db_path), read_only=True)
    try:
        # 1. وجود الجداول الستة
        expected_tables = {
            "dim_app",
            "dim_date",
            "dim_topic",
            "fact_reviews",
            "bridge_review_topic",
            "fact_daily_figures",
        }
        existing = {row[0] for row in con.execute("SHOW TABLES").fetchall()}
        missing = expected_tables - existing
        assert not missing, f"Missing tables: {missing}"

        # 2. عدم تكرار review_id
        dup_reviews = con.execute(
            "SELECT COUNT(*) - COUNT(DISTINCT review_id) FROM fact_reviews"
        ).fetchone()[0]
        assert dup_reviews == 0, f"Duplicate review_id found: {dup_reviews}"

        # 3. عدم وجود orphan records
        orphan_app = con.execute(
            """
            SELECT COUNT(*) FROM fact_reviews r
            LEFT JOIN dim_app a ON r.app_key = a.app_key
            WHERE a.app_key IS NULL
            """
        ).fetchone()[0]
        assert orphan_app == 0, f"Orphan app_key in fact_reviews: {orphan_app}"

        orphan_date = con.execute(
            """
            SELECT COUNT(*) FROM fact_reviews r
            LEFT JOIN dim_date d ON r.date_key = d.date_key
            WHERE d.date_key IS NULL
            """
        ).fetchone()[0]
        assert orphan_date == 0, f"Orphan date_key in fact_reviews: {orphan_date}"

        # 4. صحة نطاق التقييمات (1..5)
        invalid_ratings = con.execute(
            "SELECT COUNT(*) FROM fact_reviews WHERE rating NOT BETWEEN 1 AND 5"
        ).fetchone()[0]
        assert invalid_ratings == 0, f"Invalid ratings: {invalid_ratings}"

        # 5. صحة قيم sentiment (إما NULL أو ضمن القيم المسموحة)
        invalid_sentiments = con.execute(
            """
            SELECT COUNT(*) FROM fact_reviews
            WHERE sentiment IS NOT NULL
              AND sentiment NOT IN ('negative', 'neutral', 'positive')
            """
        ).fetchone()[0]
        assert invalid_sentiments == 0, f"Invalid sentiments: {invalid_sentiments}"

        # 6. عدم تكرار (review_id, topic_key) في الجسر
        dup_bridge = con.execute(
            """
            SELECT COUNT(*) - COUNT(DISTINCT (review_id, topic_key))
            FROM bridge_review_topic
            """
        ).fetchone()[0]
        assert dup_bridge == 0, f"Duplicate bridge rows: {dup_bridge}"

        # 7. عدم تكرار المفتاح المركب في fact_daily_figures
        dup_daily = con.execute(
            """
            SELECT COUNT(*) - COUNT(DISTINCT (app_key, date_key))
            FROM fact_daily_figures
            """
        ).fetchone()[0]
        assert dup_daily == 0, f"Duplicate daily rows: {dup_daily}"

        # 8. التحقق من تشغيل ملفات SQL دون أخطاء
        dwh_dir = Path(__file__).resolve().parent
        for sql_file in ["kpis.sql", "olap_examples.sql"]:
            sql_text = (dwh_dir / sql_file).read_text(encoding="utf-8")
            statements = [s.strip() for s in sql_text.split(";") if s.strip()]
            assert statements, f"No SQL statements in {sql_file}"
            for idx, stmt in enumerate(statements, start=1):
                con.execute(stmt).fetchall()
            print(f"[PASS] {sql_file}: {len(statements)} statements executed.")

        print("[PASS] All warehouse integrity tests passed.")
    finally:
        con.close()


if __name__ == "__main__":
    default_db = Path(__file__).resolve().parent / "dz_digital_pulse.duckdb"
    run_tests(default_db)