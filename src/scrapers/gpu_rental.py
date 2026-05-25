"""GPU 租用價格爬蟲（資料源 7b）。

資料源：
  - vast.ai 公開 bundles API（不需登入）
  - RunPod 公開 GraphQL API（不需登入）

為什麼重要：GPU 租用價格是算力供需即時指標，反映 Blackwell/H100 稀缺程度。
"""

from datetime import datetime, timezone

import asyncpg
import httpx
import structlog

from src.models import ScrapeResult
from src.scrapers.base import BaseScraper
from src.utils.retry import http_retry

log = structlog.get_logger()

VASTAI_URL = "https://console.vast.ai/api/v0/bundles/"
RUNPOD_URL = "https://api.runpod.io/graphql"
RUNPOD_QUERY = "{gpuTypes{id displayName memoryInGb securePrice communityPrice}}"

# 只追蹤這些 GPU 型號（正規化後的名稱）
TARGET_GPUS = {
    "H100": ["H100", "H100 SXM", "H100 PCIe", "H100_SXM", "H100_PCIE"],
    "A100": ["A100", "A100 SXM", "A100 PCIe", "A100_SXM", "A100_PCIE"],
    "H200": ["H200"],
    "B200": ["B200"],
    "A6000": ["RTX 6000", "A6000"],
    "L40S":  ["L40S", "L40"],
    "4090":  ["RTX 4090", "4090"],
}

# 反向查：顯示名 → 正規 key
_GPU_NORM: dict[str, str] = {
    alias.lower(): key
    for key, aliases in TARGET_GPUS.items()
    for alias in aliases
}


def _normalize_gpu(raw: str) -> str | None:
    raw_lower = raw.lower()
    for alias, key in _GPU_NORM.items():
        if alias in raw_lower:
            return key
    return None


class GpuRentalScraper(BaseScraper):
    name = "gpu_rental"
    schedule = "0 12 * * *"  # 每天 UTC 12:00

    async def scrape(self, pool: asyncpg.Pool) -> ScrapeResult:
        scraped_at = datetime.now(timezone.utc)
        inserted = 0
        failed: list[str] = []

        async with httpx.AsyncClient(timeout=30.0) as client:
            # --- vast.ai ---
            try:
                rows = await self._fetch_vastai(client, scraped_at)
                for row in rows:
                    await self._insert(pool, row)
                    inserted += 1
            except Exception as exc:
                log.warning("gpu_vastai_failed", error=f"{type(exc).__name__}: {exc}")
                failed.append("vastai")

            # --- RunPod ---
            try:
                rows = await self._fetch_runpod(client, scraped_at)
                for row in rows:
                    await self._insert(pool, row)
                    inserted += 1
            except Exception as exc:
                log.warning("gpu_runpod_failed", error=f"{type(exc).__name__}: {exc}")
                failed.append("runpod")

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
            metadata={"failed_sources": failed} if failed else None,
        )

    @http_retry
    async def _fetch_vastai(self, client: httpx.AsyncClient, scraped_at: datetime) -> list[dict]:
        resp = await client.get(
            VASTAI_URL,
            params={"q": '{"rentable":{"eq":true},"order":[["dph_total","asc"]]}'},
        )
        resp.raise_for_status()
        body = resp.json()
        offers = body.get("offers") or []

        seen: dict[str, float] = {}  # gpu_model → min price
        for o in offers:
            raw_gpu = o.get("gpu_name") or ""
            gpu_key = _normalize_gpu(raw_gpu)
            if not gpu_key:
                continue
            price = float(o.get("dph_total") or 0)
            if gpu_key not in seen or price < seen[gpu_key]:
                seen[gpu_key] = price

        rows = []
        for gpu_model, price in seen.items():
            rows.append({
                "time": scraped_at,
                "platform": "vastai",
                "gpu_model": gpu_model,
                "price_per_hour": price,
                "availability": "available",
                "min_rental_hrs": None,
                "source_url": "https://cloud.vast.ai/",
            })
        return rows

    @http_retry
    async def _fetch_runpod(self, client: httpx.AsyncClient, scraped_at: datetime) -> list[dict]:
        resp = await client.post(RUNPOD_URL, json={"query": RUNPOD_QUERY})
        resp.raise_for_status()
        gpu_types = resp.json().get("data", {}).get("gpuTypes") or []

        rows = []
        for g in gpu_types:
            raw_gpu = g.get("displayName") or g.get("id") or ""
            gpu_key = _normalize_gpu(raw_gpu)
            if not gpu_key:
                continue

            # securePrice = 保障型（較貴），communityPrice = 社群型（較便宜）
            price = g.get("communityPrice") or g.get("securePrice")

            rows.append({
                "time": scraped_at,
                "platform": "runpod",
                "gpu_model": gpu_key,
                "price_per_hour": float(price) if price is not None else None,
                "availability": "available",
                "min_rental_hrs": None,
                "source_url": "https://www.runpod.io/gpu-instance/pricing",
            })
        return rows

    async def _insert(self, pool: asyncpg.Pool, row: dict) -> None:
        async with pool.acquire() as conn:
            await conn.execute(
                """
                INSERT INTO gpu_rental_pricing
                    (time, platform, gpu_model, price_per_hour,
                     availability, min_rental_hrs, source_url)
                VALUES ($1,$2,$3,$4,$5,$6,$7)
                """,
                row["time"],
                row["platform"],
                row["gpu_model"],
                row["price_per_hour"],
                row["availability"],
                row["min_rental_hrs"],
                row["source_url"],
            )


if __name__ == "__main__":
    from src.scrapers.runner import cli_main

    cli_main(GpuRentalScraper)
