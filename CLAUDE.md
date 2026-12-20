# CLAUDE.md

Token Economy Tracker：用爬蟲收集 AI 產業的訊號（API 定價、模型下載、GPU 租價、PyPI 下載量、GitHub 活躍度、法說會與部落格），寫進 PostgreSQL，再映射到供應鏈投資標的。完整規格在 `doc/token-economy-tracker-mvp.md`。通用的寫程式守則在 `.claude/CLAUDE.md`。

## 結構

- `src/scrapers/`：每個資料來源一個爬蟲，都繼承 `base.py` 的 `BaseScraper`；`scrape()` 負責抓資料並寫入對應的資料表。
- `src/scheduler.py`：APScheduler 排程；`src/db.py`：連線池與 migration。
- `src/mcp_servers/`：對外提供訊號的 MCP 插座。
- `migrations/`：SQL schema；`scripts/`：灌資料、回補歷史。

## 測試

```bash
python -m pytest -q
```

- 測試**不能連網、不能連資料庫**。爬蟲要測的是解析邏輯：把網頁或 API 回應存成 `tests/fixtures/` 底下的檔案，餵給解析函式。
- 需要資料庫的部分（`scrape()` 寫入、`BaseScraper.run()`）用假的 pool 替身，或先不測。
- `src/config.py` 的 `Settings` 一定要有 `DATABASE_URL`；測試要用到時，用 `monkeypatch.setenv` 給假值，不要讀 `.env`。
- `make test` 是在 docker 容器裡跑；開發工頭用上面的指令、在沒有網路和資料庫的環境跑，測試要在這種環境也能過。

## 規則

- 秘密（`DATABASE_URL`、`GITHUB_TOKEN`）只從環境變數讀，不寫進程式、測試資料或 log。
- 這個 GitHub repo 是公開的。
- 不要修改這些路徑（工頭的禁區，碰到就會被擋下）：`migrations/`、`src/mcp_servers/`、`scripts/`、`Dockerfile`、`docker-compose.yml`、`requirements.txt`、`pyproject.toml`、`CLAUDE.md`、`.claude/`。需要改的話，停下來問。
- 不新增依賴。

## Agent skills

### Issue tracker

工單放在 GitHub Issues，用 `gh` 操作。見 `docs/agents/issue-tracker.md`。

### Triage labels

預設的 5 個標籤，加上工頭專用的 `agent-working`。見 `docs/agents/triage-labels.md`。

### Domain docs

單一專案：根目錄的 `GLOSSARY.md`（用到時再建）和 `docs/adr/`。見 `docs/agents/domain.md`。
