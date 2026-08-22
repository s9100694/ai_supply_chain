"""從 SEC EDGAR XBRL API 回補 2020 Q1 ~ 今的雲廠商季度 Capex。

執行方式（只需跑一次）：
    docker compose exec tracker python scripts/backfill_capex.py

資料源：https://data.sec.gov/api/xbrl/companyfacts/CIK{CIK}.json
  - 免認證、無 Cloudflare、直接來自 SEC 官方申報
  - 單位：USD（原始值），轉換為十億 USD 存入 DB

各公司 Capex XBRL key 不同：
  - Microsoft/Google/Meta：PaymentsToAcquirePropertyPlantAndEquipment
  - Amazon/NVIDIA：PaymentsToAcquireProductiveAssets

NVIDIA 自 2020-07 起停用 PaymentsToAcquirePropertyPlantAndEquipment，
改申報 PaymentsToAcquireProductiveAssets；沿用舊 key 會導致資料靜默斷更
（原本只抽得到 1 季）。日後若其他公司資料停止更新，應優先懷疑 key 變更。

NVIDIA 財年於 1 月底結束，季度起訖不對齊日曆季，
_extract_single_quarters 只能抽出部分季度（目前 8 季），屬已知限制。

Google/Meta 多以 YTD 累計值申報，本腳本以倒推方式得出單季值。

ON CONFLICT DO NOTHING：重複執行不會覆蓋已有資料。
ai_capex_pct 留 NULL——財報揭露後人工補。
"""

import asyncio
import sys
from datetime import datetime

import httpx
import structlog

sys.path.insert(0, "/app")

from src.db import get_pool
from src.logging_config import configure_logging

log = structlog.get_logger()

COMPANIES: dict[str, dict] = {
    "microsoft": {"cik": "CIK0000789019", "key": "PaymentsToAcquirePropertyPlantAndEquipment"},
    "google":    {"cik": "CIK0001652044", "key": "PaymentsToAcquirePropertyPlantAndEquipment"},
    "meta":      {"cik": "CIK0001326801", "key": "PaymentsToAcquirePropertyPlantAndEquipment"},
    "amazon":    {"cik": "CIK0001018724", "key": "PaymentsToAcquireProductiveAssets"},
    "nvidia":    {"cik": "CIK0001045810", "key": "PaymentsToAcquireProductiveAssets"},
}

EDGAR_URL = "https://data.sec.gov/api/xbrl/companyfacts/{cik}.json"
REQUEST_INTERVAL = 0.15
START_YEAR = 2020

_HEADERS = {
    "User-Agent": "token-economy-tracker research@token-tracker.local",
    "Accept": "application/json",
}


def _compute_pct(current: float, previous: float | None) -> float | None:
    if previous is None or previous == 0:
        return None
    return round((current - previous) / previous * 100, 4)


