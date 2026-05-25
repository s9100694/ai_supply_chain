"""IR / 研究部落格 RSS 爬蟲（資料源 5）。

使用 feedparser 抓各大 AI 公司官方 IR/Blog RSS。
重複的 entry（feed_url + entry_id）直接跳過（UNIQUE 約束）。

為什麼重要：Capex 公告、財報展望直接影響供應鏈備貨。
"""

import asyncio
import re
from datetime import datetime, timezone

import asyncpg
import feedparser
import structlog

from src.models import ScrapeResult
from src.scrapers.base import BaseScraper

log = structlog.get_logger()

# (company_name, feed_url)
RSS_FEEDS: list[tuple[str, str]] = [
    ("nvidia",    "https://blogs.nvidia.com/feed/"),
    ("amd",       "https://ir.amd.com/rss/news-releases.xml"),
    ("google",    "https://blog.google/technology/ai/rss/"),
    ("microsoft", "https://blogs.microsoft.com/ai/feed/"),
    ("meta",      "https://engineering.fb.com/feed/"),
    ("amazon",    "https://aws.amazon.com/blogs/aws/feed/"),
    # intel/openai/anthropic 無公開 RSS，暫時移除
]


class IRBlogRSSScraper(BaseScraper):
    name = "ir_blog_rss"
    schedule = "0 8 * * *"  # 每天 UTC 08:00

    async def scrape(self, pool: asyncpg.Pool) -> ScrapeResult:
        inserted = 0
        skipped = 0
        failed: list[str] = []

        for company, url in RSS_FEEDS:
            try:
                new, skip = await self._process_feed(pool, company, url)
                inserted += new
                skipped += skip
            except Exception as exc:
                log.warning("rss_feed_failed", company=company, url=url, error=f"{type(exc).__name__}: {exc}")
                failed.append(company)

        if not failed:
            status: str = "success"
        elif inserted == 0 and skipped == 0:
            status = "failed"
        else:
            status = "partial"

        return ScrapeResult(
            status=status,  # type: ignore[arg-type]
            rows_inserted=inserted,
            error_message=", ".join(failed) if status == "failed" else None,
            metadata={
                "skipped_duplicates": skipped,
                **({"failed_feeds": failed} if failed else {}),
            } if (skipped or failed) else None,
        )

    async def _process_feed(self, pool: asyncpg.Pool, company: str, url: str) -> tuple[int, int]:
        feed = await asyncio.to_thread(feedparser.parse, url)
        if feed.bozo and not feed.entries:
            raise ValueError(f"feedparser error: {feed.bozo_exception}")

        new = 0
        skipped = 0
        for entry in feed.entries:
            entry_id = entry.get("id") or entry.get("link") or ""
            if not entry_id:
                continue

            published_at = _parse_date(entry)
            title = entry.get("title", "")
            link = entry.get("link", "")
            snippet = _get_snippet(entry)

            async with pool.acquire() as conn:
                result = await conn.execute(
                    """
                    INSERT INTO ir_rss_entries
                        (feed_url, entry_id, title, published_at, link, company, content_snippet)
                    VALUES ($1,$2,$3,$4,$5,$6,$7)
                    ON CONFLICT (feed_url, entry_id) DO NOTHING
                    """,
                    url, entry_id, title, published_at, link, company, snippet,
                )
            # asyncpg execute 回傳 "INSERT 0 N"
            if result.endswith(" 1"):
                new += 1
            else:
                skipped += 1

        return new, skipped


def _parse_date(entry: dict) -> datetime | None:
    for field in ("published_parsed", "updated_parsed"):
        t = entry.get(field)
        if t:
            return datetime(*t[:6], tzinfo=timezone.utc)
    return None


def _get_snippet(entry: dict, max_len: int = 500) -> str | None:
    for field in ("summary", "content"):
        val = entry.get(field)
        if not val:
            continue
        if isinstance(val, list):
            val = val[0].get("value", "") if val else ""
        text = re.sub(r"<[^>]+>", "", str(val)).strip()
        if text:
            return text[:max_len]
    return None


if __name__ == "__main__":
    from src.scrapers.runner import cli_main

    cli_main(IRBlogRSSScraper)
