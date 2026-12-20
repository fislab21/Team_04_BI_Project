-- =========================================================
-- DZ Digital Pulse | Team 04 | Part 3: OLAP Operations (DuckDB)
-- =========================================================

-- 1. Roll-up: تجميع المراجعات من المستوى اليومي إلى مستوى الشهر والتطبيق
SELECT
    a.app_name,
    d.year,
    d.month,
    d.month_name,
    COUNT(*) AS total_reviews,
    ROUND(AVG(r.rating), 2) AS avg_rating
FROM fact_reviews r
JOIN dim_app a  ON r.app_key = a.app_key
JOIN dim_date d ON r.date_key = d.date_key
GROUP BY ROLLUP (a.app_name, d.year, d.month, d.month_name)
ORDER BY a.app_name NULLS LAST, d.year NULLS LAST, d.month NULLS LAST;

-- 2. Drill-down: الانتقال من شهر محدد (مثال: 2026-12) إلى الأيام التفصيلية
SELECT
    a.app_name,
    d.full_date,
    COUNT(*) AS reviews_count,
    ROUND(AVG(r.rating), 2) AS avg_rating,
    COUNT(*) FILTER (WHERE r.rating <= 2) AS low_star_reviews
FROM fact_reviews r
JOIN dim_app a  ON r.app_key = a.app_key
JOIN dim_date d ON r.date_key = d.date_key
WHERE d.year = 2026 AND d.month = 12
GROUP BY a.app_name, d.full_date
ORDER BY d.full_date, a.app_name;

-- 3. Slice: اختيار شريحة واحدة (تطبيق Djezzy فقط)
SELECT
    d.year,
    d.month,
    COUNT(*) AS total_reviews,
    ROUND(AVG(r.rating), 2) AS avg_rating
FROM fact_reviews r
JOIN dim_app a  ON r.app_key = a.app_key
JOIN dim_date d ON r.date_key = d.date_key
WHERE a.app_id = 'com.djezzy.internet'
GROUP BY d.year, d.month
ORDER BY d.year, d.month;

-- 4. Dice: اختيار مكعب فرعي (تطبيقان + فترة محددة + تقييمات منخفضة 1 أو 2)
SELECT
    a.app_name,
    r.rating,
    COUNT(*) AS reviews_count
FROM fact_reviews r
JOIN dim_app a  ON r.app_key = a.app_key
JOIN dim_date d ON r.date_key = d.date_key
WHERE a.app_id IN ('com.djezzy.internet', 'com.algeria.selfcare.app.android')
  AND d.full_date BETWEEN DATE '2026-12-01' AND DATE '2026-12-20'
  AND r.rating IN (1, 2)
GROUP BY a.app_name, r.rating
ORDER BY a.app_name, r.rating;

-- 5. Pivot: مقارنة التطبيقات الأربعة حسب التقييم (1..5 نجوم) في جدول تحليلي
PIVOT (
    SELECT
        a.app_name,
        r.rating,
        r.review_id
    FROM fact_reviews r
    JOIN dim_app a ON r.app_key = a.app_key
)
ON rating
USING COUNT(review_id)
GROUP BY app_name
ORDER BY app_name;