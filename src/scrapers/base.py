"""BaseScraper 抽象基底類別。

生命週期（由 run() 控制）：
    1. INSERT INTO scraper_runs (status='running')
    2. 呼叫 self.scrape(pool)，子類別實作實際爬取與寫入對應的表
    3. UPDATE scraper_runs SET status/rows_inserted/finished_at
    4. 例外時 UPDATE status='failed' + error_message，不再 raise（避免影響其他爬蟲）
"""

import json
from abc import ABC, abstractmethod
from datetime import datetime, timezone
from typing import ClassVar

import asyncpg
import structlog

from src.models import ScrapeResult

log = structlog.get_logger()


class BaseScraper(ABC):
    name: ClassVar[str]
    schedule: ClassVar[str]  # cron 表達式，由 APScheduler 解析（M5）

    @abstractmethod
    async def scrape(self, pool: asyncpg.Pool) -> ScrapeResult:
        """子類別實作：抓資料 → 寫入對應的表 → 回傳結果摘要。

        建議：子類別自行 catch 子項失敗（單一 package、單一 provider），
        在 metadata 註記失敗清單，僅在「完全跑不動」時讓例外往外拋。
        """

    async def run(self, pool: asyncpg.Pool) -> ScrapeResult:
        started_at = datetime.now(timezone.utc)
        run_id = await self._start(pool, started_at)
        log.info("scraper_start", name=self.name, run_id=run_id)

        try:
            result = await self.scrape(pool)
        except Exception as exc:
            err = f"{type(exc).__name__}: {exc}"
            log.exception("scraper_failed", name=self.name, run_id=run_id)
            await self._fail(pool, run_id, err)
            return ScrapeResult(status="failed", rows_inserted=0, error_message=err)

        await self._finish(pool, run_id, result)
        log.info(
            "scraper_done",
            name=self.name,
            run_id=run_id,
            status=result.status,
            rows=result.rows_inserted,
        )
        return result

    async def _start(self, pool: asyncpg.Pool, started_at: datetime) -> int:
        async with pool.acquire() as conn:
            return await conn.fetchval(
                """
                INSERT INTO scraper_runs (scraper_name, started_at, status)
                VALUES ($1, $2, 'running')
                RETURNING id
                """,
                self.name,
                started_at,
            )

    async def _finish(
        self, pool: asyncpg.Pool, run_id: int, result: ScrapeResult
    ) -> None:
        async with pool.acquire() as conn:
            await conn.execute(
                """
                UPDATE scraper_runs
                SET finished_at  = $1,
                    status       = $2,
                    rows_inserted = $3,
                    error_message = $4,
                    metadata     = $5::jsonb
                WHERE id = $6
                """,
                datetime.now(timezone.utc),
                result.status,
                result.rows_inserted,
                result.error_message,
                json.dumps(result.metadata) if result.metadata else None,
                run_id,
            )

    async def _fail(self, pool: asyncpg.Pool, run_id: int, error_message: str) -> None:
        async with pool.acquire() as conn:
            await conn.execute(
                """
                UPDATE scraper_runs
                SET finished_at  = $1,
                    status       = 'failed',
                    error_message = $2
                WHERE id = $3
                """,
                datetime.now(timezone.utc),
                error_message,
                run_id,
            )
