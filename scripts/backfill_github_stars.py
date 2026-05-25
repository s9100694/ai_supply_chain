"""回補 GitHub 追蹤 repos 過去 52 週的每週 star 快照。

執行方式（只需跑一次）：
    docker compose exec tracker python scripts/backfill_github_stars.py

策略：
- 透過 GitHub Stargazers API (Accept: application/vnd.github.v3.star+json)
  從最新頁往回取，取得最近 N 筆 star 事件的時間戳
- 根據時間戳重建每週末的累計 star 數
- 若最早取到的時間戳未涵蓋 52 週前，記 warning（不影響已取到的部分）

安全：已有資料的 repo 直接跳過（不重複插入）。
"""

import asyncio
import math
import sys
from datetime import datetime, timedelta, timezone

import httpx
import structlog

sys.path.insert(0, "/app")

from src.config import get_settings
from src.db import get_pool
from src.logging_config import configure_logging
from src.scrapers.github_trending import TRACKED_REPOS

log = structlog.get_logger()

GH_API = "https://api.github.com"
MAX_PAGES_BACK = 200    # 最多往回取 200 頁 = 20,000 筆 star 事件
N_WEEKS = 52
REQUEST_DELAY = 0.5     # 秒


async def _fetch_repo_info(client: httpx.AsyncClient, repo: str) -> dict:
    resp = await client.get(f"{GH_API}/repos/{repo}")
    resp.raise_for_status()
    return resp.json()


async def _fetch_star_events(
    client: httpx.AsyncClient, repo: str, start_page: int, end_page: int
) -> list[datetime]:
    """回傳 [start_page, end_page] 各頁的 starred_at 時間戳（升冪）。"""
    events: list[datetime] = []
    star_headers = {
        **client.headers,
        "Accept": "application/vnd.github.v3.star+json",
    }
    for page in range(start_page, end_page + 1):
        resp = await client.get(
            f"{GH_API}/repos/{repo}/stargazers",
            params={"page": page, "per_page": 100},
            headers=star_headers,
        )
        if resp.status_code == 422:  # 超出頁數
            break
        resp.raise_for_status()
        for item in resp.json():
            ts = datetime.fromisoformat(item["starred_at"].replace("Z", "+00:00"))
            events.append(ts)
        await asyncio.sleep(REQUEST_DELAY)
    events.sort()
    return events


def _build_weekly_snapshots(
    star_events: list[datetime],
    stars_before_window: int,
    n_weeks: int,
) -> list[tuple[datetime, int]]:
    """
    根據 star 事件時間戳，建立每週末的累計 star 快照。
    回傳 [(week_end_ts, star_count), ...] 共 n_weeks 筆，從舊到新。
    """
    now = datetime.now(timezone.utc)

    # 建立 (timestamp, cumulative_count) 的查找序列
    timeline = [(ts, stars_before_window + i + 1) for i, ts in enumerate(star_events)]

    snapshots = []
    for week in range(n_weeks, 0, -1):
        week_end = now - timedelta(weeks=week)
        week_end = week_end.replace(hour=23, minute=59, second=59, microsecond=0)

        # 找此時間點的累計 star 數（timeline 升冪，取最後一個 ≤ week_end）
        count = stars_before_window
        for ts, cum in timeline:
            if ts <= week_end:
                count = cum
            else:
                break

        snapshots.append((week_end, count))

    return snapshots


async def _backfill_repo(pool, client: httpx.AsyncClient, repo: str, category: str) -> int:
    # 已有資料則跳過
    async with pool.acquire() as conn:
        existing = await conn.fetchval(
            "SELECT COUNT(*) FROM github_repo_metrics WHERE repo_full_name = $1", repo
        )
    if existing >= N_WEEKS:
        log.info("github_backfill_skip", repo=repo, existing_rows=existing)
        return 0

    # 取 repo 基本資訊
    try:
        info = await _fetch_repo_info(client, repo)
    except Exception as exc:
        log.warning("github_info_failed", repo=repo, error=f"{type(exc).__name__}: {exc}")
        return 0

    total_stars: int = info["stargazers_count"]
    if total_stars == 0:
        return 0

    total_pages = math.ceil(total_stars / 100)
    start_page = max(1, total_pages - MAX_PAGES_BACK + 1)
    stars_before_window = (start_page - 1) * 100

    log.info("github_backfill_start", repo=repo, total_stars=total_stars, fetching_pages=f"{start_page}-{total_pages}")

    try:
        events = await _fetch_star_events(client, repo, start_page, total_pages)
    except Exception as exc:
        log.warning("github_star_events_failed", repo=repo, error=f"{type(exc).__name__}: {exc}")
        return 0

    if not events:
        return 0

    # 確認涵蓋範圍
    cutoff = datetime.now(timezone.utc) - timedelta(weeks=N_WEEKS)
    if events[0] > cutoff:
        log.warning(
            "github_partial_history",
            repo=repo,
            earliest_event=events[0].isoformat(),
            needed_from=cutoff.isoformat(),
            hint="增加 MAX_PAGES_BACK 可取更多歷史",
        )

    snapshots = _build_weekly_snapshots(events, stars_before_window, N_WEEKS)

    inserted = 0
    async with pool.acquire() as conn:
        for i, (ts, stars) in enumerate(snapshots):
            delta = (stars - snapshots[i - 1][1]) if i > 0 else None
            await conn.execute(
                """
                INSERT INTO github_repo_metrics
                    (time, repo_full_name, category, stars, forks, open_issues,
                     stars_delta_7d, commits_delta_7d, contributors_delta_30d,
                     latest_release, release_date)
                VALUES ($1,$2,$3,$4,$5,$6,$7,NULL,NULL,NULL,NULL)
                """,
                ts, repo, category,
                stars,
                info.get("forks_count"),
                info.get("open_issues_count"),
                delta,
            )
            inserted += 1

    log.info("github_backfill_done", repo=repo, inserted=inserted)
    return inserted


async def main() -> None:
    configure_logging()
    cfg = get_settings()
    pool = await get_pool()

    headers = {"Accept": "application/vnd.github+json", "X-GitHub-Api-Version": "2022-11-28"}
    if cfg.github_token:
        headers["Authorization"] = f"Bearer {cfg.github_token}"
    else:
        log.warning("github_no_token", hint="無 token 限制 60 req/hr，回補將非常慢")

    total = 0
    async with httpx.AsyncClient(timeout=30.0, headers=headers, follow_redirects=True) as client:
        for category, repos in TRACKED_REPOS.items():
            for repo in repos:
                n = await _backfill_repo(pool, client, repo, category)
                total += n

    await pool.close()
    log.info("github_backfill_complete", total_inserted=total)


if __name__ == "__main__":
    asyncio.run(main())
