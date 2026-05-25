"""PyPI AI 套件下載量爬蟲（資料源 7）。

API: https://pypistats.org/api/packages/{pkg}/recent
回應格式: {"data": {"last_day": N, "last_week": N, "last_month": N}, ...}

為什麼重要：開發者裝 AI SDK 是 token 消耗最領先的指標（lead time 6-12 月）。
"""

import asyncio
from datetime import datetime, timezone

import asyncpg
import httpx
import structlog

from src.models import ScrapeResult
from src.scrapers.base import BaseScraper
from src.utils.retry import http_retry

log = structlog.get_logger()

# 追蹤的套件清單（依規格 doc / TODO：每 1-2 月人工檢視更新）
TRACKED_PACKAGES: dict[str, list[str]] = {
    # API 客戶端 — 直接反映「多少開發者在接 AI API」
    "api_client": [
        "openai",
        "anthropic",
        "google-generativeai",
        "mistralai",
        "cohere",
        "together",
    ],
    # AI 框架 — 反映「多少人在建 AI 應用」
    "framework": [
        "langchain",
        "langchain-core",
        "llama-index",
        "haystack-ai",
        "dspy-ai",
    ],
    # 推論/模型載入 — 反映「多少人在自建推論」
    "inference": [
        "transformers",
        "vllm",
        "torch",
        "onnxruntime",
    ],
    # Agent 框架 — 反映「agent 時代多近」
    "agent": [
        "langgraph",
        "crewai",
        "autogen",
        "mcp",
        "browser-use",
    ],
    # Embedding / RAG — 反映「企業 AI 應用深度」
    "embedding": [
        "chromadb",
        "pinecone-client",
        "weaviate-client",
        "sentence-transformers",
    ],
}

PYPISTATS_URL = "https://pypistats.org/api/packages/{pkg}/recent"
REQUEST_INTERVAL_SEC = 1.0  # 規格約束：pypistats 每請求間隔 >= 1 秒


class PyPIDownloadsScraper(BaseScraper):
    name = "pypi_downloads"
    schedule = "0 11 * * *"  # 每天 UTC 11:00

    async def scrape(self, pool: asyncpg.Pool) -> ScrapeResult:
        scraped_at = datetime.now(timezone.utc)
        inserted = 0
        failed: list[str] = []

        async with httpx.AsyncClient(timeout=20.0) as client:
            for category, packages in TRACKED_PACKAGES.items():
                for pkg in packages:
                    try:
                        data = await self._fetch(client, pkg)
                    except Exception as exc:
                        log.warning(
                            "pypi_fetch_failed",
                            package=pkg,
                            error=f"{type(exc).__name__}: {exc}",
                        )
                        failed.append(pkg)
                        await asyncio.sleep(REQUEST_INTERVAL_SEC)
                        continue

                    wow_pct = await self._calc_wow(
                        pool, pkg, data.get("last_week", 0) or 0
                    )

                    async with pool.acquire() as conn:
                        await conn.execute(
                            """
                            INSERT INTO pypi_downloads
                                (time, package_name, category,
                                 downloads_last_day, downloads_last_week,
                                 downloads_last_month, week_over_week_pct)
                            VALUES ($1, $2, $3, $4, $5, $6, $7)
                            """,
                            scraped_at,
                            pkg,
                            category,
                            data.get("last_day"),
                            data.get("last_week"),
                            data.get("last_month"),
                            wow_pct,
                        )
                    inserted += 1
                    await asyncio.sleep(REQUEST_INTERVAL_SEC)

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
            metadata={"failed_packages": failed} if failed else None,
        )

    @http_retry
    async def _fetch(self, client: httpx.AsyncClient, package: str) -> dict:
        url = PYPISTATS_URL.format(pkg=package)
        resp = await client.get(url)
        resp.raise_for_status()
        body = resp.json()
        # pypistats: {"data": {"last_day": N, "last_week": N, "last_month": N}, ...}
        data = body.get("data") or {}
        if not isinstance(data, dict):
            raise ValueError(f"unexpected pypistats response for {package}: {body!r}")
        return data

    async def _calc_wow(
        self, pool: asyncpg.Pool, pkg: str, current_week: int
    ) -> float | None:
        """查 ≥ 6 天前的最近一筆 downloads_last_week，計算 WoW 變化率（百分比）。

        首次跑（無歷史）回傳 None；前值為 0 也回傳 None 避免除以零。
        """
        if not current_week:
            return None
        async with pool.acquire() as conn:
            prev = await conn.fetchval(
                """
                SELECT downloads_last_week
                FROM pypi_downloads
                WHERE package_name = $1
                  AND time <= now() - INTERVAL '6 days'
                ORDER BY time DESC
                LIMIT 1
                """,
                pkg,
            )
        if not prev:
            return None
        return round((current_week - prev) / prev * 100, 2)


# ──────────────────────────────────────────────────────────────────
# 獨立執行入口：M3 驗證 / M5 之前的手動測試
# ──────────────────────────────────────────────────────────────────
async def _run_standalone() -> ScrapeResult:
    from src.db import get_pool
    from src.logging_config import configure_logging

    configure_logging()
    pool = await get_pool()
    try:
        return await PyPIDownloadsScraper().run(pool)
    finally:
        await pool.close()


if __name__ == "__main__":
    asyncio.run(_run_standalone())
