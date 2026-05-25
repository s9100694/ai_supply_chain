-- migrations/001_init.sql
-- Phase 1: 核心 8 張資料表 + supply_chain_mapping
-- 使用純 PostgreSQL 16，不需要 TimescaleDB

-- ============================================================
-- 表 1: API 定價歷史
-- ============================================================
CREATE TABLE api_pricing (
    time                TIMESTAMPTZ NOT NULL,
    provider            TEXT NOT NULL,
    model_name          TEXT NOT NULL,
    model_tier          TEXT NOT NULL,
    input_price_per_m   NUMERIC(12,4),
    output_price_per_m  NUMERIC(12,4),
    cache_input_price   NUMERIC(12,4),
    batch_input_price   NUMERIC(12,4),
    batch_output_price  NUMERIC(12,4),
    source_url          TEXT,
    scraped_at          TIMESTAMPTZ DEFAULT now()
);
CREATE INDEX idx_api_pricing_provider ON api_pricing (provider, model_tier, time DESC);

-- ============================================================
-- 表 2: 開源模型熱度（HuggingFace / Ollama）
-- ============================================================
CREATE TABLE oss_model_traction (
    time            TIMESTAMPTZ NOT NULL,
    platform        TEXT NOT NULL,
    model_id        TEXT NOT NULL,
    model_family    TEXT,
    param_size      TEXT,
    downloads       BIGINT,
    downloads_delta BIGINT,
    likes           INTEGER,
    trending_rank   INTEGER,
    source_url      TEXT,
    scraped_at      TIMESTAMPTZ DEFAULT now()
);
CREATE INDEX idx_oss_traction_family ON oss_model_traction (model_family, platform, time DESC);

-- ============================================================
-- 表 3: GitHub AI Infra Repos 活躍度
-- ============================================================
CREATE TABLE github_repo_metrics (
    time                    TIMESTAMPTZ NOT NULL,
    repo_full_name          TEXT NOT NULL,
    category                TEXT NOT NULL,
    stars                   INTEGER,
    forks                   INTEGER,
    open_issues             INTEGER,
    stars_delta_7d          INTEGER,
    commits_delta_7d        INTEGER,
    contributors_delta_30d  INTEGER,
    latest_release          TEXT,
    release_date            DATE,
    scraped_at              TIMESTAMPTZ DEFAULT now()
);
CREATE INDEX idx_github_repo_name ON github_repo_metrics (repo_full_name, time DESC);

-- ============================================================
-- 表 4: 雲廠商 Token 揭露
-- ============================================================
CREATE TABLE cloud_token_disclosures (
    time            TIMESTAMPTZ NOT NULL,
    company         TEXT NOT NULL,
    metric_type     TEXT NOT NULL,
    value           NUMERIC(20,4),
    unit            TEXT,
    period          TEXT,
    source_type     TEXT NOT NULL,
    source_url      TEXT,
    quote_snippet   TEXT,
    confidence      TEXT DEFAULT 'confirmed',
    scraped_at      TIMESTAMPTZ DEFAULT now()
);
CREATE INDEX idx_cloud_token_company ON cloud_token_disclosures (company, metric_type, time DESC);

-- ============================================================
-- 表 5: IR / Blog RSS 條目追蹤
-- ============================================================
CREATE TABLE ir_rss_entries (
    id              SERIAL PRIMARY KEY,
    feed_url        TEXT NOT NULL,
    entry_id        TEXT NOT NULL,
    title           TEXT,
    published_at    TIMESTAMPTZ,
    link            TEXT,
    company         TEXT NOT NULL,
    content_snippet TEXT,
    is_processed    BOOLEAN DEFAULT FALSE,
    created_at      TIMESTAMPTZ DEFAULT now(),
    UNIQUE(feed_url, entry_id)
);
CREATE INDEX idx_ir_rss_company ON ir_rss_entries (company, published_at DESC);

-- ============================================================
-- 表 6: 供應鏈映射（靜態參考資料）
-- estimated_lag_weeks / earnings_confirmed / last_checked_quarter
-- 已整合至 CREATE TABLE（不另用 ALTER）
-- ============================================================
CREATE TABLE supply_chain_mapping (
    id                      SERIAL PRIMARY KEY,
    signal_category         TEXT NOT NULL,
    tier                    INTEGER NOT NULL,
    stock_symbol            TEXT NOT NULL,
    stock_name              TEXT NOT NULL,
    market                  TEXT NOT NULL,
    sub_sector              TEXT,
    notes                   TEXT,
    estimated_lag_weeks     INTEGER,
    earnings_confirmed      BOOLEAN DEFAULT FALSE,
    last_checked_quarter    TEXT,
    is_active               BOOLEAN DEFAULT TRUE,
    updated_at              TIMESTAMPTZ DEFAULT now(),
    UNIQUE(signal_category, stock_symbol)
);
CREATE INDEX idx_mapping_signal ON supply_chain_mapping (signal_category, tier);

-- ============================================================
-- 表 7: GPU 租賃價格
-- ============================================================
CREATE TABLE gpu_rental_pricing (
    time            TIMESTAMPTZ NOT NULL,
    platform        TEXT NOT NULL,
    gpu_model       TEXT NOT NULL,
    price_per_hour  NUMERIC(8,4),
    availability    TEXT,
    min_rental_hrs  INTEGER,
    source_url      TEXT,
    scraped_at      TIMESTAMPTZ DEFAULT now()
);
CREATE INDEX idx_gpu_rental_model ON gpu_rental_pricing (gpu_model, platform, time DESC);

-- ============================================================
-- 表 8: PyPI AI 套件下載量
-- ============================================================
CREATE TABLE pypi_downloads (
    time                    TIMESTAMPTZ NOT NULL,
    package_name            TEXT NOT NULL,
    category                TEXT NOT NULL,
    downloads_last_day      BIGINT,
    downloads_last_week     BIGINT,
    downloads_last_month    BIGINT,
    week_over_week_pct      NUMERIC(8,2),
    scraped_at              TIMESTAMPTZ DEFAULT now()
);
CREATE INDEX idx_pypi_pkg ON pypi_downloads (package_name, time DESC);
CREATE INDEX idx_pypi_category ON pypi_downloads (category, time DESC);
