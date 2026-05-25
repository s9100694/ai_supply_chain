# Token Economy Tracker — MVP 開發規格

## 專案概述

Token Economy Tracker 是一套追蹤 AI 雲端 token 用量、API 定價、開源模型熱度及推論基礎設施動態的資料管線系統。目的是將 token 經濟訊號映射至供應鏈投資標的，輔助「供應鏈霸主」選股框架。

### 投資邏輯（開發者必須理解）

核心思路：AI 產業有多個可量化的「趨勢計量表」，Token 消耗量只是其中之一。系統同時追蹤六個維度的訊號，交叉驗證後映射至供應鏈標的。

**六個趨勢維度**:

```
最領先 (12-24月)                                     最滯後 (同步)

開發者活動 → 模型規模 → Token消耗 → CapEx決策 → 電力合約 → 矽面積投片
  (PyPI)     (論文)     (API量)     (財報)     (PPA)      (晶圓出貨)
                                     
 看到趨勢   看到軍備   看到需求   看到承諾    看到建設    看到產能
 最不確定   競賽激烈   已經發生   真金白銀    物理限制    供給回應
```

**MVP 追蹤的維度** (Phase 1 可取得資料的):
1. **Token / 推論需求面**: API 定價、開源模型下載、雲廠商 token 揭露
2. **資本支出 (CapEx)**: 雲廠商季度 Capex、Capex guidance
3. **供需即時指標**: GPU 租賃價格 (vast.ai)
4. **開發者活動**: PyPI AI 套件下載量 (最領先的需求面指標)
5. **基礎設施成熟度**: GitHub AI infra repo 活躍度、Agent 框架採用度

**Phase 2 追加的維度** (需更多資料源):
6. **電力 / 物理建設**: 電力 PPA 合約、變壓器交期
7. **矽面積 / 供給面**: 台積電 HPC 佔比、半導體設備 B/B ratio

**交叉驗證原則**:
- 全部同向加速 → 超強訊號，整條供應鏈受益
- 左邊（領先指標）加速、右邊還沒動 → 早期佈局機會（風險較高）
- 右邊在動、左邊已經減速 → 末升段，小心見頂
- 左邊減速、右邊還在加速 → 最危險的假象（訂單慣性）

因果鏈核心:
```
應用爆發 → token 消耗暴增 → 推論成本壓力 → 硬體/軟體採購升級 → 供應鏈廠商受益
```

### 開發階段規劃

**核心原則：** 靜態的東西（DB schema、供應鏈映射）一次盤完；動態的東西（訊號、週期評分）依資料累積分階段啟用。

**Phase 1（當前）：資料採集 + 完整供應鏈盤點**

一次性建立：
- DB schema（Migration 001 + 002 全部 10 張表）
- 7 個爬蟲 + APScheduler 排程
- Docker + Makefile
- `seed_mapping.py`：**完整盤完 8 個 signal_category 的所有受益標的（美/台/日/韓股全納入）**，含 `estimated_lag_weeks`
- `backfill_capex.py`：從 macrotrends 回補 2020~今 Capex
- `backfill_github_stars.py`：回補 12 個月 star 歷史

目標：時間序列開始累積，供應鏈映射靜態資料完備。**不啟動訊號引擎**（沒資料跑也沒意義）。

**Phase 2：訊號引擎啟動**

前提：Phase 1 累積 ≥ 4 週資料後。

- 實作 6 條訊號規則（`signals/rules.py`）
- 訊號引擎每日跑（`signals/engine.py`），觸發後查 supply_chain_mapping 寫入 computed_signals
- 此階段**無新表、無新 mapping**——所有 schema 和映射在 Phase 1 已完成

**因果鏈時間傳導框架**（驗證訊號是否反映在股價上）：
```
T+0        Token 需求訊號出現（API 用量、下載量、Capex guidance）
T+1~2 月   一階：GPU 廠商（NVDA/AMD）訂單確認 → 股價反應
T+2~4 月   二階上游：HBM 廠商接到加單 → 財報揭露 → 股價反應
T+3~6 月   二階中游：封裝（CoWoS）、PCB 產能吃緊 → 股價反應
T+4~8 月   三階：散熱、電源、液冷、光通訊 → 股價反應
T+6~18 月  設備股：台積電下設備訂單 → ASML/AMAT/TEL 出貨
```

**Phase 3：週期位置判斷**

前提：Phase 2 訊號累積 ≥ 4 週後。

- 執行 Migration 003：建立 `cycle_phase_scores` 表
- 實作 7 指標加速度評分（`signals/cycle_phase.py`）
- 每週日跑一次，輸出階段標籤與慣性警告

```
初升段  +5~+7  Capex guidance 開始上修、GPU 租金開始漲、新模型頻繁
               特徵：只有一階股在漲，二三階還沒動 → 布局二階
主升段  +2~+4  全雲廠商 Capex 大幅上修、Token 量持續加速
               特徵：一二階都在漲，三階開始動 → 持有二階、建倉三階
末升段  0~+1   Capex 持平不再上修、GPU 租金開始下滑
               特徵：一階震盪，二三階補漲 → 開始減碼二階
反轉    -1~-7  Capex 下修、Token 量 QoQ 轉負、HBM 庫存堆積
               特徵：一階大跌，二三階隨後補跌 → 清倉等下一週期
```

**Phase 4：持續調參與資料維護（維運階段，無止盡）**

不是「最後一個 build 階段」，而是「Phase 1~3 跑起來之後的常態維護責任」：

- 每 1-2 個月更新 `TRACKED_PACKAGES`（AI 生態變化快）
- 每季財報後手動補 `historical_capex.ai_capex_pct`
- 觀察 false positive 率後微調訊號規則的閾值
- 觀察實際反應時間後調整 `estimated_lag_weeks`
- 新興品類進入主流時擴充 supply_chain_mapping（例如新出現的 ASIC 設計服務）

### TODO / 未來優化（不排進 Phase 1~4）

| 項目 | 為什麼延後 |
|------|-----------|
| 週報自動產出（`digest/weekly_report.py`） | 不影響資料品質，可先用 SQL/Notebook 看數字 |
| paper_trades 紙上交易驗證 | 需 Phase 2 訊號穩定後才有意義，且需 yfinance 依賴 |
| 品類輪動偵測（`signals/rotation.py` + `sector_momentum` 表） | 規格自承「累積 12 週以上資料前不可靠」，且 36 個權重沒 backtest 等於猜 |
| 前端 Dashboard / Web UI | 純展示層，不影響核心數據 pipeline |
| 電力 PPA 爬蟲（`power_demand` 訊號自動觸發） | 屬於投資邏輯的 Phase 2 維度（電力/物理建設），資料源較難取得 |

---

## 技術棧

| 層級 | 技術 | 說明 |
|------|------|------|
| 語言 | Python 3.12+ | 全專案統一 |
| 資料庫 | PostgreSQL 16 | 純 SQL，不需 TimescaleDB；當前資料量 ~1K rows/day，普通 index 足夠 |
| 排程 | APScheduler (in-process) | MVP 不上 Airflow，保持簡單 |
| 容器 | Docker + docker-compose | 本地開發與部署統一 |
| ORM/查詢 | asyncpg (raw SQL) | 效能優先，不用 SQLAlchemy |
| HTTP 請求 | httpx (async) | 爬蟲統一用 async |
| HTML 解析 | beautifulsoup4 + lxml | 解析定價頁、blog |
| RSS 解析 | feedparser | 解析 IR blog RSS |
| 設定管理 | pydantic-settings + .env | 環境變數驅動 |
| 日誌 | structlog (JSON 格式) | 方便之後串 log 分析 |

---

## 專案結構

