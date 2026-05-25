"""Phase 1: 灌入完整供應鏈映射靜態資料。

執行:
    docker-compose exec tracker python scripts/seed_mapping.py

UPSERT 邏輯：以 (signal_category, stock_symbol) 為唯一鍵。
重跑會更新欄位值（tier/notes/lag 等），不會新增重複列。

共 70 筆，涵蓋 9 個 signal_category × 美/台/日/韓股。
"""

import asyncio

import structlog

from src.db import get_pool
from src.logging_config import configure_logging

log = structlog.get_logger()

# Tier 對應的預設 lag（單位：週）；某些列會用最後一欄 lag_override 蓋掉
DEFAULT_LAG_WEEKS = {1: 2, 2: 8, 3: 16}

# 欄位順序: (category, tier, symbol, name, market, sub_sector, notes, lag_override)
MAPPING: list[tuple] = [
    # ─── token_growth (15) — 雲廠商 token 量暴增 ─────────────────────────
    ("token_growth", 1, "NVDA",      "Nvidia",   "US", "GPU",     None, None),
    ("token_growth", 1, "AMD",       "AMD",      "US", "GPU",     None, None),
    ("token_growth", 1, "2330.TW",   "台積電",   "TW", "foundry", "GPU唯一代工廠（N4/N3），token暴增直接拉動", None),
    ("token_growth", 1, "000660.KS", "SK Hynix", "KR", "HBM",     None, None),
    ("token_growth", 1, "MU",        "Micron",   "US", "HBM",     None, None),
    ("token_growth", 1, "005930.KS", "Samsung",  "KR", "HBM",     None, None),
    ("token_growth", 2, "3711.TW",   "日月光",   "TW", "CoWoS",   None, None),
    ("token_growth", 2, "2382.TW",   "廣達",     "TW", "server_odm", "Nvidia DGX/HGX主力代工", None),
    ("token_growth", 2, "2317.TW",   "鴻海",     "TW", "server_odm", "GB200機櫃組裝", None),
    ("token_growth", 2, "6669.TW",   "緯穎",     "TW", "server_odm", "雲端客製伺服器", None),
    ("token_growth", 2, "2090.TW",   "金像電",   "TW", "PCB",     None, None),
    ("token_growth", 2, "3044.TW",   "健鼎",     "TW", "PCB",     None, None),
    ("token_growth", 3, "3017.TW",   "奇鋐",     "TW", "cooling", None, None),
    ("token_growth", 3, "3324.TW",   "雙鴻",     "TW", "cooling", None, None),
    ("token_growth", 3, "2308.TW",   "台達電",   "TW", "power",   None, None),

    # ─── pricing_drop (6) — API 定價暴跌 → 自研晶片/ASIC 崛起 ─────────
    ("pricing_drop", 1, "GOOG",    "Google (TPU)", "US", "custom_silicon", "最直接自研晶片受益", None),
    ("pricing_drop", 1, "META",    "Meta (MTIA)",  "US", "custom_silicon", "最直接自研晶片受益", None),
    ("pricing_drop", 2, "AVGO",    "Broadcom",     "US", "ASIC",           "雲廠商ASIC設計外包受益", None),
    ("pricing_drop", 2, "MRVL",    "Marvell",      "US", "ASIC",           "雲廠商ASIC設計外包受益", None),
    ("pricing_drop", 2, "3661.TW", "世芯-KY",      "TW", "ASIC",           None, None),
    ("pricing_drop", 2, "3443.TW", "創意",         "TW", "ASIC",           None, None),

    # ─── edge_inference (7) — 端側模型下載暴增 ──────────────────────────
    ("edge_inference", 1, "AAPL",      "Apple",    "US", "edge_soc",        None, None),
    ("edge_inference", 1, "QCOM",      "Qualcomm", "US", "edge_soc",        None, None),
    ("edge_inference", 1, "2454.TW",   "聯發科",   "TW", "edge_soc",        None, None),
    ("edge_inference", 1, "ARM",       "Arm",      "US", "ip_core",         "所有手機/邊緣SoC的CPU/NPU IP授權商", None),
    ("edge_inference", 2, "MU",        "Micron",   "US", "DRAM_NAND",       None, None),
    ("edge_inference", 2, "000660.KS", "SK Hynix", "KR", "DRAM_NAND",       None, None),
    ("edge_inference", 2, "8299.TW",   "群聯",     "TW", "NAND_controller", None, None),

    # ─── agent_maturity (5) — Agent 框架普及 ───────────────────────────
    ("agent_maturity", 1, "MSFT", "Microsoft", "US", "platform",      "Azure+GitHub Copilot，agent主要執行平台", None),
    ("agent_maturity", 1, "DDOG", "Datadog",   "US", "observability", None, None),
    ("agent_maturity", 2, "MDB",  "MongoDB",   "US", "database",      "向量/文件DB，agent記憶與檢索層", None),
    ("agent_maturity", 2, "SNOW", "Snowflake", "US", "data_platform", "資料平台，agent取資料的後端", None),
    ("agent_maturity", 2, "NET",  "Cloudflare","US", "security",      None, None),

    # ─── dc_interconnect (4) — 資料中心互連頻寬需求 ────────────────────
    ("dc_interconnect", 1, "3714.TW", "光環",     "TW", "optical",  None, None),
    ("dc_interconnect", 1, "3081.TW", "聯亞",     "TW", "optical",  None, None),
    ("dc_interconnect", 1, "COHR",    "Coherent", "US", "optical",  None, None),
    ("dc_interconnect", 1, "LITE",    "Lumentum", "US", "optical",  None, None),

    # ─── developer_ecosystem (7) — AI 開發者活動，最領先 6-12 月 ────────
    # 此類 lag 比 token_growth 等價標的更長：tier1=26w(~6M), tier2=32w(~8M)
    ("developer_ecosystem", 1, "NVDA",      "Nvidia",   "US", "GPU",      "開發者暴增 → 6-12月後 token 暴增 → GPU 需求", 26),
    ("developer_ecosystem", 1, "AMD",       "AMD",      "US", "GPU",      "開發者暴增 → 6-12月後 token 暴增 → GPU 需求", 26),
    ("developer_ecosystem", 2, "000660.KS", "SK Hynix", "KR", "HBM",      "二階延伸：開發者活動 → 未來 HBM 需求", 32),
    ("developer_ecosystem", 2, "MU",        "Micron",   "US", "HBM",      "二階延伸：開發者活動 → 未來 HBM 需求", 32),
    ("developer_ecosystem", 2, "AAPL",      "Apple",    "US", "edge_soc", "agent 套件暴增 → 端側 agent 需求",       32),
    ("developer_ecosystem", 2, "QCOM",      "Qualcomm", "US", "edge_soc", "agent 套件暴增 → 端側 agent 需求",       32),
    ("developer_ecosystem", 2, "2454.TW",   "聯發科",   "TW", "edge_soc", "agent 套件暴增 → 端側 agent 需求",       32),

    # ─── capex_buildout (12) — 雲廠商 CapEx → 半導體設備/材料 ──────────
    # 設備 (Tier 1)：因雲廠商宣布 CapEx 到設備商出貨有 6~18 個月交期，lag 較長
    ("capex_buildout", 1, "ASML",    "ASML",                "US", "litho_equipment",           None, 28),
    ("capex_buildout", 1, "AMAT",    "Applied Materials",   "US", "deposition_equipment",      None, 22),
    ("capex_buildout", 1, "LRCX",    "Lam Research",        "US", "etch_equipment",            None, 22),
    ("capex_buildout", 1, "KLAC",    "KLA",                 "US", "inspection_equipment",      None, 22),
    ("capex_buildout", 1, "8035.T",  "Tokyo Electron",      "JP", "process_equipment",         None, 24),
    ("capex_buildout", 1, "3583.TW", "辛耘",                "TW", "cleaning_equipment",        None, 20),
    ("capex_buildout", 1, "6187.TW", "萬潤",                "TW", "thermal_process",           None, 20),
    ("capex_buildout", 1, "3131.TW", "弘塑",                "TW", "wet_process",               None, 20),
    # 材料/光罩 (Tier 2)
    ("capex_buildout", 2, "ENTG",    "Entegris",            "US", "process_materials",         None, 16),
    ("capex_buildout", 2, "PLAB",    "Photronics",          "US", "photomask",                 None, 14),
    ("capex_buildout", 2, "4063.T",  "信越化學",            "JP", "silicon_wafer_photoresist", None, 18),
    ("capex_buildout", 2, "3436.T",  "SUMCO",               "JP", "silicon_wafer",             "矽晶圓雙寡佔（與信越合計~55%）", 18),
    ("capex_buildout", 2, "4186.T",  "東京應化",            "JP", "photoresist",               "EUV光阻寡佔，JSR私有化後更集中", 16),
    ("capex_buildout", 2, "4004.T",  "Resonac",             "JP", "packaging_materials",       "CMP研磨液/模封材~40%，先進封裝關鍵", 14),
    ("capex_buildout", 2, "2802.T",  "味之素",              "JP", "abf_film",                  "ABF載板膜~100%壟斷，所有高階GPU必用", 16),
    ("capex_buildout", 2, "4062.T",  "Ibiden",              "JP", "ic_substrate",              "ABF IC載板，Nvidia GPU載板主力供應商", 14),
    ("capex_buildout", 2, "1773.TW", "勝一",                "TW", "chemicals",                 None, 14),

    # ─── power_demand (10) — 資料中心電力/散熱需求 ──────────────────────
    ("power_demand", 1, "CEG",     "Constellation Energy", "US", "power_generation",  None, None),
    ("power_demand", 1, "VST",     "Vistra",               "US", "power_generation",  None, None),
    ("power_demand", 1, "VRT",     "Vertiv",               "US", "dc_infrastructure", "資料中心散熱/電力基礎設施龍頭", None),
    ("power_demand", 2, "ETN",     "Eaton",                "US", "power_equipment",   None, None),
    ("power_demand", 2, "1519.TW", "華城",                 "TW", "transformer",       None, None),
    ("power_demand", 2, "1503.TW", "士電",                 "TW", "transformer",       None, None),
    ("power_demand", 2, "8996.TW", "高力",                 "TW", "liquid_cooling",    "液冷散熱模組", None),
    ("power_demand", 2, "2059.TW", "川湖",                 "TW", "liquid_cooling",    "伺服器導軌/液冷", None),
    ("power_demand", 3, "2308.TW", "台達電",               "TW", "power_supply",      None, None),
]


