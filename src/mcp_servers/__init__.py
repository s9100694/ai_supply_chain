"""MCP 插座 —— 讓 LLM 客戶端取用本專案的 AI 產業訊號。

**插座住在資料源。** 這批 tool 原本寫在 quant_research_platform，但那是消費端 ——
別的專案想拿 GPU 租金，不該去啟動一個研究專案的模組。2026-08-22 搬回這裡。

只搬「本專案的原始資料」。QRP 那支 supply_signal.py 裡另有兩個 tool
（get_quadrant、get_latest_research）讀的是 QRP 自己算出來的結論，留在那邊 ——
工廠端不該對外提供別人的研究判斷。
"""
