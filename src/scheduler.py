"""APScheduler 主排程器。

每個爬蟲依各自 schedule cron 表達式執行。
--run-once 旗標：依序執行全部爬蟲後退出（用於手動觸發 / CI 驗證）。
"""

import asyncio
import sys

import structlog
from apscheduler.schedulers.asyncio import AsyncIOScheduler
from apscheduler.triggers.cron import CronTrigger

from src.db import get_pool, migrate
from src.logging_config import configure_logging
from src.scrapers.api_pricing import APIPricingScraper
from src.scrapers.github_trending import GitHubTrendingScraper
from src.scrapers.gpu_rental import GpuRentalScraper
from src.scrapers.hf_models import HFModelsScraper
from src.scrapers.ir_blog_rss import IRBlogRSSScraper
from src.scrapers.ollama_models import OllamaModelsScraper
from src.scrapers.pypi_downloads import PyPIDownloadsScraper

log = structlog.get_logger()

ALL_SCRAPERS = [
    APIPricingScraper,
    HFModelsScraper,
    OllamaModelsScraper,
    GitHubTrendingScraper,
    IRBlogRSSScraper,
    GpuRentalScraper,
    PyPIDownloadsScraper,
]


async def _run_scraper_job(scraper_cls, pool) -> None:
    await scraper_cls().run(pool)


async def main() -> None:
    configure_logging()
    log.info("scheduler_starting")

    await migrate()

    pool = await get_pool()
    scheduler = AsyncIOScheduler()

    for cls in ALL_SCRAPERS:
        scheduler.add_job(
            _run_scraper_job,
            CronTrigger.from_crontab(cls.schedule),
            args=[cls, pool],
            id=cls.name,
            name=cls.name,
            max_instances=1,
            misfire_grace_time=300,
        )
        log.info("scraper_scheduled", name=cls.name, cron=cls.schedule)

    scheduler.start()
    log.info("scheduler_started", scraper_count=len(ALL_SCRAPERS))

    try:
        while True:
            await asyncio.sleep(60)
    except (KeyboardInterrupt, SystemExit):
        pass
    finally:
        scheduler.shutdown()
        await pool.close()
        log.info("scheduler_stopped")


async def run_once() -> None:
    """依序執行所有爬蟲一次，用於手動驗證或 CI。"""
    configure_logging()
    await migrate()

    pool = await get_pool()
    try:
        for cls in ALL_SCRAPERS:
            log.info("run_once_start", name=cls.name)
            result = await cls().run(pool)
            log.info("run_once_done", name=cls.name, status=result.status, rows=result.rows_inserted)
    finally:
        await pool.close()


def cli() -> None:
    if "--run-once" in sys.argv:
        asyncio.run(run_once())
    else:
        asyncio.run(main())


if __name__ == "__main__":
    cli()