def _extract_single_quarters(facts_usd: list[dict]) -> list[dict]:
    """
    從 EDGAR USD 資料抽出 2020+ 的每季 Capex（十億 USD）。

    策略：
    1. 有 frame='CY????Q?' 的直接用（最可靠）
    2. 無 frame 但 start/end 差 ~90 天且從 1/4/7/10 月開始 → 視為單季
    3. 有 frame='CY????' 的年度值 + 有前三季 YTD → 倒推 Q4
    4. 其餘 YTD（Jan 1 ~ Jun/Sep）倒推 Q2、Q3
    """
    # Pass 1: 收集 framed 單季 & 可直接識別的單季
    by_qtr: dict[tuple[int, int], float] = {}   # (year, q) → capex_b
    ytd: dict[tuple[int, int], float] = {}       # (year, end_month) → ytd_b

    for e in facts_usd:
        end = e.get("end", "")
        start = e.get("start", "")
        val = e.get("val") or 0
        frame = e.get("frame", "")
        if not end or not val:
            continue
        end_y = int(end[:4])
        if end_y < START_YEAR:
            continue

        # Case A: explicit frame CY????Q?
        if len(frame) == 8 and frame[:2] == "CY" and frame[6] == "Q":
            year, q = int(frame[2:6]), int(frame[7])
            by_qtr[(year, q)] = round(val / 1e9, 2)
            continue

        if not start:
            continue

        start_d = datetime.strptime(start, "%Y-%m-%d")
        end_d = datetime.strptime(end, "%Y-%m-%d")
        days = (end_d - start_d).days

        # Case B: ~90-day window starting on quarter boundary (no frame)
        if 75 <= days <= 105 and start_d.month in (1, 4, 7, 10):
            q = (end_d.month - 1) // 3 + 1
            key = (end_d.year, q)
            if key not in by_qtr:
                by_qtr[key] = round(val / 1e9, 2)
            continue

        # Case C: YTD entries starting Jan 1
        if start_d.month == 1 and start_d.day == 1 and end_d.month in (3, 6, 9, 12):
            ytd[(end_d.year, end_d.month)] = round(val / 1e9, 2)

    # Pass 2: 從 YTD 倒推缺漏的單季
    years = {y for y, _ in list(by_qtr.keys()) + list(ytd.keys())}
    for year in years:
        q1  = by_qtr.get((year, 1))  or ytd.get((year, 3))
        h1  = ytd.get((year, 6))
        ytd9 = ytd.get((year, 9))
        fy  = ytd.get((year, 12))

        if q1 is not None and (year, 1) not in by_qtr:
            by_qtr[(year, 1)] = q1
        if h1 is not None and q1 is not None and (year, 2) not in by_qtr:
            by_qtr[(year, 2)] = round(h1 - q1, 2)
        if ytd9 is not None and h1 is not None and (year, 3) not in by_qtr:
            by_qtr[(year, 3)] = round(ytd9 - h1, 2)
        if fy is not None and ytd9 is not None and (year, 4) not in by_qtr:
            by_qtr[(year, 4)] = round(fy - ytd9, 2)

    return sorted(
        [{"quarter": f"Q{q}_{year}", "capex_b": v}
         for (year, q), v in by_qtr.items()],
        key=lambda x: x["quarter"],
    )


async def _process_company(pool, client: httpx.AsyncClient, company: str, cik: str, capex_key: str) -> int:
    log.info("capex_fetch_start", company=company)
    resp = await client.get(EDGAR_URL.format(cik=cik), headers=_HEADERS)
    resp.raise_for_status()

    gaap = resp.json().get("facts", {}).get("us-gaap", {})
    facts_usd = gaap.get(capex_key, {}).get("units", {}).get("USD", [])
    if not facts_usd:
        log.warning("capex_no_key", company=company, key=capex_key)
        return 0

    records = _extract_single_quarters(facts_usd)
    if not records:
        log.warning("capex_no_quarters", company=company)
        return 0

    quarter_capex: dict[str, float] = {}
    inserted = 0

    async with pool.acquire() as conn:
        for i, r in enumerate(records):
            quarter, capex_b = r["quarter"], r["capex_b"]
            prev = records[i - 1]["capex_b"] if i > 0 else None
            capex_qoq = _compute_pct(capex_b, prev)

            q_num, year = int(quarter[1]), int(quarter[3:])
            capex_yoy = _compute_pct(capex_b, quarter_capex.get(f"Q{q_num}_{year - 1}"))
            quarter_capex[quarter] = capex_b

            result = await conn.execute(
                """
                INSERT INTO historical_capex
                    (company, quarter, capex_usd_b, capex_qoq, capex_yoy, ai_capex_pct, source)
                VALUES ($1,$2,$3,$4,$5,NULL,'sec_edgar')
                ON CONFLICT (company, quarter) DO NOTHING
                """,
                company, quarter, capex_b, capex_qoq, capex_yoy,
            )
            if result.endswith(" 1"):
                inserted += 1

    log.info("capex_company_done", company=company, inserted=inserted, total=len(records))
    return inserted


async def main() -> None:
    configure_logging()
    pool = await get_pool()

    total = 0
    async with httpx.AsyncClient(timeout=30.0, follow_redirects=True) as client:
        for i, (company, cfg) in enumerate(COMPANIES.items()):
            if i > 0:
                await asyncio.sleep(REQUEST_INTERVAL)
            try:
                total += await _process_company(pool, client, company, cfg["cik"], cfg["key"])
            except Exception as exc:
                log.error("capex_company_failed", company=company, error=f"{type(exc).__name__}: {exc}")

    await pool.close()
    log.info("capex_backfill_complete", total_inserted=total)


if __name__ == "__main__":
    asyncio.run(main())
