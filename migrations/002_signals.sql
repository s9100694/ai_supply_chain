-- migrations/002_signals.sql
-- Phase 1 一次建好；Phase 2 開始寫入 computed_signals；
-- scraper_runs 與 historical_capex 在 Phase 1 已會被寫入

-- ============================================================
-- 表 9: 計算後的訊號（Phase 2 開始寫入）
-- ============================================================
CREATE TABLE computed_signals (
    id                  SERIAL PRIMARY KEY,
    signal_name         TEXT NOT NULL,
    category            TEXT NOT NULL,
    severity            TEXT NOT NULL,
    triggered_at        TIMESTAMPTZ NOT NULL,
    trigger_condition   TEXT NOT NULL,
    trigger_values      JSONB,
    beneficiaries       JSONB,
    confidence          NUMERIC(3,2),
    is_active           BOOLEAN DEFAULT TRUE,
    expired_at          TIMESTAMPTZ,
    created_at          TIMESTAMPTZ DEFAULT now()
);
CREATE INDEX idx_signals_active ON computed_signals (is_active, severity, triggered_at DESC);
CREATE INDEX idx_signals_category ON computed_signals (category, triggered_at DESC);

-- ============================================================
-- 表 10: 爬蟲執行紀錄（Phase 1 開始寫入）
-- ============================================================
CREATE TABLE scraper_runs (
    id              SERIAL PRIMARY KEY,
    scraper_name    TEXT NOT NULL,
    started_at      TIMESTAMPTZ NOT NULL,
    finished_at     TIMESTAMPTZ,
    status          TEXT NOT NULL,
    rows_inserted   INTEGER DEFAULT 0,
    error_message   TEXT,
    metadata        JSONB
);
CREATE INDEX idx_scraper_runs_name ON scraper_runs (scraper_name, started_at DESC);

-- ============================================================
-- 表 11: 歷史 Capex 資料（Phase 1 由 backfill_capex.py 灌入）
-- 也是 Phase 3 cycle_phase_scores 的 capex_score 來源
-- ============================================================
CREATE TABLE historical_capex (
    id              SERIAL PRIMARY KEY,
    company         TEXT NOT NULL,
    quarter         TEXT NOT NULL,
    capex_usd_b     NUMERIC(10,2),
    capex_qoq       NUMERIC(8,4),
    capex_yoy       NUMERIC(8,4),
    ai_capex_pct    NUMERIC(5,2),
    source          TEXT,
    UNIQUE(company, quarter)
);
CREATE INDEX idx_historical_capex_company ON historical_capex (company, quarter);
