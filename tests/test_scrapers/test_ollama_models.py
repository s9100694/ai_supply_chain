"""ollama_models 爬蟲測試：scrape() 寫入欄位對應、邊界情況、downloads_delta。不連網、不連資料庫。"""

import json
import re
from contextlib import asynccontextmanager
from datetime import datetime
from pathlib import Path

import pytest

from src.scrapers.ollama_models import TOP_N, OllamaModelsScraper

FIXTURE = Path(__file__).parent.parent / "fixtures" / "hf_gguf_models.json"


# ── 假連線池 ──────────────────────────────────────────────────────

class FakeConn:
    def __init__(self, prev_downloads=None):
        self.calls: list[tuple[str, tuple]] = []
        self.prev_downloads = prev_downloads or {}
        self.queried_ids: list[str] = []

    async def execute(self, query, *args):
        self.calls.append((query, args))

    async def fetchval(self, query, *args):
        model_id = args[0]
        self.queried_ids.append(model_id)
        return self.prev_downloads.get(model_id)


class FakePool:
    def __init__(self, prev_downloads=None):
        self.conn = FakeConn(prev_downloads)

    @asynccontextmanager
    async def acquire(self):
        yield self.conn


def _insert_columns(sql: str) -> list[str]:
    m = re.search(
        r"INSERT\s+INTO\s+oss_model_traction\s*\((.*?)\)\s*VALUES",
        sql,
        re.DOTALL | re.IGNORECASE,
    )
    assert m, "找不到 INSERT INTO oss_model_traction (...) VALUES"
    return [c.strip() for c in m.group(1).split(",")]


def _rows(pool) -> list[dict]:
    return [dict(zip(_insert_columns(q), args)) for q, args in pool.conn.calls]


def _stub_fetch(monkeypatch, models=None, exc=None):
    async def fake(self, client):
        if exc:
            raise exc
        return models

    monkeypatch.setattr(OllamaModelsScraper, "_fetch_gguf_models", fake)


async def _run(monkeypatch, models=None, exc=None, prev=None):
    _stub_fetch(monkeypatch, models, exc)
    pool = FakePool(prev)
    result = await OllamaModelsScraper().scrape(pool)
    return result, pool


@pytest.fixture
def fixture_models():
    return json.loads(FIXTURE.read_text(encoding="utf-8"))


# ── 欄位對應 ──────────────────────────────────────────────────────

async def test_scrape_result_and_row_count(monkeypatch, fixture_models):
    result, pool = await _run(monkeypatch, fixture_models)
    assert result.status == "success"
    assert result.rows_inserted == len(fixture_models)
    assert len(pool.conn.calls) == len(fixture_models)


async def test_scrape_maps_values_to_columns(monkeypatch, fixture_models):
    _, pool = await _run(monkeypatch, fixture_models, prev={"Qwen/Qwen3-14B": 12000000})
    rows = _rows(pool)
    for rank, (m, row) in enumerate(zip(fixture_models, rows), start=1):
        assert row["platform"] == "gguf"
        assert row["model_id"] == m["id"]
        assert row["param_size"] is None
        assert row["downloads"] == m["downloads"]
        assert row["likes"] == m["likes"]
        assert row["trending_rank"] == rank
        assert row["source_url"] == f"https://huggingface.co/{m['id']}"
    qwen = next(r for r in rows if r["model_id"] == "Qwen/Qwen3-14B")
    assert qwen["downloads_delta"] == 12084954 - 12000000
    others = [r for r in rows if r is not qwen]
    assert all(r["downloads_delta"] is None for r in others)


async def test_scrape_shares_one_tz_aware_timestamp(monkeypatch, fixture_models):
    _, pool = await _run(monkeypatch, fixture_models)
    times = {r["time"] for r in _rows(pool)}
    assert len(times) == 1
    t = times.pop()
    assert isinstance(t, datetime)
    assert t.tzinfo is not None


# ── 排名與截斷 ────────────────────────────────────────────────────

async def test_truncates_to_top_n_with_consecutive_ranks(monkeypatch):
    models = [{"id": f"org/m{i}", "downloads": 100, "likes": 1} for i in range(TOP_N + 5)]
    result, pool = await _run(monkeypatch, models)
    assert result.rows_inserted == TOP_N
    rows = _rows(pool)
    assert [r["trending_rank"] for r in rows] == list(range(1, TOP_N + 1))
    assert [r["model_id"] for r in rows] == [m["id"] for m in models[:TOP_N]]


# ── 缺欄位 ────────────────────────────────────────────────────────

async def test_missing_fields_get_defaults(monkeypatch):
    result, pool = await _run(monkeypatch, [{}])
    assert result.status == "success"
    row = _rows(pool)[0]
    assert row["model_id"] == ""
    assert row["downloads"] == 0
    assert row["likes"] == 0
    assert row["downloads_delta"] is None


# ── model_family（characterization test） ─────────────────────────
# 注意：以下是「目前的行為」，不代表正確。見 issue #4「已知問題」第 1、2 點：
# 有斜線時取到的是上傳者帳號而非模型家族，且只有斜線分支轉小寫。

@pytest.mark.parametrize(
    ("model_id", "family"),
    [
        ("openai-community/gpt2", "openai-community"),
        ("Qwen/Qwen3-14B", "qwen"),
        ("Llama-3-8B", "Llama"),
    ],
)
async def test_model_family_current_behavior(monkeypatch, model_id, family):
    _, pool = await _run(monkeypatch, [{"id": model_id, "downloads": 1, "likes": 1}])
    assert _rows(pool)[0]["model_family"] == family


# ── 失敗路徑 ──────────────────────────────────────────────────────

async def test_fetch_exception_returns_failed(monkeypatch):
    result, pool = await _run(monkeypatch, exc=RuntimeError("boom"))
    assert result.status == "failed"
    assert result.rows_inserted == 0
    assert result.error_message == "RuntimeError: boom"
    assert pool.conn.calls == []


async def test_empty_list_returns_failed(monkeypatch):
    result, pool = await _run(monkeypatch, [])
    assert result.status == "failed"
    assert result.rows_inserted == 0
    assert result.error_message == "no models returned"
    assert pool.conn.calls == []


# ── downloads_delta ───────────────────────────────────────────────

async def test_zero_downloads_gives_none_and_skips_db_lookup(monkeypatch):
    _, pool = await _run(monkeypatch, [{"id": "a/b", "downloads": 0, "likes": 1}], prev={"a/b": 50})
    assert _rows(pool)[0]["downloads_delta"] is None
    assert pool.conn.queried_ids == []


async def test_no_previous_value_gives_none(monkeypatch):
    _, pool = await _run(monkeypatch, [{"id": "a/b", "downloads": 10, "likes": 1}])
    assert pool.conn.queried_ids == ["a/b"]
    assert _rows(pool)[0]["downloads_delta"] is None


async def test_previous_value_gives_difference(monkeypatch):
    _, pool = await _run(
        monkeypatch, [{"id": "a/b", "downloads": 130, "likes": 1}], prev={"a/b": 100}
    )
    assert _rows(pool)[0]["downloads_delta"] == 30