```
token-economy-tracker/
├── docker-compose.yml
├── Dockerfile
├── Makefile
├── .env.example
├── requirements.txt
├── pyproject.toml
│
├── src/
│   ├── __init__.py
│   ├── config.py              # pydantic-settings 設定
│   ├── db.py                  # asyncpg 連線池、migration runner
│   ├── scheduler.py           # APScheduler 主入口
│   ├── models.py              # 共用 Pydantic data models
│   │
│   ├── scrapers/              # 所有爬蟲模組
│   │   ├── __init__.py
│   │   ├── base.py            # BaseScraper 抽象類別
│   │   ├── api_pricing.py     # 資料源 2: API 定價曲線
│   │   ├── hf_models.py       # 資料源 3a: HuggingFace 模型下載量
│   │   ├── ollama_models.py   # 資料源 3b: Ollama 下載統計
│   │   ├── github_trending.py # 資料源 3c/4: GitHub AI infra repos
│   │   ├── gpu_rental.py      # 資料源 6: GPU 租賃價格 (vast.ai)
│   │   ├── pypi_downloads.py  # 資料源 7: PyPI AI 套件下載量
│   │   └── ir_blog_rss.py     # 資料源 1: 財報/IR blog RSS 抓取
│   │
│   ├── signals/               # 訊號計算引擎
│   │   ├── __init__.py
│   │   ├── engine.py          # SignalEngine 主邏輯（Phase 2 啟用）
│   │   ├── rules.py           # 6 條訊號規則（Phase 2 啟用）
│   │   └── cycle_phase.py     # 週期階段評分（Phase 3 啟用）
│   │
│   └── utils/
│       ├── __init__.py
│       └── retry.py           # 重試/rate-limit 工具
│
├── migrations/
│   ├── 001_init.sql           # 核心資料表 + 供應鏈映射（Phase 1 執行）
│   ├── 002_signals.sql        # 訊號表 + 歷史 Capex（Phase 1 執行，內容 Phase 2 開始寫入）
│   └── 003_analytics.sql      # 週期評分（Phase 3 執行）
│
├── tests/
│   ├── test_scrapers/
│   ├── test_signals/
│   └── conftest.py
│
└── scripts/
    ├── seed_mapping.py          # 初始化供應鏈映射表
    ├── backfill_capex.py        # 從 macrotrends 回補歷史 Capex（2020~今）
    └── backfill_github_stars.py # 回補 GitHub star 歷史（讓訊號有 p90 基線）
```

---

## 資料庫 Schema

### Migration 001: 核心資料表

```sql
-- migrations/001_init.sql
-- Phase 1 建立的核心資料表（8 張）
-- 使用純 PostgreSQL 16，不需要 TimescaleDB extension

-- ============================================================
-- 表 1: API 定價歷史（資料源 2）
-- 每天爬取各家 AI 公司的 API 定價
-- ============================================================
CREATE TABLE api_pricing (
    time        TIMESTAMPTZ NOT NULL,
    provider    TEXT NOT NULL,          -- openai / anthropic / google / xai / deepseek / mistral / aws_bedrock
    model_name  TEXT NOT NULL,          -- gpt-4o / claude-sonnet-4-20250514 / gemini-2.0-flash ...
    model_tier  TEXT NOT NULL,          -- frontier / mid / small / embedding
    input_price_per_m   NUMERIC(12,4), -- $/M input tokens
    output_price_per_m  NUMERIC(12,4), -- $/M output tokens
    cache_input_price   NUMERIC(12,4), -- $/M cached input (nullable)
    batch_input_price   NUMERIC(12,4), -- $/M batch input (nullable)
    batch_output_price  NUMERIC(12,4), -- $/M batch output (nullable)
    source_url  TEXT,
    scraped_at  TIMESTAMPTZ DEFAULT now()
);
CREATE INDEX idx_api_pricing_provider ON api_pricing (provider, model_tier, time DESC);

-- ============================================================
-- 表 2: 開源模型熱度（資料源 3）
-- HuggingFace 下載量、Ollama 下載量
-- ============================================================
CREATE TABLE oss_model_traction (
    time            TIMESTAMPTZ NOT NULL,
    platform        TEXT NOT NULL,      -- huggingface / ollama
    model_id        TEXT NOT NULL,      -- meta-llama/Llama-3.1-8B / qwen2.5:7b ...
    model_family    TEXT,               -- llama / qwen / deepseek / mistral / phi / gemma
    param_size      TEXT,               -- 7B / 13B / 70B / 405B ...
    downloads       BIGINT,             -- 累計或區間下載數（依平台）
    downloads_delta BIGINT,             -- 當日/當週新增（計算欄位）
    likes           INTEGER,
    trending_rank   INTEGER,            -- 平台熱度排名 (nullable)
    source_url      TEXT,
    scraped_at      TIMESTAMPTZ DEFAULT now()
);
CREATE INDEX idx_oss_traction_family ON oss_model_traction (model_family, platform, time DESC);

-- ============================================================
-- 表 3: GitHub AI Infra Repos 活躍度（資料源 3c/4）
-- 追蹤推論框架、agent 框架、MCP 生態的 GitHub 活躍度
-- ============================================================
CREATE TABLE github_repo_metrics (
    time            TIMESTAMPTZ NOT NULL,
    repo_full_name  TEXT NOT NULL,      -- vllm-project/vllm
    category        TEXT NOT NULL,      -- inference_engine / agent_framework / mcp_ecosystem / serving_platform
    stars           INTEGER,
    forks           INTEGER,
    open_issues     INTEGER,
    stars_delta_7d  INTEGER,            -- 7 日 star 增量
    commits_delta_7d INTEGER,           -- 7 日 commit 增量
    contributors_delta_30d INTEGER,     -- 30 日新增 contributor
    latest_release  TEXT,               -- 最新 release tag
    release_date    DATE,
    scraped_at      TIMESTAMPTZ DEFAULT now()
);
CREATE INDEX idx_github_repo_name ON github_repo_metrics (repo_full_name, time DESC);

-- ============================================================
-- 表 4: 雲廠商 Token 揭露（資料源 1）
-- 從財報、IR blog、keynote 手動或半自動抽取
-- ============================================================
CREATE TABLE cloud_token_disclosures (
    time            TIMESTAMPTZ NOT NULL,
    company         TEXT NOT NULL,      -- microsoft / google / meta / aws / openai / anthropic
    metric_type     TEXT NOT NULL,      -- tokens_processed / api_revenue / capex_guidance / inference_capacity / customer_count
    value           NUMERIC(20,4),
    unit            TEXT,               -- tokens_per_day / usd_billions / percentage / count
    period          TEXT,               -- Q1_2025 / FY2025 / monthly_2025_03
    source_type     TEXT NOT NULL,      -- earnings_call / ir_blog / keynote / sec_filing / press_release
    source_url      TEXT,
    quote_snippet   TEXT,               -- 原文節錄（<200字）方便驗證
    confidence      TEXT DEFAULT 'confirmed', -- confirmed / estimated / rumored
    scraped_at      TIMESTAMPTZ DEFAULT now()
);
CREATE INDEX idx_cloud_token_company ON cloud_token_disclosures (company, metric_type, time DESC);

-- ============================================================
-- 表 5: IR / Blog RSS 條目追蹤
-- 追蹤已爬過的 RSS 條目，避免重複
-- ============================================================
CREATE TABLE ir_rss_entries (
    id              SERIAL PRIMARY KEY,
    feed_url        TEXT NOT NULL,
    entry_id        TEXT NOT NULL,      -- RSS entry guid / id
    title           TEXT,
    published_at    TIMESTAMPTZ,
    link            TEXT,
    company         TEXT NOT NULL,
    content_snippet TEXT,               -- 前 500 字
    is_processed    BOOLEAN DEFAULT FALSE, -- 是否已跑過 LLM 抽取
    created_at      TIMESTAMPTZ DEFAULT now(),
    UNIQUE(feed_url, entry_id)
);

-- ============================================================
-- 表 6: 供應鏈映射（靜態參考資料）
-- 訊號類型 → 受益標的的映射規則
-- ============================================================
CREATE TABLE supply_chain_mapping (
    id              SERIAL PRIMARY KEY,
    signal_category TEXT NOT NULL,      -- token_growth / pricing_drop / edge_inference / agent_maturity / token_club_growth / developer_ecosystem / capex_buildout / power_demand
    tier            INTEGER NOT NULL,   -- 1 = 一階受益, 2 = 二階, 3 = 三階
    stock_symbol    TEXT NOT NULL,      -- NVDA / 2330.TW / 3661.TW ...
    stock_name      TEXT NOT NULL,      -- Nvidia / 台積電 / 奇鋐
    market          TEXT NOT NULL,      -- US / TW / KR / JP
    sub_sector      TEXT,               -- HBM / CoWoS / PCB / cooling / power / optical / liquid_cooling / ASIC
    notes           TEXT,               -- 選股理由簡述
    is_active       BOOLEAN DEFAULT TRUE,
    updated_at      TIMESTAMPTZ DEFAULT now()
);
CREATE INDEX idx_mapping_signal ON supply_chain_mapping (signal_category, tier);

-- ============================================================
-- 表 7: GPU 租賃價格（資料源 6）
-- 追蹤 vast.ai / Lambda 等平台的 GPU 租金
-- ============================================================
CREATE TABLE gpu_rental_pricing (
    time            TIMESTAMPTZ NOT NULL,
    platform        TEXT NOT NULL,      -- vastai / lambda / coreweave
    gpu_model       TEXT NOT NULL,      -- H100_SXM / H100_PCIe / H200 / A100_80G / L40S
    price_per_hour  NUMERIC(8,4),       -- $/hr
    availability    TEXT,               -- high / medium / low / sold_out
    min_rental_hrs  INTEGER,
    source_url      TEXT,
    scraped_at      TIMESTAMPTZ DEFAULT now()
);
CREATE INDEX idx_gpu_rental_model ON gpu_rental_pricing (gpu_model, platform, time DESC);

-- ============================================================
-- 表 8: PyPI AI 套件下載量（資料源 7）
-- 追蹤 AI 開發者生態活躍度，是 token 消耗的領先指標
-- ============================================================
CREATE TABLE pypi_downloads (
    time            TIMESTAMPTZ NOT NULL,
    package_name    TEXT NOT NULL,      -- openai / anthropic / langchain / transformers ...
    category        TEXT NOT NULL,      -- api_client / framework / inference / agent / embedding
    downloads_last_day   BIGINT,        -- 昨日下載數
    downloads_last_week  BIGINT,        -- 近 7 天下載數
    downloads_last_month BIGINT,        -- 近 30 天下載數
    week_over_week_pct   NUMERIC(8,2),  -- WoW 成長率 (%)，由系統計算
    scraped_at      TIMESTAMPTZ DEFAULT now()
);
CREATE INDEX idx_pypi_pkg ON pypi_downloads (package_name, time DESC);
CREATE INDEX idx_pypi_category ON pypi_downloads (category, time DESC);
```

