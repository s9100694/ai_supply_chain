"""API 定價爬蟲測試：定價快照合理性 + scrape() 寫入欄位對應。不連網、不連資料庫。"""

import re
from collections import Counter
from contextlib import asynccontextmanager
from datetime import datetime

import pytest

from src.scrapers.api_pricing import KNOWN_PRICING, APIPricingScraper

FIELDS = (
    "provider", "model_name", "model_tier",
    "input_price_per_m", "output_price_per_m",
    "cache_input_price", "batch_input_price", "batch_output_price",
    "source_url",
)
PRICE_FIELDS = FIELDS[3:8]
VALID_TIERS = {"flagship", "efficient", "reasoning"}


def _id(row):
    return f"{row[0]}/{row[1]}"


def _as_dict(row):
    return dict(zip(FIELDS, row))


per_row = pytest.mark.parametrize("row", KNOWN_PRICING, ids=[_id(r) for r in KNOWN_PRICING])


# ── 定價快照合理性 ────────────────────────────────────────────────

@per_row
def test_row_has_nine_fields(row):
    assert len(row) == len(FIELDS)


@per_row
def test_prices_are_positive_numbers_or_none(row):
    for field, value in zip(FIELDS[3:8], row[3:8]):
        if value is None:
            continue
        assert isinstance(value, (int, float)) and not isinstance(value, bool), field
        assert value > 0, field


@per_row
def test_input_and_output_price_required(row):
    d = _as_dict(row)
    assert d["input_price_per_m"] is not None
    assert d["output_price_per_m"] is not None


@per_row
def test_model_tier_is_valid(row):
    assert row[2] in VALID_TIERS


@per_row
def test_source_url_is_https(row):
    assert isinstance(row[8], str) and row[8].startswith("https://")


def test_no_duplicate_model_per_provider():
    counts = Counter((r[0], r[1]) for r in KNOWN_PRICING)
    assert [k for k, n in counts.items() if n > 1] == []


@per_row
def test_output_not_lower_than_input(row):
    d = _as_dict(row)
    assert d["output_price_per_m"] >= d["input_price_per_m"]


@per_row
def test_cache_input_lower_than_input(row):
    d = _as_dict(row)
    if d["cache_input_price"] is not None:
        assert d["cache_input_price"] < d["input_price_per_m"]


@per_row
def test_batch_prices_lower_than_standard(row):
    d = _as_dict(row)
    if d["batch_input_price"] is not None:
        assert d["batch_input_price"] < d["input_price_per_m"]
    if d["batch_output_price"] is not None:
        assert d["batch_output_price"] < d["output_price_per_m"]


# ── 寫入行為（假連線池） ──────────────────────────────────────────

class FakeConn:
    def __init__(self):
        self.calls: list[tuple[str, tuple]] = []

    async def execute(self, query, *args):
        self.calls.append((query, args))


class FakePool:
    def __init__(self):
        self.conn = FakeConn()

    @asynccontextmanager
    async def acquire(self):
        yield self.conn


def _insert_columns(sql: str) -> list[str]:
    m = re.search(r"INSERT\s+INTO\s+api_pricing\s*\((.*?)\)\s*VALUES", sql, re.S | re.I)
    assert m, "找不到 INSERT INTO api_pricing (...) VALUES"
    return [c.strip() for c in m.group(1).split(",")]


@pytest.fixture
async def scrape_run():
    pool = FakePool()
    result = await APIPricingScraper().scrape(pool)
    return result, pool.conn.calls


async def test_scrape_result(scrape_run):
    result, _ = scrape_run
    assert result.status == "success"
    assert result.rows_inserted == len(KNOWN_PRICING)


async def test_scrape_executes_once_per_row(scrape_run):
    _, calls = scrape_run
    assert len(calls) == len(KNOWN_PRICING)


async def test_scrape_maps_values_to_columns(scrape_run):
    _, calls = scrape_run
    for row, (sql, args) in zip(KNOWN_PRICING, calls):
        columns = _insert_columns(sql)
        assert len(columns) == len(args), _id(row)
        written = dict(zip(columns, args))
        written.pop("time")
        assert written == _as_dict(row), _id(row)


async def test_scrape_shares_one_tz_aware_timestamp(scrape_run):
    _, calls = scrape_run
    stamps = {dict(zip(_insert_columns(sql), args))["time"] for sql, args in calls}
    assert len(stamps) == 1
    (stamp,) = stamps
    assert isinstance(stamp, datetime) and stamp.tzinfo is not None
