"""MCP 插座：supply-signal —— AI 產業領先指標與供應鏈映射。

出處：quant_research_platform/src/mcp_servers/supply_signal.py（2026-08-22 搬入，
SQL 與警語未改）。搬過來的理由見 __init__.py：插座該住資料源。

三個 tool 都帶著 QRP 的驗證結論。那些警語是踩過的坑，不是客套話 ——
少了它們，下游會把 60 天的樣本當成可靠趨勢、把 27 個季度觀測當成有預測力。

啟動（stdio，供 MCP 用戶端拉起）：
    python -m src.mcp_servers.supply_signal
"""

from __future__ import annotations

import json

from mcp.server.mcpserver import MCPServer
from sqlalchemy import text

from src.mcp_servers import db

mcp = MCPServer(
    name="supply-signal",
    instructions=(
        "AI 產業領先指標（token 用量、GPU 租金、開發者活動、雲廠 Capex）"
        "與供應鏈映射，資料來自 ai_supply_chain（唯讀）。"
        "⚠️ 日頻訊號自 2026-05-26 起累積，統計上不足以判定趨勢顯著性 —— "
        "任何據此的論述信心不應高於 low。"
    ),
)

# 各表的時間欄與描述
_SERIES = {
    "api_pricing": ("time", "LLM API 定價（推論成本）"),
    "oss_model_traction": ("time", "開源模型下載熱度（HuggingFace／GGUF）"),
    "github_repo_metrics": ("time", "AI infra repo 活躍度"),
    "pypi_downloads": ("time", "AI 套件下載量（最領先的需求指標）"),
    "gpu_rental_pricing": ("time", "GPU 租賃價格（算力供需）"),
}


@mcp.tool()
def list_signals() -> str:
    """列出可用的產業訊號時序及其覆蓋期間。

    先叫這個看有哪些訊號、資料涵蓋多久，再決定要不要深入 —— 樣本天數
    直接決定結論能有多強。
    """
    out = []
    with db.token_tracker().connect() as c:
        for tbl, (tcol, desc) in _SERIES.items():
            r = c.execute(
                text(f"SELECT min({tcol})::date lo, max({tcol})::date hi, "
                     f"count(DISTINCT {tcol}::date) d FROM {tbl}")
            ).one()
            out.append({"table": tbl, "描述": desc, "起": str(r[0]),
                        "訖": str(r[1]), "有資料天數": r[2]})
        q = c.execute(
            text("SELECT min(quarter), max(quarter), count(DISTINCT quarter) "
                 "FROM historical_capex")
        ).one()
    out.append({"table": "historical_capex", "描述": "雲廠季度資本支出",
                "季數": q[2], "備註": "季頻，獨立觀測值少，檢定力不足"})
    return json.dumps({"signals": out}, ensure_ascii=False)


@mcp.tool()
def get_capex(company: str = "") -> str:
    """取得雲廠季度資本支出（SEC EDGAR 官方申報）。

    ⚠️ 季頻資料的獨立觀測值太少，經驗證**無法判定**是否有預測力。
    適合作為背景脈絡，不適合作為判定訊號。

    Args:
        company: microsoft／google／meta／amazon／nvidia，留空則全部
    """
    sql = ("SELECT company, quarter, capex_usd_b, capex_qoq, capex_yoy "
           "FROM historical_capex")
    params: dict = {}
    if company:
        sql += " WHERE company = :co"
        params["co"] = company.lower()
    # quarter 是 'Q1_2026' 格式，字串排序會把 Q4_2025 排在 Q2_2026 之後
    sql += " ORDER BY right(quarter,4) DESC, left(quarter,2) DESC LIMIT 40"

    with db.token_tracker().connect() as c:
        rows = c.execute(text(sql), params).mappings().all()
    return json.dumps(
        {"warning": "季頻樣本不足以統計驗證，僅供背景參考",
         "count": len(rows), "rows": [dict(r) for r in rows]},
        ensure_ascii=False, default=str,
    )


@mcp.tool()
def get_mapping(category: str = "", market: str = "US") -> str:
    """取得供應鏈映射：訊號類別 → 受益標的，含預估傳導落後週數。

    Args:
        category: signal_category，留空則全部
        market: US／TW／JP／KR，預設 US
    """
    sql = ("SELECT signal_category, tier, stock_symbol, stock_name, "
           "sub_sector, estimated_lag_weeks, notes FROM supply_chain_mapping "
           "WHERE market = :m AND is_active")
    params: dict = {"m": market.upper()}
    if category:
        sql += " AND signal_category = :cat"
        params["cat"] = category
    sql += " ORDER BY signal_category, tier, stock_symbol"

    with db.token_tracker().connect() as c:
        rows = c.execute(text(sql), params).mappings().all()
    return json.dumps(
        {"note": "estimated_lag_weeks 為先驗估計；quant_tool 的 "
                 "supply_chain_correlation 有實測 lag_optimal，兩者常有落差",
         "count": len(rows), "rows": [dict(r) for r in rows]},
        ensure_ascii=False, default=str,
    )


if __name__ == "__main__":
    mcp.run()
