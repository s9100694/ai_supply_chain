"""GitHub AI Infra repos 活躍度爬蟲（資料源 3）。

API: GitHub REST v3 — /repos/{owner}/{repo}, /commits, /releases/latest
需要 GITHUB_TOKEN（避免 60 req/hr 限制，有 token 後 5000 req/hr）。

為什麼重要：星星/commit 速度反映開發者生態熱度，領先 6-18 月。
"""

from datetime import datetime, timedelta, timezone

import asyncpg
import httpx
import structlog

from src.config import get_settings
from src.models import ScrapeResult
from src.scrapers.base import BaseScraper
from src.utils.retry import http_retry

log = structlog.get_logger()

TRACKED_REPOS: dict[str, list[str]] = {
    "inference": [
        "vllm-project/vllm",
        "ggml-org/llama.cpp",
        "ollama/ollama",
        "huggingface/text-generation-inference",
    ],
    "framework": [
        "langchain-ai/langchain",
        "run-llama/llama_index",
        "microsoft/semantic-kernel",
    ],
    "agent": [
        "microsoft/autogen",
        "crewAIInc/crewAI",
        "langchain-ai/langgraph",
        "browser-use/browser-use",
    ],
    "training": [
        "huggingface/transformers",
        "pytorch/pytorch",
        "microsoft/DeepSpeed",
    ],
    "tools": [
        "continuedev/continue",
        "BerriAI/litellm",
        "openai/openai-python",
        "anthropics/anthropic-sdk-python",
    ],
}

GH_API = "https://api.github.com"


class GitHubTrendingScraper(BaseScraper):
    name = "github_trending"
    schedule = "0 10 * * *"  # 每天 UTC 10:00

    async def scrape(self, pool: asyncpg.Pool) -> ScrapeResult:
        scraped_at = datetime.now(timezone.utc)
        inserted = 0
        failed: list[str] = []

        cfg = get_settings()
        headers = {"Accept": "application/vnd.github+json", "X-GitHub-Api-Version": "2022-11-28"}
        if cfg.github_token:
            headers["Authorization"] = f"Bearer {cfg.github_token}"
        else:
            log.warning("github_no_token", msg="no GITHUB_TOKEN — rate limit 60 req/hr")

        async with httpx.AsyncClient(timeout=20.0, headers=headers) as client:
            for category, repos in TRACKED_REPOS.items():
                for repo in repos:
                    try:
                        row = await self._fetch_repo(client, pool, repo, category, scraped_at)
                    except Exception as exc:
                        log.warning("github_fetch_failed", repo=repo, error=f"{type(exc).__name__}: {exc}")
                        failed.append(repo)
                        continue

                    async with pool.acquire() as conn:
                        await conn.execute(
                            """
                            INSERT INTO github_repo_metrics
                                (time, repo_full_name, category, stars, forks,
                                 open_issues, stars_delta_7d, commits_delta_7d,
                                 contributors_delta_30d, latest_release, release_date)
                            VALUES ($1,$2,$3,$4,$5,$6,$7,$8,$9,$10,$11)
                            """,
                            scraped_at,
                            repo,
                            category,
                            row["stars"],
                            row["forks"],
                            row["open_issues"],
                            row["stars_delta_7d"],
                            row["commits_delta_7d"],
                            row["contributors_delta_30d"],
                            row["latest_release"],
                            row["release_date"],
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
            metadata={"failed_repos": failed} if failed else None,
        )

    async def _fetch_repo(
        self,
        client: httpx.AsyncClient,
        pool: asyncpg.Pool,
        repo: str,
        category: str,
        scraped_at: datetime,
    ) -> dict:
        info = await self._get_repo_info(client, repo)
        commits_7d = await self._count_commits(client, repo, scraped_at)
        release_name, release_date = await self._get_latest_release(client, repo)
        stars_delta = await self._calc_stars_delta(pool, repo, info["stargazers_count"])
        contributors_delta = await self._calc_contributors_delta(pool, repo)

        return {
            "stars": info["stargazers_count"],
            "forks": info["forks_count"],
            "open_issues": info["open_issues_count"],
            "stars_delta_7d": stars_delta,
            "commits_delta_7d": commits_7d,
            "contributors_delta_30d": contributors_delta,
            "latest_release": release_name,
            "release_date": release_date,
        }

    @http_retry
    async def _get_repo_info(self, client: httpx.AsyncClient, repo: str) -> dict:
        resp = await client.get(f"{GH_API}/repos/{repo}")
        resp.raise_for_status()
        return resp.json()

    @http_retry
    async def _count_commits(
        self, client: httpx.AsyncClient, repo: str, since: datetime
    ) -> int:
        since_str = (since - timedelta(days=7)).strftime("%Y-%m-%dT%H:%M:%SZ")
        # 只要第 1 頁 100 筆；大 repo 7 天通常 < 100，夠用
        resp = await client.get(
            f"{GH_API}/repos/{repo}/commits",
            params={"since": since_str, "per_page": 100},
        )
        if resp.status_code == 409:  # empty repo
            return 0
        resp.raise_for_status()
        return len(resp.json())

    @http_retry
    async def _get_latest_release(
        self, client: httpx.AsyncClient, repo: str
    ) -> tuple[str | None, datetime | None]:
        resp = await client.get(f"{GH_API}/repos/{repo}/releases/latest")
        if resp.status_code == 404:
            return None, None
        resp.raise_for_status()
        data = resp.json()
        tag = data.get("tag_name")
        pub = data.get("published_at")
        release_date = datetime.fromisoformat(pub.replace("Z", "+00:00")).date() if pub else None
        return tag, release_date

    async def _calc_stars_delta(
        self, pool: asyncpg.Pool, repo: str, current: int
    ) -> int | None:
        async with pool.acquire() as conn:
            prev = await conn.fetchval(
                """
                SELECT stars FROM github_repo_metrics
                WHERE repo_full_name = $1
                  AND time <= now() - INTERVAL '6 days'
                ORDER BY time DESC LIMIT 1
                """,
                repo,
            )
        return (current - prev) if prev is not None else None

    async def _calc_contributors_delta(
        self, pool: asyncpg.Pool, repo: str
    ) -> int | None:
        # GitHub Contributors API 需要分頁計算（成本高），Phase 2 再補
        return None


if __name__ == "__main__":
    from src.scrapers.runner import cli_main

    cli_main(GitHubTrendingScraper)
