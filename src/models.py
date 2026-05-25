"""共用 Pydantic data models。"""

from typing import Literal

from pydantic import BaseModel, Field


class ScrapeResult(BaseModel):
    """爬蟲執行結果摘要，由 BaseScraper.run() 寫入 scraper_runs 表。"""

    status: Literal["success", "failed", "partial"] = "success"
    rows_inserted: int = 0
    error_message: str | None = None
    metadata: dict | None = Field(
        default=None,
        description="額外資訊，例如部分失敗時記錄哪些子項失敗",
    )
