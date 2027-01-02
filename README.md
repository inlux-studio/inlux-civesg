<!-- mcp-name: com.sitepulsefoundry.civesg/inlux-civesg -->

# INLUX CivESG (`inlux-civesg`) — 台灣 2027 公共工程減碳、LEBR 低蘊含碳建築 & 2026-11-04 配電法規 CLI ＋ MCP Server

[![PyPI version](https://img.shields.io/pypi/v/inlux-civesg.svg)](https://pypi.org/project/inlux-civesg/)
[![Official MCP Registry](https://img.shields.io/badge/MCP%20Registry-com.sitepulsefoundry.civesg%2Finlux--civesg-047857)](https://registry.modelcontextprotocol.io/v0/servers?search=inlux-civesg)
[![License: MIT](https://img.shields.io/badge/License-MIT-0F172A.svg)](LICENSE)
[![Zero Dependencies](https://img.shields.io/badge/Dependencies-0%20(Pure%20Python)-blue.svg)](pyproject.toml)

> **零幻覺確定性工程查表與計算引擎（v5.5.0 Buyer-Grade）**：內建行政院公共工程委員會 **`eid=9599`（115-11-16 發布版）14,841 筆官方碳排放係數**（8,456 筆實質非零＋54 筆負值植生固碳）、**`UNIT_MISMATCH` 1 鍵智慧單位換算救回（強制公式溯源寫入 Excel/Word/PDF）**、**15 份台灣真實髒標單 15/15 MS Office 16 COM 全量實印 753 頁零瑕疵認證**、**2027/7/1 公有建築強制 LEBR 低蘊含碳 CFR 與 TABC 評定費模擬器**，以及 **2026-11-04 經濟部《用戶用電設備裝置規則》（1,014 條）7 項法定配線快算器**。

- **Web 主工作台（支援 2027 雲端版 PCCES `.xlsx`/`.xls`/`.ods`/`.xml`/`.csv` ＋ 強化版電子領標文字層 `.pdf` ＋ 標單單價／預算影響比／每百萬元碳排強度 LCC 全面植入交付檔 ＋ 工程會 2027 公共工程碳排自評檢核表［設計／施工 8 大指標］＋ PCCES 標單單檔雙軌直出 LEBR ＋ 標單土方運距自動偵測 ＋ ABRI B-LCC/P-LCC 構件表 ＋ 原生 `.ifc` 3D 模型 ＋ 公共工程再生粒料與循環建材合規檢核 ＋ 全三模組 1 鍵技師簽證交件包 `.zip`［PCCES 9 檔／LEBR 7 檔／電氣 7 檔］＋ 多版次 V0→V3 變更歷程 ＋ 多專案組合 EU CBAM ＋ 伺服器直出原生 PDF）**：https://civesg.sitepulsefoundry.com/
- **2027/7/1 公有建築強制 LEBR 低蘊含碳、B-LCC / P-LCC 構件與 PCCES 標單雙軌直出試算器（含 1 鍵 7 檔送審交件包 `.zip`）**：https://civesg.sitepulsefoundry.com/lebr
- **免費審查樣本驗貨（直接下載 19 份無浮水印原檔：PCCES＋官方 XML 單價分析＋施工月報 S-Curve 摘要 PDF/CSV＋技師簽證附錄 DOCX＋電子領標 PDF＋LEBR/B-LCC＋2026 電氣＋Revit IFC4＋1 頁組合 CBAM 原生 PDF）**：https://civesg.sitepulsefoundry.com/sample-deliverables
- **2026-11-04 經濟部配電法定快算與預審專區（含 1 鍵 7 檔預審交件包 `.zip`）**：https://civesg.sitepulsefoundry.com/electrical
- **32 篇台灣 2027 實戰指南**：https://civesg.sitepulsefoundry.com/guides
- **公開唯讀 Streamable HTTP MCP 端點（免金鑰）**：`https://civesg.sitepulsefoundry.com/mcp`

---

## 安裝方式（Zero Dependencies, Python 3.10+）

```bash
# 從 PyPI 安裝（純標準庫、零相依）
pip install inlux-civesg

# 或透過 uvx 免安裝直接執行 Stdio MCP 橋接
uvx --from inlux-civesg civesg-mcp
```

## 快速上手 CLI

```bash
# 1. 免費查詢 14,841 筆台灣工程會 eid=9599 官方碳排放係數
civesg search "預拌混凝土 280" --sector 水利工程

# 2. 精準查詢 PCCES 編碼＋自動列出官方同單位更低碳替代工項
civesg code 0331027003

# 3. 100% 離線解析 Revit / ArchiCAD 原生 .ifc 3D 模型（支援 3D 幾何體積與門窗開孔扣除）並輸出 PCCES BOQ CSV
civesg ifc building_structure.ifc --to-csv pcces_boq.csv

# 4. 查詢台灣 2027 供應商 ISO 14067 / EPD 低碳水泥與再生鋼筋參考係數
civesg epd

# 5. 2027/7/1 公有建築強制 LEBR 減碳率 (CFR)、等級與台灣建築中心 TABC 評定費（支援 --epd-concrete 實測覆寫）
civesg lebr --tfa 6500 --strength 280 --admix mix20 --epd-concrete 310 --trees 80

# 6. 土方運距縮短（0.337 kgCO2e/m3*km）＋施工機具柴油（3.56 kgCO2e/L）減碳精算
civesg haul --m3 10000 --base-km 20 --opt-km 8 --base-diesel 5000 --opt-diesel 3500

# 7. 2026-11-04 經濟部用戶用電設備裝置規則 7 項法定計算器
civesg elec motor_branch --params '{"hp":50,"voltage_v":380,"length_m":65,"starter_type":"vfd"}'
civesg elec conduit_fill --params '{"wires":[[38,3],[14,1]],"conduit_type":"RSG"}'

# 8. 變更設計／雙專案 (.civesg.json) 碳排差異與恆等歸因拆解（ΔQ / ΔEF / 新增 / 刪減 / 運距）
civesg diff orig_contract.civesg.json change_order_1.civesg.json
civesg diff --demo

# 9. 多版次契約變更歷程趨勢比較（V0 → V1 → V2 → V3，支援 2–12 版次）
civesg timeline v0.civesg.json v1.civesg.json v2.civesg.json v3.civesg.json
civesg timeline --demo

# 10. 多專案營造廠年度組合彙整與 EU CBAM 水泥／鋼材出口碳費敏感度對照
civesg portfolio proj1.civesg.json proj2.civesg.json
civesg portfolio --demo --eu-ets 85 --tw-fee 300

# 11. 公共工程循環建材／再生粒料 (RAP / MRC / CLSM) 與綠色採購合規檢核
civesg green --archetype hydraulic
civesg green --csv my_boq.csv --sector 水利工程

# 12. 自動偵測 PCCES 標單土方開挖−回填淨餘土、預拌混凝土 A4 運距與施工機具柴油
civesg earthwork --archetype hydraulic
civesg earthwork --csv my_boq.csv

# 13. 工程會 2027 公共工程碳排自評檢核表（設計／施工 8 大指標＋標單預算影響比與每百萬元碳排強度）
civesg audit --archetype hydraulic
civesg audit --csv my_boq.csv --sector 水利工程

# 14. 施工階段月報／估驗計價碳排累計 S-Curve 追蹤（CPI-C 執行績效與 EAC 完工碳排預測）
civesg scurve --demo
civesg scurve --csv progress_periods.csv --sector 水利工程

# 15. PCCES 標單 EC3 等級資料品質指數 (DQI) 與單價分析 (UPA) 展開品質健檢
civesg dqi --archetype xml_upa
civesg dqi --csv my_boq.csv --sector 水利工程
```

## 串接 Claude Desktop / Cursor / Windsurf / Antigravity（MCP）

### 方式一：直接連線 Streamable HTTP MCP（免安裝、免費唯讀）

```json
{
  "mcpServers": {
    "inlux-civesg": {
      "type": "http",
      "url": "https://civesg.sitepulsefoundry.com/mcp"
    }
  }
}
```

### 方式二：透過 `civesg-mcp` Stdio 橋接器

```json
{
  "mcpServers": {
    "inlux-civesg": {
      "command": "civesg-mcp"
    }
  }
}
```

## 12 支確定性公開 MCP 工具

| MCP 工具 | 用途與官方依據 |
|---|---|
| `search_pcc_carbon_factors` | 全文檢索台灣工程會 `eid=9599`（115-11-16）14,841 筆官方碳排放係數 |
| `get_pcc_factor_by_code` | 精準查取 PCCES 編碼原值＋自動列出同章節同單位官方低碳替代工項 |
| `estimate_lebr_embodied_carbon` | 2027/7/1 公有建築強制 LEBR 減碳率 (CFR)、7 等級與 TABC 評定費模擬 |
| `calculate_earthwork_haul_fuel_carbon` | 傾卸卡車運距（0.337）＋施工機具柴油（3.56）減碳確定性計算 |
| `run_tw_electrical_2026_calc` | 2026-11-04 經濟部裝置規則 7 大求解器（馬達分路、安培折減、40% 管徑、壓降、變壓器短路 Icu、APFC、發電機步進） |
| `analyze_portfolio_cbam_rollup` | 多專案年度組合碳排彙整＋EU CBAM Annex I（CN 2523 水泥／CN 7214 鋼筋／CN 7216 結構鋼）與台灣碳費對照 |
| `analyze_revision_timeline` | 多版次契約變更減碳歷程（V0→V1→V2→...→Vn）逐階 0 誤差五維歸因與工項生命週期軌跡 |
| `audit_green_procurement_circularity` | 公共工程循環建材、再生粒料 (RAP / MRC / CLSM) 與綠色採購 5 大面向合規檢核 |
| `detect_boq_earthwork_haul` | 標單自動偵測開挖−回填淨餘土、顯式棄土、預拌混凝土 A4 運距 (0.5222) 與施工機具柴油 (3.56) |
| `evaluate_pcc_carbon_self_audit` | 工程會 2027 公共工程碳排自評檢核表（規劃設計 65 分＋施工管理 35 分，8 大指標＋標單預算影響比與每百萬元碳排強度） |
| `track_construction_carbon_scurve` | 施工階段月報／估驗計價碳排累計 S-Curve 追蹤（核定減碳目標 vs 累計實做碳排、CPI-C 執行績效與 EAC 完工碳排預測） |
| `audit_pcces_data_quality` | PCCES 標單 EC3 等級資料品質指數（DQI 0–100）、三格式單價分析展開（XML / Excel Format A/B/C）覆蓋率與零雙計資源統計表交叉稽核 |

## 審查級完整交付檔案（Web 工作台 · v5.4.0）

CLI 與 MCP 查表／計算永久免費開放。如需上傳整份 2027 雲端版 PCCES（`.xlsx`/`.xls`/`.ods`/`.xml`/`.csv`）一鍵產出審查可交付原檔：
- **5 表高呼吸活公式 `.xlsx` 精算工作簿**（總表 LCC／2027 自評與 80/20 熱點／低碳明細／基準明細／DQI 與單價分析溯源，改數量立即連動重算）
- **4 頁瑞士排印完整佐證計算書 `.pdf` ＋ 標楷體 Word (`.docx`) 服務建議書專章 ＋ 政府 ODF (`.odt`)**（三檔印出同一組 16 碼 SHA-256 防篡改指紋，大標單自動切換 80/20 智慧摘要模式）
- **2027 LEBR 專屬前評估報告（`.docx` / `.odt` / 活公式 `.xlsx` / 原生 `.pdf`）**
- **2026-11-04 配電 60 點預審意見書（`.docx` / 活公式 `.xlsx` / 原生 `.pdf`）**

👉 單案交付包 **NT$590（含稅・30 天無限重算）** ／ 事務所年度買斷 **NT$4,990（365 天一次付清・免自動續扣・支援企業請購報價單與台灣三聯式統一發票預約登記）**：https://civesg.sitepulsefoundry.com/?tab=pricing#workbench

---

Published by **INLUX｜胤光** · Support: `support@sitepulsefoundry.com`
