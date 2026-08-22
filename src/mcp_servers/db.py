"""MCP 插座專用的同步連線。

專案主體用 asyncpg（爬蟲要並行抓），但 MCP server 是同步介面，
為它多開一條 sqlalchemy 連線比把整個 server 改寫成 async 簡單得多。

**唯讀。** 插座不提供任何寫入能力。
"""

from __future__ import annotations

import os
from functools import lru_cache

from sqlalchemy import create_engine
from sqlalchemy.engine import Engine


@lru_cache(maxsize=1)
def token_tracker() -> Engine:
    """token_tracker 庫（唯讀）。

    優先讀 DATABASE_URL（compose 注入的那個）；本機直接跑時 host 要改成
    localhost:5441 —— 容器內的 `db:5432` 從主機連不到。
    """
    url = os.getenv("ASC_DATABASE_URL") or os.getenv("DATABASE_URL")
    if not url:
        host = os.getenv("ASC_HOST", "localhost")
        port = os.getenv("ASC_PORT", "5441")
        user = os.getenv("ASC_USER", "tracker")
        password = os.getenv("ASC_PASSWORD", "localdev")
        name = os.getenv("ASC_NAME", "token_tracker")
        url = f"postgresql://{user}:{password}@{host}:{port}/{name}"
    return create_engine(url, pool_pre_ping=True,
                         connect_args={"options": "-c default_transaction_read_only=on"})