### Migration 002: 訊號表 + 歷史 Capex

Phase 1 執行（schema 先建好，Phase 2 開始寫入 computed_signals，Phase 1 已可寫入 historical_capex 和 scraper_runs）。

```sql
-- migrations/002_signals.sql

-- ============================================================
-- 表 9: 計算後的訊號（Phase 2 開始寫入）
-- 由 signal engine batch job 定期寫入
-- ============================================================
CREATE TABLE computed_signals (
    id              SERIAL PRIMARY KEY,
    signal_name     TEXT NOT NULL,
    category        TEXT NOT NULL,      -- token_growth / pricing_drop / edge_inference / agent_maturity / token_club_growth / developer_ecosystem / capex_buildout
    severity        TEXT NOT NULL,      -- high / medium / low
    triggered_at    TIMESTAMPTZ NOT NULL,
    trigger_condition TEXT NOT NULL,    -- 人類可讀的觸發條件描述
    trigger_values  JSONB,             -- 觸發時的具體數值 {"azure_tokens_qoq": 1.52, "threshold": 0.5}
    beneficiaries   JSONB,             -- 受益標的清單 [{"symbol": "NVDA", "tier": 1}, ...]
    confidence      NUMERIC(3,2),      -- 0.00 ~ 1.00
    is_active       BOOLEAN DEFAULT TRUE,
    expired_at      TIMESTAMPTZ,       -- 訊號過期時間
    created_at      TIMESTAMPTZ DEFAULT now()
);
CREATE INDEX idx_signals_active ON computed_signals (is_active, severity, triggered_at DESC);
CREATE INDEX idx_signals_category ON computed_signals (category, triggered_at DESC);

-- ============================================================
-- 表 10: 爬蟲執行紀錄（Phase 1 開始寫入）
-- 監控每次爬蟲跑了沒、成功失敗、抓了幾筆
-- ============================================================
CREATE TABLE scraper_runs (
    id              SERIAL PRIMARY KEY,
    scraper_name    TEXT NOT NULL,      -- api_pricing / hf_models / ollama_models / github_trending / ir_blog_rss / gpu_rental / pypi_downloads
    started_at      TIMESTAMPTZ NOT NULL,
    finished_at     TIMESTAMPTZ,
    status          TEXT NOT NULL,      -- running / success / failed / partial
    rows_inserted   INTEGER DEFAULT 0,
    error_message   TEXT,
    metadata        JSONB              -- 額外資訊，如 {"providers_scraped": ["openai", "anthropic"]}
);
CREATE INDEX idx_scraper_runs_name ON scraper_runs (scraper_name, started_at DESC);

-- ============================================================
-- 表 11: 歷史 Capex 資料（Phase 1 由 backfill_capex.py 灌入）
-- 用來做「粗回測」驗證 Capex 加速 → 供應商股價的因果關係
-- 也是 Phase 3 cycle_phase_scores 的 capex_score 來源
-- ============================================================
CREATE TABLE historical_capex (
    id              SERIAL PRIMARY KEY,
    company         TEXT NOT NULL,            -- microsoft / google / meta / amazon / nvidia
    quarter         TEXT NOT NULL,            -- Q1_2020 / Q2_2020 ...
    capex_usd_b     NUMERIC(10,2),            -- 資本支出 (十億美元)
    capex_qoq       NUMERIC(8,4),             -- QoQ 成長率
    capex_yoy       NUMERIC(8,4),             -- YoY 成長率
    ai_capex_pct    NUMERIC(5,2),             -- AI 相關 Capex 佔比（Phase 4 手動補）
    source          TEXT,                     -- sec_filing / earnings_call / macrotrends
    UNIQUE(company, quarter)
);
CREATE INDEX idx_historical_capex_company ON historical_capex (company, quarter);
```

### Migration 003: 週期評分

Phase 3 啟用時執行。

