"""HuggingFace 開源模型熱度爬蟲（資料源 2a）。

API: https://huggingface.co/api/models?sort=downloads&direction=-1&limit=100
回應: JSON array，每筆含 modelId, downloads, likes, tags...

為什麼重要：OSS 模型下載量代表「自建推論」趨勢，威脅或補充 API 消費。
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

# 追蹤的 model family（小寫 prefix 比對 modelId）
TRACKED_FAMILIES = [
    "meta-llama",
    "mistralai",
    "google",          # gemma
    "microsoft",       # phi
    "qwen",
    "deepseek-ai",
    "01-ai",
    "cohere",
    "anthropic",
    "openai",          # whisper, clip 等
]

# 對每個 family 拉 top-10
LIMIT_PER_FAMILY = 10


class HFModelsScraper(BaseScraper):
    name = "hf_models"
    schedule = "0 9 * * *"  # 每天 UTC 09:00

    async def scrape(self, pool: asyncpg.Pool) -> ScrapeResult:
        scraped_at = datetime.now(timezone.utc)
        inserted = 0
        failed: list[str] = []

        async with httpx.AsyncClient(timeout=30.0) as client:
            for family in TRACKED_FAMILIES:
                try:
                    models = await self._fetch_family(client, family)
                except Exception as exc:
                    log.warning("hf_fetch_failed", family=family, error=f"{type(exc).__name__}: {exc}")
                    failed.append(family)
                    continue

                for rank, m in enumerate(models, start=1):
                    model_id = m.get("id") or m.get("modelId") or ""
                    downloads = m.get("downloads") or 0
                    likes = m.get("likes") or 0
                    param_size = _extract_param_size(m.get("tags") or [])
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
                            "huggingface",
                            model_id,
                            family,
                            param_size,
                            downloads,
                            downloads_delta,
                            likes,
                            rank,
                            f"https://huggingface.co/{model_id}",
                        )
                    inserted += 1

        if not failed:
            status: str = "success"
        elif inserted == 0:
            status = "failed"
        else:
            status = "partial"

        return ScrapeResult(
            status=status,  # type: ignore[arg-type]
            rows_inserted=inserted,
            error_message=", ".join(failed) if status == "failed" else None,
            metadata={"failed_families": failed} if failed else None,
        )

    @http_retry
    async def _fetch_family(self, client: httpx.AsyncClient, family: str) -> list[dict]:
        resp = await client.get(
            HF_API,
            params={
                "author": family,
                "sort": "downloads",
                "direction": "-1",
                "limit": LIMIT_PER_FAMILY,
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
                WHERE model_id = $1 AND platform = 'huggingface'
                  AND time <= now() - INTERVAL '6 days'
                ORDER BY time DESC LIMIT 1
                """,
                model_id,
            )
        return (current - prev) if prev is not None else None


def _extract_param_size(tags: list[str]) -> str | None:
    """從 HF tags 萃取參數量，例如 '7B', '70B'。"""
    for tag in tags:
        t = tag.lower()
        if t.endswith("b") and t[:-1].replace(".", "").isdigit():
            return tag.upper()
    return None


if __name__ == "__main__":
    from src.scrapers.runner import cli_main

    cli_main(HFModelsScraper)
