"""AI API 定價爬蟲（資料源 1）。

方法：硬寫已知定價快照，每天寫入一筆。
原因：所有主流 provider 定價頁面都是 client-side render，無法直接 HTML 解析。
維護：每 1-2 月人工更新 KNOWN_PRICING（Phase 4）。

價格單位：USD per 1M tokens。
source_url 指向各 provider 官方定價頁。
"""

from datetime import datetime, timezone

import asyncpg
import structlog

from src.models import ScrapeResult
from src.scrapers.base import BaseScraper

log = structlog.get_logger()

# 格式: (provider, model_name, model_tier, input_$/M, output_$/M, cache_input, batch_input, batch_output, source_url)
# None = 該欄位不適用
KNOWN_PRICING: list[tuple] = [
    # ── OpenAI ──────────────────────────────────────────────────────
    ("openai", "gpt-4o",              "flagship",  2.50,  10.00, 1.25,  1.25,  5.00,  "https://openai.com/api/pricing"),
    ("openai", "gpt-4o-mini",         "efficient", 0.15,   0.60, 0.075, 0.075, 0.30,  "https://openai.com/api/pricing"),
    ("openai", "o3",                  "reasoning", 10.00,  40.00, 2.50, None,  None,  "https://openai.com/api/pricing"),
    ("openai", "o4-mini",             "reasoning",  1.10,   4.40, None, None,  None,  "https://openai.com/api/pricing"),
    # ── Anthropic ───────────────────────────────────────────────────
    ("anthropic", "claude-opus-4-7",    "flagship",  15.00,  75.00, 1.50, 7.50,  37.50, "https://www.anthropic.com/pricing"),
    ("anthropic", "claude-sonnet-4-6",  "flagship",   3.00,  15.00, 0.30, 1.50,   7.50, "https://www.anthropic.com/pricing"),
    ("anthropic", "claude-haiku-4-5",   "efficient",  0.80,   4.00, 0.08, 0.40,   2.00, "https://www.anthropic.com/pricing"),
    # ── Google ──────────────────────────────────────────────────────
    ("google", "gemini-2.5-pro",      "flagship",   1.25,  10.00, 0.315,None,  None,  "https://ai.google.dev/pricing"),
    ("google", "gemini-2.5-flash",    "efficient",  0.15,   0.60, None, None,  None,  "https://ai.google.dev/pricing"),
    ("google", "gemini-2.0-flash",    "efficient",  0.10,   0.40, None, None,  None,  "https://ai.google.dev/pricing"),
    # ── Mistral ─────────────────────────────────────────────────────
    ("mistral", "mistral-large-2",    "flagship",   2.00,   6.00, None, 1.00,  3.00,  "https://mistral.ai/technology/#pricing"),
    ("mistral", "mistral-small-3",    "efficient",  0.10,   0.30, None, None,  None,  "https://mistral.ai/technology/#pricing"),
    # ── Cohere ──────────────────────────────────────────────────────
    ("cohere", "command-r-plus",      "flagship",   2.50,  10.00, None, None,  None,  "https://cohere.com/pricing"),
    ("cohere", "command-r",           "efficient",  0.15,   0.60, None, None,  None,  "https://cohere.com/pricing"),
    # ── DeepSeek ────────────────────────────────────────────────────
    ("deepseek", "deepseek-chat",     "flagship",   0.27,   1.10, 0.07, None,  None,  "https://api-docs.deepseek.com/quick_start/pricing"),
    ("deepseek", "deepseek-reasoner", "reasoning",  0.55,   2.19, 0.14, None,  None,  "https://api-docs.deepseek.com/quick_start/pricing"),
]


class APIPricingScraper(BaseScraper):
    name = "api_pricing"
    schedule = "0 7 * * *"  # 每天 UTC 07:00

    async def scrape(self, pool: asyncpg.Pool) -> ScrapeResult:
        scraped_at = datetime.now(timezone.utc)
        inserted = 0

        async with pool.acquire() as conn:
            for row in KNOWN_PRICING:
                (provider, model_name, model_tier,
                 inp, out, cache_inp, batch_inp, batch_out, source_url) = row

                await conn.execute(
                    """
                    INSERT INTO api_pricing
                        (time, provider, model_name, model_tier,
                         input_price_per_m, output_price_per_m,
                         cache_input_price, batch_input_price, batch_output_price,
                         source_url)
                    VALUES ($1,$2,$3,$4,$5,$6,$7,$8,$9,$10)
                    """,
                    scraped_at,
                    provider,
                    model_name,
                    model_tier,
                    inp,
                    out,
                    cache_inp,
                    batch_inp,
                    batch_out,
                    source_url,
                )
                inserted += 1
                log.debug("api_pricing_inserted", provider=provider, model=model_name)

        return ScrapeResult(status="success", rows_inserted=inserted)


if __name__ == "__main__":
    from src.scrapers.runner import cli_main

    cli_main(APIPricingScraper)