```sql
-- migrations/003_analytics.sql

-- ============================================================
-- 表 12: 週期階段評分歷史
-- 每週跑一次，記錄各項指標的「加速度」
-- 用來判斷市場處於初升/主升/末升/反轉哪個階段
-- ============================================================
CREATE TABLE cycle_phase_scores (
    id              SERIAL PRIMARY KEY,
    score_date      DATE NOT NULL UNIQUE,
    -- 各指標的分數: +1=加速, 0=持平, -1=減速
    -- 需求面指標 (4 個)
    capex_score              INTEGER NOT NULL,    -- 雲廠商 Capex 加速度
    api_pricing_score        INTEGER NOT NULL,    -- API 定價下降速度
    oss_download_score       INTEGER NOT NULL,    -- 開源下載加速度
    developer_activity_score INTEGER NOT NULL,    -- PyPI AI 套件下載加速度 (最領先)
    -- 供需即時指標 (1 個)
    gpu_rental_score         INTEGER NOT NULL,    -- GPU 租金趨勢
    -- 生態成熟度指標 (2 個)
    new_model_score          INTEGER NOT NULL,    -- 新模型發佈頻率
    github_infra_score       INTEGER NOT NULL,    -- AI infra repo 活躍度
    -- 匯總
    total_score          INTEGER NOT NULL,    -- 加總 (-7 ~ +7)
    phase_label          TEXT,                -- early / acceleration / deceleration / reversal
    raw_values           JSONB,               -- 各指標的原始數值，debug 用
    created_at           TIMESTAMPTZ DEFAULT now()
);
```

---

## 爬蟲規格

### 共用基底類別

```python
# src/scrapers/base.py 的介面規格

class BaseScraper(ABC):
    """所有爬蟲繼承此類別"""

    name: str                          # 唯一名稱，對應 scraper_runs.scraper_name
    schedule: str                      # cron 表達式，如 "0 8 * * *" (每天 08:00 UTC)

    async def scrape(self) -> ScrapeResult:
        """執行爬取，回傳 ScrapeResult"""
        ...

    async def run(self, db_pool) -> None:
        """完整執行流程：記錄 scraper_runs → 呼叫 scrape → 寫入 DB → 更新 scraper_runs"""
        # 1. INSERT INTO scraper_runs (status='running')
        # 2. try: result = await self.scrape()
        # 3. 寫入對應資料表
        # 4. UPDATE scraper_runs SET status='success', rows_inserted=...
        # 5. except: UPDATE scraper_runs SET status='failed', error_message=...
        ...
```

重試策略：所有 HTTP 請求使用 tenacity 重試，預設 3 次，exponential backoff (1s, 2s, 4s)，只重試 429/5xx。

### 爬蟲 1: API 定價 (`api_pricing.py`)

**排程**: 每天 UTC 08:00

**目標網頁**:

| Provider | 定價頁 URL | 備註 |
|----------|-----------|------|
| OpenAI | `https://openai.com/api/pricing/` | 需解析 HTML，結構經常變 |
| Anthropic | `https://docs.anthropic.com/en/docs/about-claude/models` | 文件頁含定價表 |
| Google | `https://ai.google.dev/pricing` | Gemini API 定價 |
| DeepSeek | `https://api-docs.deepseek.com/quick_start/pricing` | |
| Mistral | `https://docs.mistral.ai/getting-started/models/models_overview/` | |
| AWS Bedrock | `https://aws.amazon.com/bedrock/pricing/` | 多家模型聚合 |

**爬取邏輯**:
1. 對每個 provider，用 httpx GET 定價頁
2. 用 BeautifulSoup 解析定價表格
3. 每個模型抽取: model_name, model_tier (自動分類), input_price, output_price, cache/batch price (如有)
4. model_tier 分類規則:
   - `frontier`: 各家最貴的模型 (gpt-4.1, claude-sonnet-4-20250514, gemini-2.5-pro 等)
   - `mid`: 中階 (gpt-4o-mini, claude-haiku, gemini-2.0-flash 等)
   - `small`: 輕量模型
   - `embedding`: embedding 專用模型
5. 寫入 api_pricing 表

**注意事項**:
- 各家定價頁 HTML 結構不同，每個 provider 需要獨立的解析函式
- 當某個 provider 解析失敗時，log 警告但不中斷其他 provider
- 即使價格與昨天相同，仍然寫入（保留完整 time-series）

### 爬蟲 2: HuggingFace 模型 (`hf_models.py`)

**排程**: 每天 UTC 09:00

**API**:
```
GET https://huggingface.co/api/models?sort=downloads&direction=-1&limit=100
GET https://huggingface.co/api/models?sort=trending&limit=50
```

**爬取邏輯**:
1. 抓 top 100 downloads + top 50 trending 的模型
2. 解析每個模型: model_id, downloads, likes, trending 排名
3. model_family 從 model_id 推斷（正則或前綴匹配）:
   - `meta-llama/*` → llama
   - `Qwen/*` → qwen
   - `deepseek-ai/*` → deepseek
   - `mistralai/*` → mistral
   - `microsoft/phi-*` → phi
   - `google/gemma-*` → gemma
   - 其他 → other
4. param_size 從模型名稱抽取（例如 `Llama-3.1-8B` → `8B`）
5. downloads_delta = 今天 downloads - 昨天 downloads（查前一天記錄計算）
6. 寫入 oss_model_traction 表

### 爬蟲 3: Ollama 模型 (`ollama_models.py`)

**排程**: 每天 UTC 09:30

**目標**: Ollama Library 頁面
```
GET https://ollama.com/search?q=&p=1
```

**爬取邏輯**:
1. 爬前 3 頁（每頁約 20 個模型）
2. 抽取: model_id, pulls (下載量), tags
3. model_family / param_size 同 HuggingFace 的推斷邏輯
4. 寫入 oss_model_traction (platform='ollama')

### 爬蟲 4: GitHub AI Infra Repos (`github_trending.py`)

**排程**: 每週一 UTC 10:00

**追蹤 repo 清單** (寫在 config 中，可動態擴充):

```python
TRACKED_REPOS = {
    "inference_engine": [
        "vllm-project/vllm",
        "sgl-project/sglang",
        "NVIDIA/TensorRT-LLM",
        "ggerganov/llama.cpp",
        "huggingface/text-generation-inference",
    ],
    "agent_framework": [
        "langchain-ai/langgraph",
        "microsoft/autogen",
        "crewAIInc/crewAI",
        "openai/swarm",
    ],
    "mcp_ecosystem": [
        "modelcontextprotocol/servers",
        "modelcontextprotocol/python-sdk",
        "modelcontextprotocol/typescript-sdk",
    ],
    "serving_platform": [
        "modal-com/modal-examples",
        "ollama/ollama",
    ],
}
```

**API**: GitHub REST API (需要 GITHUB_TOKEN 環境變數)
```
GET https://api.github.com/repos/{owner}/{repo}
GET https://api.github.com/repos/{owner}/{repo}/commits?since={7_days_ago}&per_page=1
```

**爬取邏輯**:
1. 對每個 repo 呼叫 GitHub API
2. 抽取: stars, forks, open_issues, latest_release
3. stars_delta_7d = 今天 stars - 7 天前的記錄（查 DB）
4. commits_delta_7d = 用 commits API 計算近 7 天 commit 數
5. 寫入 github_repo_metrics 表

**Rate limit**: GitHub API authenticated 有每小時 5000 次限制，目前 repo < 20 個，綽綽有餘。

### 爬蟲 5: IR Blog RSS (`ir_blog_rss.py`)

**排程**: 每天 UTC 12:00

**RSS Feed 清單**:

```python
IR_RSS_FEEDS = {
    "microsoft": [
        "https://blogs.microsoft.com/blog/feed/",
        "https://azure.microsoft.com/en-us/blog/feed/",
    ],
    "google": [
        "https://blog.google/rss/",
        "https://cloud.google.com/blog/rss",
    ],
    "meta": [
        "https://engineering.fb.com/feed/",
        "https://ai.meta.com/blog/rss/",
    ],
    "anthropic": [
        "https://www.anthropic.com/rss.xml",
    ],
    "openai": [
        "https://openai.com/blog/rss.xml",
    ],
    "nvidia": [
        "https://blogs.nvidia.com/feed/",
    ],
    "aws": [
        "https://aws.amazon.com/blogs/machine-learning/feed/",
    ],
}
```

