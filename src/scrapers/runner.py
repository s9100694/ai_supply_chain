"""Standalone runner — 給每個 scraper 的 `if __name__ == '__main__'` 用。

用法（每個 scraper 檔末尾）：
    if __name__ == "__main__":
        from src.scrapers.runner import cli_main
        cli_main(MyScraper)
"""

import asyncio

from src.db import get_pool
from src.logging_config import configure_logging
from src.models import ScrapeResult
from src.scrapers.base import BaseScraper


async def _run_scraper(scraper_cls: type[BaseScraper]) -> ScrapeResult:
    configure_logging()
    pool = await get_pool()
    try:
        return await scraper_cls().run(pool)
    finally:
        await pool.close()


def cli_main(scraper_cls: type[BaseScraper]) -> None:
    asyncio.run(_run_scraper(scraper_cls))
