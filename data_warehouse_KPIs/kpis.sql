-- =========================================================
-- DZ Digital Pulse | Team 04 | Part 3: KPIs Queries (DuckDB)
-- ملاحظة: لا تُعدّ المراجعات عبر bridge_review_topic لتجنب التكرار.
-- =========================================================

-- 1. Satisfaction (الرضا الشهري: متوسط التقييم، Net Sentiment، والترتيب 1..4)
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
            100.0 * COUNT(*) FILTER (WHERE r.sentiment = 'positive') / NULLIF(COUNT(r.sentiment), 0),
            2
        ) AS positive_pct,
        ROUND(
            100.0 * COUNT(*) FILTER (WHERE r.sentiment = 'negative') / NULLIF(COUNT(r.sentiment), 0),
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
    JOIN dim_app a  ON r.app_key = a.app_key
    JOIN dim_date d ON r.date_key = d.date_key
    GROUP BY a.app_name, d.year, d.month, d.month_name
)
SELECT
    *,
    DENSE_RANK() OVER (PARTITION BY year, month ORDER BY avg_rating DESC, net_sentiment DESC NULLS LAST) AS rating_rank,
    CASE WHEN total_reviews < 30 THEN 'WARNING: SMALL SAMPLE (<30)' ELSE 'OK' END AS sample_warning
FROM monthly_stats
ORDER BY year, month, rating_rank;

-- 2. Unhappy Users (نسبة السلبيات اليومية + المتوسط المتحرك لـ 7 أيام)
WITH daily_sent AS (
    SELECT
        a.app_name,
        d.full_date,
        COUNT(*) AS total_reviews,
        COUNT(r.sentiment) AS ai_labeled_reviews,
        COUNT(*) FILTER (WHERE r.sentiment = 'negative') AS negative_reviews,
        100.0 * COUNT(*) FILTER (WHERE r.sentiment = 'negative') / NULLIF(COUNT(r.sentiment), 0) AS negative_rate_pct
    FROM fact_reviews r
    JOIN dim_app a  ON r.app_key = a.app_key
    JOIN dim_date d ON r.date_key = d.date_key
    GROUP BY a.app_name, d.full_date
)
SELECT
    app_name,
    full_date,
    total_reviews,
    ai_labeled_reviews,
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
    CASE WHEN total_reviews < 30 THEN 'WARNING: SMALL SAMPLE (<30)' ELSE 'OK' END AS sample_warning
FROM daily_sent
ORDER BY app_name, full_date;

-- 3. Developer Replies (نسبة الردود ووسيط زمن الرد بالساعات)
SELECT
    a.app_name,
    COUNT(*) AS total_reviews,
    COUNT(*) FILTER (WHERE r.developer_reply IS NOT NULL AND TRIM(r.developer_reply) <> '') AS replied_reviews,
    ROUND(
        100.0 * COUNT(*) FILTER (WHERE r.developer_reply IS NOT NULL AND TRIM(r.developer_reply) <> '')
        / NULLIF(COUNT(*), 0),
        2
    ) AS reply_rate_pct,
    ROUND(
        MEDIAN(
            CASE
                WHEN r.developer_reply_at IS NOT NULL AND r.developer_reply_at >= r.review_created_at
                THEN EXTRACT(EPOCH FROM (r.developer_reply_at - r.review_created_at)) / 3600.0
            END
        ),
        2
    ) AS median_reply_time_hours,
    CASE WHEN COUNT(*) < 30 THEN 'WARNING: SMALL SAMPLE (<30)' ELSE 'OK' END AS sample_warning
FROM fact_reviews r
JOIN dim_app a ON r.app_key = a.app_key
GROUP BY a.app_name
ORDER BY reply_rate_pct DESC;

-- 4. Top 3 Topics لكل تطبيق ولكل شهر (يتطلب تعبئة bridge_review_topic من AI)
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
    JOIN dim_app a      ON r.app_key = a.app_key
    JOIN dim_date d     ON r.date_key = d.date_key
    JOIN dim_topic t    ON b.topic_key = t.topic_key
    GROUP BY a.app_name, d.year, d.month, t.topic_name
)
SELECT
    app_name,
    year,
    month,
    topic_rank,
    topic_name,
    review_mentions
FROM topic_counts
WHERE topic_rank <= 3
ORDER BY year, month, app_name, topic_rank;

-- 5. Fair Comparison: Negative Reviews per 100,000 Installs (على أيام الإحصاءات اليومية فقط)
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
    ROUND(
        100000.0 * COALESCE(n.negative_reviews_ai, 0) / NULLIF(f.installs, 0),
        4
    ) AS neg_per_100k_installs_ai,
    ROUND(
        100000.0 * COALESCE(n.low_star_reviews_fallback, 0) / NULLIF(f.installs, 0),
        4
    ) AS low_star_1_2_per_100k_installs
FROM fact_daily_figures f
JOIN dim_app a  ON f.app_key = a.app_key
JOIN dim_date d ON f.date_key = d.date_key
LEFT JOIN daily_neg n ON f.app_key = n.app_key AND f.date_key = n.date_key
ORDER BY d.full_date, a.app_name;

-- 6A. مؤشر إضافي 1: Weighted Star Rating من التوزيع اليومي للنجوم (أدق من AVG للتقييمات اليومية)
SELECT
    a.app_name,
    d.full_date,
    f.total_ratings,
    ROUND(
        (
            1.0 * f.star_1_count + 2.0 * f.star_2_count + 3.0 * f.star_3_count
            + 4.0 * f.star_4_count + 5.0 * f.star_5_count
        ) / NULLIF(f.star_1_count + f.star_2_count + f.star_3_count + f.star_4_count + f.star_5_count, 0),
        3
    ) AS weighted_rating_from_histogram,
    ROUND(f.average_score, 3) AS store_average_score
FROM fact_daily_figures f
JOIN dim_app a  ON f.app_key = a.app_key
JOIN dim_date d ON f.date_key = d.date_key
ORDER BY d.full_date, a.app_name;

-- 6B. مؤشر إضافي 2: High-Impact Complaints Share (نسبة المراجعات السلبية ذات الإعجابات العالية >= 5)
SELECT
    a.app_name,
    COUNT(*) FILTER (WHERE r.sentiment = 'negative') AS negative_reviews,
    COUNT(*) FILTER (WHERE r.sentiment = 'negative' AND r.likes >= 5) AS high_like_negative_reviews,
    ROUND(
        100.0 * COUNT(*) FILTER (WHERE r.sentiment = 'negative' AND r.likes >= 5)
        / NULLIF(COUNT(*) FILTER (WHERE r.sentiment = 'negative'), 0),
        2
    ) AS high_like_neg_share_pct
FROM fact_reviews r
JOIN dim_app a ON r.app_key = a.app_key
GROUP BY a.app_name
ORDER BY high_like_neg_share_pct DESC NULLS LAST;

-- 6C. مؤشر إضافي 3: AI Coverage Rate (نسبة المراجعات التي وصلها تحليل AI فعليًا)
SELECT
    a.app_name,
    COUNT(*) AS total_reviews,
    COUNT(r.sentiment) AS labeled_reviews,
    ROUND(100.0 * COUNT(r.sentiment) / NULLIF(COUNT(*), 0), 2) AS ai_coverage_pct
FROM fact_reviews r
JOIN dim_app a ON r.app_key = a.app_key
GROUP BY a.app_name
ORDER BY ai_coverage_pct DESC, a.app_name;