**爬取邏輯**:
1. 用 feedparser 解析每個 RSS feed
2. 對每個 entry，檢查 ir_rss_entries 表是否已存在（用 feed_url + entry_id 去重）
3. 新 entry 寫入 ir_rss_entries，content_snippet = 前 500 字
4. `is_processed` 預設 false，Phase 3 才接 LLM 抽取

**注意**: MVP 此爬蟲只做收集，不做語意分析。

### 爬蟲 6: GPU 租賃價格 (`gpu_rental.py`)

**排程**: 每天 UTC 10:00

**目標**: vast.ai marketplace API / 頁面

```
GET https://cloud.vast.ai/api/v0/bundles/?q={"gpu_name":"H100_SXM","rentable":true}
```

**追蹤 GPU 型號**:

```python
TRACKED_GPUS = [
    "H100_SXM",
    "H100_PCIe",
    "H200",
    "A100_80G",
    "A100_40G",
    "L40S",
]
```

**爬取邏輯**:
1. 對每個 GPU 型號，查詢 vast.ai API 取得當前租賃列表
2. 計算該型號的: 中位數價格、最低價格、可用數量
3. availability 判斷:
   - 可用 > 50 台 → high
   - 10~50 台 → medium
   - 1~10 台 → low
   - 0 台 → sold_out
4. 寫入 gpu_rental_pricing 表

**為什麼重要**: GPU 租金是供需最即時的代理變數。租金上漲=供不應求（利多供應鏈），租金下跌=產能追上（可能見頂的警訊）。這個指標不需要等季報，每天都能看到。

### 爬蟲 7: PyPI AI 套件下載量 (`pypi_downloads.py`)

**排程**: 每天 UTC 11:00

**API**: pypistats.org（免費、無需認證、穩定）

```
GET https://pypistats.org/api/packages/{package}/recent
回傳: {"last_day": 123456, "last_week": 789012, "last_month": 3456789}
```

**追蹤套件清單**:

```python
TRACKED_PACKAGES = {
    # API 客戶端 — 直接反映「多少開發者在接 AI API」
    "api_client": [
        "openai",           # OpenAI API
        "anthropic",        # Anthropic API
        "google-generativeai",  # Google Gemini API
        "mistralai",        # Mistral API
        "cohere",           # Cohere API
        "together",         # Together AI API
    ],
    # AI 框架 — 反映「多少人在建 AI 應用」
    "framework": [
        "langchain",
        "langchain-core",
        "llama-index",
        "haystack-ai",
        "dspy-ai",
    ],
    # 推論/模型載入 — 反映「多少人在自建推論」
    "inference": [
        "transformers",
        "vllm",
        "torch",            # PyTorch（基礎設施級）
        "onnxruntime",
    ],
    # Agent 框架 — 反映「agent 時代多近」
    "agent": [
        "langgraph",
        "crewai",
        "autogen",
        "mcp",              # Model Context Protocol SDK
        "browser-use",
    ],
    # Embedding / RAG — 反映「企業 AI 應用深度」
    "embedding": [
        "chromadb",
        "pinecone-client",
        "weaviate-client",
        "sentence-transformers",
    ],
}
```

**爬取邏輯**:
1. 對每個套件呼叫 pypistats API
2. 抽取: last_day, last_week, last_month
3. week_over_week_pct: 查上週同套件的 downloads_last_week，計算 WoW 變化率
4. 寫入 pypi_downloads 表

**為什麼重要**: 這是系統中**最領先的需求面指標**。開發者安裝 AI SDK = 正在建 AI 應用。從安裝到應用上線通常 3-6 個月，從應用上線到 token 消耗暴增再 3-6 個月。所以 PyPI 下載量可以比 token 消耗提早 6-12 個月反映趨勢。而且這個 API 完全免費、穩定、每天更新。

**關鍵觀察點**:
- `openai` + `anthropic` 同時暴增 → 大量開發者同時接入多家 API，需求在加速
- `langchain` + `langgraph` 暴增 → agent 應用開發潮起步
- `vllm` + `transformers` 暴增但 `openai` 停滯 → 開發者從 API 轉向自建推論 → 利多端側硬體
- 全品類同時暴增 → 最強訊號，整個 AI 開發生態在爆發

---

## 訊號引擎規格

### 訊號計算 (`signals/engine.py`)

**排程**: 每天 UTC 14:00（在所有爬蟲完成後執行）

**運作方式**:
1. 讀取所有訊號規則（`rules.py` 中定義）
2. 每條規則查詢 DB 取得所需資料
3. 評估條件是否觸發
4. 觸發時：查 supply_chain_mapping 找受益標的 → 寫入 computed_signals
5. 超過 30 天的舊訊號標記 is_active=false

### 訊號規則定義 (`signals/rules.py`)

MVP 實作 6 條規則:

```python
# 規則 1: API 定價斷崖
# 當任一 provider 的 frontier tier 模型 30 天內降價 > 30%
class ApiPricingDropRule(SignalRule):
    name = "api_pricing_drop"
    category = "pricing_drop"
    # severity: 降幅 > 50% → high, > 30% → medium

    async def evaluate(self, db) -> list[Signal]:
        # 查 api_pricing 表
        # 比較 30 天前 vs 今天的 frontier tier 各 provider 均價
        # 降幅 > 30% 觸發 medium; > 50% 觸發 high
        ...

# 規則 2: 開源模型下載暴增
# 某 model_family 的週下載量 WoW 成長 > 100%
class OssDownloadSurgeRule(SignalRule):
    name = "oss_download_surge"
    category = "edge_inference"
    # severity: WoW 成長 > 200% → high, > 100% → medium

    async def evaluate(self, db) -> list[Signal]:
        # 查 oss_model_traction
        # 按 model_family 聚合本週 vs 上週的 downloads_delta 總和
        # WoW 成長 > 100% 觸發
        ...

# 規則 3: 推論框架 GitHub 活躍度飆升
# 某 inference_engine / agent_framework repo 的 7d star 增量超過歷史 p90
class InfraActivitySurgeRule(SignalRule):
    name = "infra_activity_surge"
    category = "agent_maturity"

    async def evaluate(self, db) -> list[Signal]:
        # 查 github_repo_metrics
        # 計算近 12 週 stars_delta_7d 的 p90
        # 本週超過 p90 觸發
        ...

# 規則 4: 多家 provider 同時降價（價格戰訊號）
# 同一週內 >= 2 家 provider 的 frontier tier 降價
class MultiProviderPriceWarRule(SignalRule):
    name = "multi_provider_price_war"
    category = "pricing_drop"
    severity = "high"

    async def evaluate(self, db) -> list[Signal]:
        # 查 api_pricing
        # 過去 7 天有多少 provider 的 frontier tier 價格下降
        # >= 2 家觸發
        ...

# 規則 5: 新 frontier 模型發佈
# 定價表出現之前未見過的 frontier tier 模型
class NewFrontierModelRule(SignalRule):
    name = "new_frontier_model"
    category = "token_growth"
    severity = "medium"

    async def evaluate(self, db) -> list[Signal]:
        # 查 api_pricing
        # 找今天首次出現且 model_tier='frontier' 的 model_name
        # 新模型通常帶動 API 用量暴增
        ...

# 規則 6: AI 開發者活動暴增
# PyPI AI 套件的 api_client + agent 類別週下載量 WoW 同時成長 > 30%
class DeveloperActivitySurgeRule(SignalRule):
    name = "developer_activity_surge"
    category = "developer_ecosystem"
    # severity: 全品類 WoW > 50% → high, api_client+agent WoW > 30% → medium

    async def evaluate(self, db) -> list[Signal]:
        # 查 pypi_downloads
        # 按 category 聚合本週 vs 上週的 downloads_last_week
        # api_client 和 agent 兩個品類都 WoW > 30% → 觸發
        # 全部 5 個品類都 WoW > 30% → severity=high
        #
        # 這是最領先的訊號: 開發者在大量安裝 AI SDK
        # → 6-12 個月後 token 消耗會跟上
        # → 對應所有 token_growth 的受益標的
        ...
```

