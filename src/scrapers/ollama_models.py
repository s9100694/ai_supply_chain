"""本機/邊緣推論模型熱度爬蟲（資料源 2b）。

原本嘗試爬 ollama.com，但該網站為 client-side render，無法直接解析。
改用 HuggingFace API 查詢 GGUF 格式 + text-generation 的模型：
  - GGUF 是 Ollama / llama.cpp 用的格式，下載量直接反映本機推論需求
  - 訊號意義相同：「自建推論」趨勢 → 雲端 API 的競爭壓力指標

API: https://huggingface.co/api/models?library=gguf&pipeline_tag=text-generation
"""

from datetime import datetime, timezone

import asyncpg
import httpx
import structlog

from src.models import ScrapeResult
from src.scrapers.base import BaseScraper
from src.utils.retry import http_retry

log = structlog.get_logger()

HF_API = "https://huggingface.co/api/models"
TOP_N = 50


class OllamaModelsScraper(BaseScraper):
    name = "ollama_models"
    schedule = "30 9 * * *"  # 每天 UTC 09:30

    async def scrape(self, pool: asyncpg.Pool) -> ScrapeResult:
        scraped_at = datetime.now(timezone.utc)

        async with httpx.AsyncClient(timeout=30.0) as client:
            try:
                models = await self._fetch_gguf_models(client)
            except Exception as exc:
                return ScrapeResult(
                    status="failed",
                    rows_inserted=0,
                    error_message=f"{type(exc).__name__}: {exc}",
                )

        if not models:
            return ScrapeResult(status="failed", rows_inserted=0, error_message="no models returned")

        inserted = 0
        for rank, m in enumerate(models[:TOP_N], start=1):
            model_id = m.get("id") or ""
            downloads = m.get("downloads") or 0
            likes = m.get("likes") or 0
            family = model_id.split("/")[0].lower() if "/" in model_id else model_id.split("-")[0]
            downloads_delta = await self._calc_downloads_delta(pool, model_id, downloads)

            async with pool.acquire() as conn:
                await conn.execute(
                    """
                    INSERT INTO oss_model_traction
                        (time, platform, model_id, model_family, param_size,
                         downloads, downloads_delta, likes, trending_rank, source_url)
                    VALUES ($1,$2,$3,$4,$5,$6,$7,$8,$9,$10)
                    """,
                    scraped_at,
                    "gguf",
                    model_id,
                    family,
                    None,  # param_size: HF tags 不固定，暫略
                    downloads,
                    downloads_delta,
                    likes,
                    rank,
                    f"https://huggingface.co/{model_id}",
                )
            inserted += 1

        return ScrapeResult(status="success", rows_inserted=inserted)

    @http_retry
    async def _fetch_gguf_models(self, client: httpx.AsyncClient) -> list[dict]:
        resp = await client.get(
            HF_API,
            params={
                "library": "gguf",
                "pipeline_tag": "text-generation",
                "sort": "downloads",
                "direction": "-1",
                "limit": TOP_N,
            },
        )
        resp.raise_for_status()
        return resp.json()

    async def _calc_downloads_delta(
        self, pool: asyncpg.Pool, model_id: str, current: int
    ) -> int | None:
        if not current:
            return None
        async with pool.acquire() as conn:
            prev = await conn.fetchval(
                """
                SELECT downloads FROM oss_model_traction
                WHERE model_id = $1 AND platform = 'gguf'
                  AND time <= now() - INTERVAL '6 days'
                ORDER BY time DESC LIMIT 1
                """,
                model_id,
            )
        return (current - prev) if prev is not None else None


if __name__ == "__main__":
    from src.scrapers.runner import cli_main

    cli_main(OllamaModelsScraper)
