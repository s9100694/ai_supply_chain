.PHONY: help up down migrate seed test run-once logs backfill build

help:                  ## 顯示這份說明
	@grep -E '^[a-zA-Z_-]+:.*?## .*$$' $(MAKEFILE_LIST) | awk 'BEGIN {FS = ":.*?## "}; {printf "  \033[36m%-15s\033[0m %s\n", $$1, $$2}'

build:                 ## 重建 tracker image
	docker-compose build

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