### 週期階段評分 (`signals/cycle_phase.py`)

**排程**: 每週日 UTC 16:00

**用途**: 不產出訊號，而是產出一個「階段評分」，幫助判斷市場處於初升/主升/末升/反轉哪個階段。寫入 cycle_phase_scores 表。

**7 個指標的計算方式**:

```python
class CyclePhaseScorecard:
    """
    每個指標輸出 +1 (加速) / 0 (持平) / -1 (減速)
    總分 -7 ~ +7，對應四個階段
    
    指標分三個維度:
    - 需求面 (4個): capex / api_pricing / oss_download / developer_activity
    - 供需即時 (1個): gpu_rental
    - 生態成熟度 (2個): new_model / github_infra
    
    多維度交叉驗證:
    - 需求面全部加速 + 供需緊張 → 超強訊號
    - 需求面加速 + 供需寬鬆 → 需求還在但供給追上了，注意
    - 需求面減速 + 供需仍緊張 → 最危險的訂單慣性假象
    """

    async def compute(self, db) -> CyclePhaseResult:

        scores = {}

        # ═══ 需求面指標 ═══

        # 指標 1: Capex 加速度 (最硬的需求確認)
        # 查 cloud_token_disclosures 或 historical_capex
        # 比較最近兩季的 capex QoQ growth
        # 本季 QoQ > 上季 QoQ → +1 (加速)
        # 差距 < 5% → 0 (持平)
        # 本季 QoQ < 上季 QoQ → -1 (減速)
        scores["capex_score"] = ...

        # 指標 2: API 定價下降速度
        # 查 api_pricing，計算 frontier tier 30 天均價變化率
        # 變化 < -10% (降很快) → +1 (降價=需求仍在爆發，or 新硬體量產)
        # -10% ~ 0% → 0
        # > 0% (漲價了) → -1
        scores["api_pricing_score"] = ...

        # 指標 3: 開源模型下載加速度
        # 查 oss_model_traction，全平台本週 total downloads_delta vs 上週
        # WoW > +20% → +1
        # -20% ~ +20% → 0
        # WoW < -20% → -1
        scores["oss_download_score"] = ...

        # 指標 4: 開發者活動加速度 ★最領先的指標★
        # 查 pypi_downloads，計算 api_client + agent 類別的 WoW 合計變化
        # api_client WoW > +15% 且 agent WoW > +15% → +1
        # 任一 < -15% → -1
        # 其他 → 0
        #
        # 為什麼這是最領先的:
        # 開發者安裝 SDK → 3-6 月後應用上線 → 再 3-6 月 token 消耗暴增
        # 所以 PyPI 比 token 量提早 6-12 個月
        scores["developer_activity_score"] = ...

        # ═══ 供需即時指標 ═══

        # 指標 5: GPU 租金趨勢
        # 查 gpu_rental_pricing，H100_SXM 的 7 天均價 vs 30 天均價
        # 7d > 30d (在漲) → +1 (供不應求)
        # 差距 < 5% → 0
        # 7d < 30d (在跌) → -1 (供給追上)
        scores["gpu_rental_score"] = ...

        # ═══ 生態成熟度指標 ═══

        # 指標 6: 新 frontier 模型頻率
        # 查 api_pricing，近 30 天新出現的 frontier model 數量
        # >= 3 → +1
        # 1~2 → 0
        # 0 → -1
        scores["new_model_score"] = ...

        # 指標 7: AI infra GitHub 活躍度
        # 查 github_repo_metrics，所有 tracked repo 的 stars_delta_7d 合計
        # 本週 vs 4 週均值，成長 > 30% → +1
        # -30% ~ +30% → 0
        # < -30% → -1
        scores["github_infra_score"] = ...

        # ═══ 總分與階段判定 ═══
        total = sum(scores.values())
        
        # 額外計算: 需求面子分 vs 供需面
        demand_score = scores["capex_score"] + scores["api_pricing_score"] + \
                       scores["oss_download_score"] + scores["developer_activity_score"]
        supply_demand_score = scores["gpu_rental_score"]
        
        if total >= 5:
            phase = "early_or_acceleration"      # 初升段或主升段
        elif total >= 2:
            phase = "acceleration_divergent"      # 主升段但動能分歧
        elif total >= -1:
            phase = "deceleration"                # 末升段，開始減速
        else:
            phase = "reversal_risk"               # 反轉風險
        
        # 特殊警告: 需求面減速但 GPU 租金仍高 → 訂單慣性假象
        if demand_score <= 0 and supply_demand_score >= 1:
            phase += "_with_inertia_warning"

        # 寫入 cycle_phase_scores 表
        ...
```

**階段解讀與策略**:

```
+5 ~ +7  初升段/主升段加速 → 積極布局二階三階
+2 ~ +4  主升段動能分歧    → 持有為主，注意哪些指標在轉弱
 0 ~ +1  末升段減速        → 開始減碼二階，三階注意停利
-1 ~ -7  反轉風險          → 清倉或極低倉位，等下一個週期

特殊狀態:
*_with_inertia_warning → 最危險: 需求在退但供給還在加
                          不要被 GPU 租金/營收還OK 騙了
```

**重要**: 此 scorecard 是輔助人類判斷的工具，不是自動交易訊號。系統產出分數，人做最終決策。

> **品類輪動偵測 + 週報自動產出已移至 TODO**
> - 輪動偵測：規格自承累積 12 週以上資料前不可靠，且 36 個權重無 backtest 等於猜。
> - 週報：屬於展示層，先以 SQL/Notebook 直接查詢數值即可。
> 等 Phase 1~4 真實資料累積 6+ 個月後，再回頭實作這兩個功能（可反向校正權重）。

---

## 供應鏈映射初始資料

`scripts/seed_mapping.py` 灌入以下初始映射:

### token_growth（雲廠商 token 量暴增）

| tier | symbol | name | market | sub_sector |
|------|--------|------|--------|------------|
| 1 | NVDA | Nvidia | US | GPU |
| 1 | AMD | AMD | US | GPU |
| 1 | 000660.KS | SK Hynix | KR | HBM |
| 1 | MU | Micron | US | HBM |
| 1 | 005930.KS | Samsung | KR | HBM |
| 2 | 2330.TW | 台積電 | TW | CoWoS |
| 2 | 3711.TW | 日月光 | TW | CoWoS |
| 2 | 2090.TW | 金像電 | TW | PCB |
| 2 | 3044.TW | 健鼎 | TW | PCB |
| 3 | 3017.TW | 奇鋐 | TW | cooling |
| 3 | 3324.TW | 雙鴻 | TW | cooling |
| 3 | 2308.TW | 台達電 | TW | power |

### pricing_drop（API 定價暴跌 → ASIC 崛起）

| tier | symbol | name | market | sub_sector |
|------|--------|------|--------|------------|
| 1 | AVGO | Broadcom | US | ASIC |
| 1 | MRVL | Marvell | US | ASIC |
| 1 | 3661.TW | 世芯-KY | TW | ASIC |
| 1 | 3443.TW | 創意 | TW | ASIC |
| 2 | GOOG | Google (TPU) | US | custom_silicon |
| 2 | META | Meta (MTIA) | US | custom_silicon |

### edge_inference（端側模型下載暴增）

