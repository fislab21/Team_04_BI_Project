-- =========================================================
-- DZ Digital Pulse | Team 04 | Part 3: Data Warehouse Schema
-- Engine: DuckDB
-- =========================================================

-- 1. بعد التطبيقات (Dimension: Apps)
CREATE TABLE IF NOT EXISTS dim_app (
    app_key        INTEGER PRIMARY KEY,
    app_id         VARCHAR NOT NULL UNIQUE,   -- مثال: com.djezzy.internet
    app_name       VARCHAR NOT NULL,          -- مثال: Djezzy
    sector         VARCHAR NOT NULL DEFAULT 'TEL'
);

-- 2. بعد التاريخ (Dimension: Date)
CREATE TABLE IF NOT EXISTS dim_date (
    date_key       INTEGER PRIMARY KEY,       -- صيغة YYYYMMDD
    full_date      DATE    NOT NULL UNIQUE,
    year           SMALLINT NOT NULL,
    month          SMALLINT NOT NULL,
    month_name     VARCHAR  NOT NULL,
    day            SMALLINT NOT NULL
);

-- 3. بعد المواضيع (Dimension: Topics - متوافق مع enrich.py)
CREATE TABLE IF NOT EXISTS dim_topic (
    topic_key      INTEGER PRIMARY KEY,
    topic_name     VARCHAR NOT NULL UNIQUE,   -- مثال: login, billing_invoice
    topic_category VARCHAR NOT NULL           -- issue | feature | general | other
);

-- 4. جدول الحقائق الرئيسي للتعليقات (Granularity: 1 row per review_id)
CREATE TABLE IF NOT EXISTS fact_reviews (
    review_id          VARCHAR PRIMARY KEY,
    app_key            INTEGER NOT NULL REFERENCES dim_app(app_key),
    date_key           INTEGER NOT NULL REFERENCES dim_date(date_key),
    review_created_at  TIMESTAMP NOT NULL,
    rating             TINYINT NOT NULL CHECK (rating BETWEEN 1 AND 5),
    review_text        VARCHAR NOT NULL,
    likes              INTEGER NOT NULL DEFAULT 0,
    app_version        VARCHAR,
    developer_reply    VARCHAR,
    developer_reply_at TIMESTAMP,
    source_version     VARCHAR,
    collected_at       TIMESTAMP,
    -- حقول إثراء الذكاء الاصطناعي (تبقى NULL إذا لم يصل تحليل AI بعد)
    language           VARCHAR,
    sentiment          VARCHAR CHECK (sentiment IS NULL OR sentiment IN ('negative', 'neutral', 'positive')),
    model_name         VARCHAR,
    ai_created_at      TIMESTAMP,
    updated_at         TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
);

-- 5. جدول الجسر لربط التعليقات بالمواضيع المتعددة (يمنع تكرار التعليق)
CREATE TABLE IF NOT EXISTS bridge_review_topic (
    review_id      VARCHAR NOT NULL REFERENCES fact_reviews(review_id),
    topic_key      INTEGER NOT NULL REFERENCES dim_topic(topic_key),
    PRIMARY KEY (review_id, topic_key)
);

-- 6. جدول الحقائق للإحصاءات اليومية (Granularity: 1 row per app_key + date_key)
-- مطابق لأسماء الأعمدة الفعلية في daily_app_statistics.csv
CREATE TABLE IF NOT EXISTS fact_daily_figures (
    app_key         INTEGER NOT NULL REFERENCES dim_app(app_key),
    date_key        INTEGER NOT NULL REFERENCES dim_date(date_key),
    installs        BIGINT,
    average_score   DOUBLE,
    total_ratings   BIGINT,
    total_reviews   BIGINT,
    app_version     VARCHAR,
    star_1_count    BIGINT,
    star_2_count    BIGINT,
    star_3_count    BIGINT,
    star_4_count    BIGINT,
    star_5_count    BIGINT,
    source          VARCHAR,
    collected_at    TIMESTAMP,
    PRIMARY KEY (app_key, date_key)
);

-- فهارس مساعدة لتسريع استعلامات KPIs و OLAP
CREATE INDEX IF NOT EXISTS idx_fact_reviews_app_date
    ON fact_reviews(app_key, date_key);

CREATE INDEX IF NOT EXISTS idx_fact_reviews_sentiment
    ON fact_reviews(sentiment);

CREATE INDEX IF NOT EXISTS idx_bridge_topic_key
    ON bridge_review_topic(topic_key);