UPSERT_SQL = """
    INSERT INTO supply_chain_mapping
        (signal_category, tier, stock_symbol, stock_name, market,
         sub_sector, notes, estimated_lag_weeks)
    VALUES ($1, $2, $3, $4, $5, $6, $7, $8)
    ON CONFLICT (signal_category, stock_symbol) DO UPDATE SET
        tier                 = EXCLUDED.tier,
        stock_name           = EXCLUDED.stock_name,
        market               = EXCLUDED.market,
        sub_sector           = EXCLUDED.sub_sector,
        notes                = EXCLUDED.notes,
        estimated_lag_weeks  = EXCLUDED.estimated_lag_weeks,
        updated_at           = now()
"""


async def seed() -> None:
    pool = await get_pool()
    try:
        async with pool.acquire() as conn:
            for cat, tier, sym, name, market, sub_sector, notes, lag in MAPPING:
                lag_value = lag if lag is not None else DEFAULT_LAG_WEEKS[tier]
                await conn.execute(
                    UPSERT_SQL,
                    cat, tier, sym, name, market, sub_sector, notes, lag_value,
                )

            total = await conn.fetchval("SELECT COUNT(*) FROM supply_chain_mapping")
            by_cat = await conn.fetch(
                """
                SELECT signal_category, COUNT(*) AS n
                FROM supply_chain_mapping
                GROUP BY signal_category
                ORDER BY signal_category
                """
            )
            markets = await conn.fetch(
                """
                SELECT market, COUNT(*) AS n
                FROM supply_chain_mapping
                GROUP BY market
                ORDER BY market
                """
            )

            log.info(
                "seed_complete",
                upserted=len(MAPPING),
                total_in_db=total,
                by_category={r["signal_category"]: r["n"] for r in by_cat},
                by_market={r["market"]: r["n"] for r in markets},
            )
    finally:
        await pool.close()


def main() -> None:
    configure_logging()
    asyncio.run(seed())


if __name__ == "__main__":
    main()