| tier | symbol | name | market | sub_sector |
|------|--------|------|--------|------------|
| 1 | AAPL | Apple | US | edge_soc |
| 1 | QCOM | Qualcomm | US | edge_soc |
| 1 | 2454.TW | 聯發科 | TW | edge_soc |
| 2 | MU | Micron | US | DRAM_NAND |
| 2 | 000660.KS | SK Hynix | KR | DRAM_NAND |
| 2 | 8299.TW | 群聯 | TW | NAND_controller |

### agent_maturity（Agent 框架普及）

| tier | symbol | name | market | sub_sector |
|------|--------|------|--------|------------|
| 1 | DDOG | Datadog | US | observability |
| 2 | NET | Cloudflare | US | security |

### token_club_growth（1T token 俱樂部成長）

| tier | symbol | name | market | sub_sector |
|------|--------|------|--------|------------|
| 1 | 3714.TW | 光環 | TW | optical |
| 1 | 3081.TW | 聯亞 | TW | optical |
| 1 | COHR | Coherent | US | optical |
| 1 | LITE | Lumentum | US | optical |
| 2 | 8996.TW | 高力 | TW | liquid_cooling |
| 2 | 2059.TW | 川湖 | TW | liquid_cooling |

### developer_ecosystem（AI 開發者活動暴增，最領先 6-12 月）

此訊號對應的受益者與 token_growth 大致相同，但 estimated_lag_weeks 更長（因為需求尚未傳導到硬體端）。

| tier | symbol | name | market | sub_sector | notes |
|------|--------|------|--------|------------|-------|
| 1 | NVDA | Nvidia | US | GPU | 開發者暴增 → 6-12月後 token 暴增 → GPU 需求 |
| 1 | AMD | AMD | US | GPU | 同上 |
| 2 | 000660.KS | SK Hynix | KR | HBM | 二階延伸 |
| 2 | MU | Micron | US | HBM | 二階延伸 |
| 2 | AAPL | Apple | US | edge_soc | agent 套件暴增 → 端側 agent 需求 |
| 2 | QCOM | Qualcomm | US | edge_soc | 同上 |
| 2 | 2454.TW | 聯發科 | TW | edge_soc | 同上 |

### capex_buildout（雲廠商 CapEx 加速 → 先進製程擴產 → 設備/材料需求）

設備股的 lead time 比 GPU/HBM 更長（T+20~32 週），因果鏈為：
雲廠商宣布 CapEx → 委托台積電擴產 → 台積電下設備訂單 → 設備商出貨（6~18 個月交期）

`capex_buildout` 是獨立的 signal_category，不混入 token_growth 的 tier 結構。
觸發條件：與 `capex_acceleration` 訊號綁定，當 >= 2 家雲廠商的 Capex QoQ 同時加速時觸發。

**半導體設備（Tier 1）**

| tier | symbol | name | market | sub_sector | estimated_lag_weeks |
|------|--------|------|--------|------------|-------------------|
| 1 | ASML | ASML | US | litho_equipment | 28 |
| 1 | AMAT | Applied Materials | US | deposition_equipment | 22 |
| 1 | LRCX | Lam Research | US | etch_equipment | 22 |
| 1 | KLAC | KLA | US | inspection_equipment | 22 |
| 1 | 8035.T | Tokyo Electron (TEL) | JP | process_equipment | 24 |
| 1 | 3583.TW | 辛耘 | TW | cleaning_equipment | 20 |
| 1 | 6187.TW | 萬潤 | TW | thermal_process | 20 |
| 1 | 3131.TW | 弘塑 | TW | wet_process | 20 |

**半導體材料/光罩（Tier 2）**

| tier | symbol | name | market | sub_sector | estimated_lag_weeks |
|------|--------|------|--------|------------|-------------------|
| 2 | ENTG | Entegris | US | process_materials | 16 |
| 2 | PLAB | Photronics | US | photomask | 14 |
| 2 | 4063.T | 信越化學 | JP | silicon_wafer_photoresist | 18 |
| 2 | 1773.TW | 勝一 | TW | chemicals | 14 |

### power_demand（資料中心電力需求，Phase 2 擴充）

MVP 先放入靜態映射，Phase 2 加入電力 PPA 相關爬蟲後啟用訊號觸發。

| tier | symbol | name | market | sub_sector |
|------|--------|------|--------|------------|
| 1 | CEG | Constellation Energy | US | power_generation |
| 1 | VST | Vistra | US | power_generation |
| 2 | ETN | Eaton | US | power_equipment |
| 2 | 1519.TW | 華城 | TW | transformer |
| 2 | 1503.TW | 士電 | TW | transformer |
| 3 | 2308.TW | 台達電 | TW | power_supply |

---

## 回補腳本規格

### `scripts/backfill_capex.py`

**用途**: 從 macrotrends.net 自動爬取 2020 Q1 ~ 今天的雲廠商季度 Capex，灌入 historical_capex 表。

**資料來源**: macrotrends.net（免費、無需認證、有完整季度 Capex 歷史頁面）

**追蹤公司與對應 URL**:
```python
MACROTRENDS_CAPEX_URLS = {
    "microsoft": "https://www.macrotrends.net/stocks/charts/MSFT/microsoft/capital-expenditures",
    "google":    "https://www.macrotrends.net/stocks/charts/GOOG/alphabet/capital-expenditures",
    "meta":      "https://www.macrotrends.net/stocks/charts/META/meta-platforms/capital-expenditures",
    "amazon":    "https://www.macrotrends.net/stocks/charts/AMZN/amazon/capital-expenditures",
    "nvidia":    "https://www.macrotrends.net/stocks/charts/NVDA/nvidia/capital-expenditures",
}
```

**爬取邏輯**:
1. 用 httpx GET 各公司的 macrotrends 頁面（需帶 Referer header，否則回 403）
2. macrotrends 季度資料藏在 HTML 的 `<script>` tag 中，格式為 JS 變數賦值
3. 用正則抽取 `var originalData = [...]` 並解析 JSON
4. 每筆記錄格式：`{"date": "2024-03-31", "value": "14000"}` — value 單位為百萬美元，需 / 1000 轉十億
5. 從日期推算季度：`Q1=1-3月, Q2=4-6月, Q3=7-9月, Q4=10-12月`
6. 計算 `capex_qoq / capex_yoy`（需前一筆/去年同季）
7. `INSERT INTO historical_capex ... ON CONFLICT (company, quarter) DO NOTHING`

**注意事項**:
- macrotrends 有反爬機制：請求間隔 >= 3 秒，User-Agent 設為一般瀏覽器，帶 `Referer: https://www.macrotrends.net`
- 若 HTML 結構改變導致 JS 變數抽取失敗，log 警告並跳過（不中斷其他公司）
- `ai_capex_pct` 全部填 NULL（macrotrends 無此欄位，法說會揭露後手動補）
- 爬取完成後請人工抽查 2-3 筆與官方財報核對

**執行方式**: `python scripts/backfill_capex.py`，只需跑一次。後續每季新財報出來後重跑（ON CONFLICT DO NOTHING 不會覆蓋已有資料）。

### `scripts/backfill_github_stars.py`

**用途**: 用 star-history.com 的 API 或爬蟲回補 tracked repos 的歷史 star 數。至少回補 12 個月，用來讓 InfraActivitySurgeRule 有 p90 基線。

**執行方式**: `python scripts/backfill_github_stars.py`，只需跑一次。

---

## supply_chain_mapping 額外欄位

在初始 seed 資料之外，supply_chain_mapping 表還需要以下欄位（已在 001_init.sql 定義，seed 時一併灌入）:

```sql
-- 追加到 supply_chain_mapping 表（在 001_init.sql 中加入）
ALTER TABLE supply_chain_mapping ADD COLUMN
    estimated_lag_weeks INTEGER,          -- 從訊號觸發到股價反應的預估週數
    earnings_confirmed  BOOLEAN DEFAULT FALSE, -- 最新一季財報是否已反映 AI 需求
    last_checked_quarter TEXT;            -- 最後確認的財報季度 (Q1_2026 等)
```

**estimated_lag_weeks 初始值**:

| tier | estimated_lag_weeks | 說明 |
|------|-------------------|------|
| 1 | 2 | 一階: 市場反應快，幾乎沒有資訊優勢 |
| 2 | 8 | 二階: 有 4-12 週窗口 |
| 3 | 16 | 三階: 有 12-24 週窗口，最有 alpha |

**earnings_confirmed**: 每季財報季後手動更新。當某 tier 的標的全部 earnings_confirmed=true，但下一 tier 還是 false，那個 false 的 tier 就是當前的輪動機會。

---

## Docker 設定

### docker-compose.yml

```yaml
version: "3.9"
services:
  db:
    image: postgres:16
    environment:
      POSTGRES_DB: token_tracker
      POSTGRES_USER: tracker
      POSTGRES_PASSWORD: ${DB_PASSWORD:-localdev}
    ports:
      - "5432:5432"
    volumes:
      - pgdata:/var/lib/postgresql/data

  tracker:
    build: .
    depends_on:
      - db
    environment:
      DATABASE_URL: postgresql://tracker:${DB_PASSWORD:-localdev}@db:5432/token_tracker
      GITHUB_TOKEN: ${GITHUB_TOKEN}
      LOG_LEVEL: ${LOG_LEVEL:-INFO}
    volumes:
      - ./src:/app/src

volumes:
  pgdata:
```

### Dockerfile

```dockerfile
FROM python:3.12-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY . .
CMD ["python", "-m", "src.scheduler"]
```

### .env.example

```bash
DB_PASSWORD=localdev
GITHUB_TOKEN=ghp_your_token_here
LOG_LEVEL=INFO
SCRAPE_ON_STARTUP=false
```

---

## Makefile

```makefile
.PHONY: up down migrate seed test run-once logs backfill

up:                    ## 啟動 db + tracker
	docker-compose up -d

down:                  ## 關閉所有容器
	docker-compose down

migrate:               ## 執行資料庫 migration（Phase 1: 001+002，Phase 3: 003）
	docker-compose exec tracker python -m src.db migrate

seed:                  ## 灌入供應鏈映射初始資料
	docker-compose exec tracker python scripts/seed_mapping.py

test:                  ## 跑測試
	docker-compose exec tracker pytest tests/ -v

run-once:              ## 手動執行所有爬蟲一次（不等排程）
	docker-compose exec tracker python -m src.scheduler --run-once

backfill:              ## 從 macrotrends 回補歷史 Capex + GitHub stars
	docker-compose exec tracker python scripts/backfill_capex.py
	docker-compose exec tracker python scripts/backfill_github_stars.py

logs:                  ## 看 tracker 日誌
	docker-compose logs -f tracker
```

---

## 環境變數

| 變數 | 必要 | 說明 | 預設值 |
|------|------|------|--------|
| `DATABASE_URL` | 是 | PostgreSQL 連線字串 | - |
| `GITHUB_TOKEN` | 是 | GitHub Personal Access Token (read-only) | - |
| `LOG_LEVEL` | 否 | 日誌等級 | INFO |
| `SCRAPE_ON_STARTUP` | 否 | 啟動時立即跑一次所有爬蟲 | false |
| `SIGNAL_LOOKBACK_DAYS` | 否 | 訊號計算回看天數 | 30 |

---

## 驗收標準

MVP 完成時應滿足:

**Phase 1 驗收（資料採集 + 完整供應鏈盤點）：**
1. `docker-compose up` 能一鍵啟動 PostgreSQL 16 + Tracker
2. `make migrate` 執行 001 + 002，共建立 11 張資料表與對應 index
3. `make seed` 灌入供應鏈映射（約 57 筆，含 `estimated_lag_weeks`，涵蓋 8 個 signal_category，包含美/台/韓/日股）
4. `make run-once` 手動觸發所有 7 個爬蟲執行一次：
   - 每個爬蟲成功抓到資料並寫入 DB
   - `scraper_runs` 表有對應執行紀錄
   - 失敗時 `status='failed'` 且 `error_message` 有內容，不中斷其他爬蟲
5. 排程器啟動後按各爬蟲的 cron 表達式自動執行
6. `scripts/backfill_capex.py` 能從 macrotrends 爬取並灌入 2020~今的 `historical_capex` 資料
7. `scripts/backfill_github_stars.py` 能回補 12 個月 star 歷史
8. `make test` 跑通 Phase 1 測試：各爬蟲 parser 的單元測試（fixture mock response）
9. 所有日誌用 structlog JSON 格式輸出

**Phase 2 驗收（訊號引擎啟動）：**
10. 訊號引擎在每日爬蟲完成後自動執行 6 條規則
11. 觸發的訊號寫入 `computed_signals`，含 `beneficiaries` JSONB（從 supply_chain_mapping 查得）
12. 30 天前的舊訊號自動標記 `is_active=false`
13. 訊號規則的單元測試（給定假資料，驗證是否正確觸發，含 `developer_activity_surge`）

**Phase 3 驗收（週期位置判斷）：**
14. `make migrate`（003）建立 `cycle_phase_scores` 表
15. 每週日自動計算週期評分（7 個指標 + 需求/供需/生態子分 + 總分 + 階段標籤 + 慣性警告）
16. `cycle_phase_scores` 計算邏輯的單元測試（含慣性警告觸發）

**Phase 4 驗收（維運階段，無 deadline）：**
17. `TRACKED_PACKAGES` 每 1-2 個月人工檢視一次（看 CHANGELOG）
18. 每季財報季後人工補 `historical_capex.ai_capex_pct`
19. 季度回顧訊號觸發的後續股價反應，調整 `estimated_lag_weeks` 與訊號閾值

---

## 重要約束

- **不做前端 / Dashboard**: Phase 1~4 只做 data pipeline，產出資料以 SQL 直接查詢
- **爬蟲解析容錯**: 每個 provider 的 parser 獨立 try-except，一個壞了不影響其他
- **遵守 rate limit**: GitHub API 用 token 認證 (5000/hr)；網頁爬取每請求間隔至少 2 秒；pypistats.org 無認證限制但每請求間隔 1 秒；macrotrends 每請求間隔 3 秒
- **資料只追加**: time-series 資料 INSERT only，不做 UPDATE/DELETE
- **時區統一 UTC**: 所有 TIMESTAMPTZ 存 UTC
- **股票代碼格式**: 美股 = ticker (NVDA)，台股 = {number}.TW (2330.TW)，韓股 = {number}.KS (000660.KS)，日股 = {number}.T (8035.T)
- **週期評分是輔助工具**: `cycle_phase_scores` 的階段標籤僅供參考，不作為自動交易信號
- **Capex 回補資料需人工驗證**: backfill_capex.py 的數字來自 macrotrends 自動爬取，需抽查 2-3 筆與官方財報核對
- **開發者活動是最領先指標**: `developer_activity_surge` 訊號的 lead time 為 6-12 個月，不適合短線操作，需搭配其他訊號交叉驗證
- **PyPI 套件清單需要維護**: AI 生態變化快，`TRACKED_PACKAGES` 每 1-2 個月人工檢視更新
- **設備股 lag 偏長**: `capex_buildout` 標的的 `estimated_lag_weeks` 為 20~28 週，比 `token_growth` tier 1 長得多，訊號觸發後不要追高
