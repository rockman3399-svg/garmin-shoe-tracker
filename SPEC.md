# 系統規格書 (SPEC.md) — GarGo（`garmin-shoe-tracker`）

- **品牌顯示名稱**：GarGo · Gear Analytics（`Gar`min + `Go`ogle）
- **專案／倉庫名稱**：`garmin-shoe-tracker`
- **專案路徑**：`C:\Users\Figno\.gemini\antigravity\scratch\garmin-shoe-tracker`
- **最後更新**：2027-01-01

---

## 1. 專案概述與核心目標

本系統採用務實二層輕量架構（表現層與資料／收集層分離，無資料庫引擎，採本機 CSV + JSON 儲存；個人資料已完整透過 `.gitignore` 與公開程式碼隔離）：
1. **Garmin 每日與歷史數據收集**：透過 `src/fetch_garmin.py` 與每日排程 `daily_job.py` 抓取步數、距離、樓層、卡路里、靜止心率、身體電量、壓力、**睡眠（時數／分數／深睡／REM）**與活動／Gear，存至 `data/garmin_data/`。
2. **Android（Google Fit）歷史與備援**：透過 `src/android_fallback.py` 讀取 `ANDROID_STEPS_URL` 或 `data/android_data/`（彙總 Google Takeout），於 Garmin 缺檔或 `total_steps == 0` 時補齊並標記 `source: "android_google_fit"`。
3. **實體鞋 × 鞋墊雙主檔與 Garmin 原廠風 Web GUI**：提供 **8 個 SPA 分頁**（`今日聚焦 / 健康狀態 / 每日選鞋 / 數據趨勢 / 裝備分析 / 鞋款總覽 / 歷史紀錄 / 設定`），支援手機瀏覽、Synology NAS Docker 部署、國內（台灣 4 區）／日本（47 都道府縣）／韓國／中國大陸／港澳／東南亞／歐美紐澳 6 段分流天氣查詢（點選 `出國` 標籤自動切換日本）、台灣國定假日高亮、動態建議步數上限、持有成本分析及 Web 端個人化參數設定。

---

- 2027-01-02：新增 **`健康狀態（#health）`** 獨立分頁（頂部 `‹ 日期 ›` 控制單日 `#sleepStageCard` 與 `#healthStatusCard`；`區間活動與生理彙總` 標題列內建與首頁雙向同步之 `當日 / 7 天 / 14 天 / 30 天` 控制 `#garminMyDaySection`；下方接 `#googleFitWeekRings` 每日目標 30 天滑動雙環與 `#garminRecentSummary` 固定摘要），並將 **`每日選鞋（#log）`** 與 **`健康狀態（#health）`** 收斂至頂部右上角工具列圖示入口（行事曆／人像 icon，中間導覽精簡為 6 項文字分頁，手機版免開漢堡選單即可一鍵直達）；「裝備分析」新增 **`鞋款 × 隔日生理恢復適應性`**（`#shoeRecoveryAdaptCard`，支援 `全部 / ≥ 8,000 / ≥ 12,000 步` 過濾，對比隔日 Δ 靜止心率、Δ 平均壓力、Δ 睡眠分數與平均充電），並新增 **`鞋款 × 鞋墊痛點與腳感統計`**（`#painByShoeCard`，自動彙整各搭配之體感分佈、12 項腳感與 SVG 痛點部位次數／最高程度）；`#log` 另附 **`連續高負荷區間`**（`#highLoadClustersCard`，自動偵測連續 ≥ 2 天且單日 ≥ 10,000 步之未補登區間，一鍵跳至該段首個待補日）；（移除受特價影響較大之價格定位階梯與重複之鞋底特性分類樹）；「每日選鞋」`#noteQuickPills` 拆分為 3 排快選膠囊（單選 **體感**：`輕鬆 / 剛好 / 痠痛 / 疼痛`；多選 **腳感**：`緩震佳 / 包覆佳 / 穩定佳 / 止滑佳 / 底偏硬 / 悶熱 / 抓地弱 / 腳趾擠 / 足底痠 / 腳跟痛 / 小腿緊 / 磨腳`，依所選體感自動篩選對應選項，已選項目仍保留顯示；當體感為 `痠痛` 或 `疼痛`（或備註已含部位標籤）時自動展開互動式 SVG 足部／下肢痛點圖（`大腿內 / 大腿外 / 膝蓋 / 小腿前 / 小腿後 / 腳踝 / 腳跟 / 足弓 / 前掌 / 腳趾`，輕點循環切換 `微痠 / 明顯 / 劇痛` 並寫入 `部位(程度)`）；當地區範圍選取「日本（47 都道府縣）／東南亞／中國大陸與港澳／歐美紐澳」時自動展開 `#japanPrefTools` 關鍵字快搜與子分區篩選膠囊（日本與東南亞移除重複膠囊，改用 `#regionTileMapWrap` 兩層下鑽互動圖：先點大區域再展開該區都道府縣方位圖／城市快選，一鍵帶入地點）；多選 **場景**），完全沿用既有 `notes` 欄位無需更動 CSV 結構；首頁 `#today` 瘦身為精華快覽（`‹ 日期 ›`、`270°` 弧形恢復度卡、`Pulse` 總覽盒與 4 個傳送門連結、8 張關鍵分析指標、年度活動熱力圖）；鞋款卡片改採三點水平里程軸（`.shoe-axis`）；`#stepsChart` 與 `#floorsBidirectionalChart` 分別疊加每日步數／樓層目標虛線。
- 2027-01-01：首頁保留精華快覽（恢復度／每日目標 30 天滑動環／`Pulse` 總覽盒與傳送門超連結／8 張關鍵分析指標／活動熱力圖與 `#heatmapYearRail`）；`#analysis` 納入「指標相關係數矩陣（Pearson r）」與「`HOME` 居家舒緩與恢復效果」卡片（比較居家日前後之身體電量、平均壓力與靜止心率變化，並內建「居家恢復（+）vs 連續出國／旅遊／超載疲勞（−）」雙向時間軸 `#homeBalanceChart`；`shoeStatsTable` 同步排除 `HOME`），並附 `<details>` 白話解讀；`#charts` 整合「上樓 vs 下樓雙向對比圖」（`Code frequency`）、來源分段比例條、穿鞋時間軸與 `Traffic` 雙欄排行表；`#settings` 新增 `Community standards` 資料完整度健檢清單。

## 2. 系統架構與資料流

```mermaid
flowchart TD
    Scheduler["Windows Task Scheduler / Synology Task Scheduler"] --> DailyJob["daily_job.py"]
    DailyJob --> FetchGarmin["src/fetch_garmin.py (含 get_sleep_data)"]
    DailyJob --> AndroidFB["src/android_fallback.py"]
    FetchGarmin --> GarminJSON["data/garmin_data/ (JSON & CSV)"]
    AndroidFB --> AndroidCSV["data/android_data/ (Takeout CSV)"]

    ShoeStore["src/shoe_store.py"] <--> DataCSV["data/shoes_master / insoles / daily_log"]
    GarminJSON --> WebServer["web_server.py"]
    AndroidCSV --> WebServer
    DataCSV <--> WebServer
    SettingsJSON["data/settings.json"] <--> WebServer
    WebServer <--> WebGUI["web/index.html (Desktop & Mobile)"]
```

---

## 3. 核心 API 交握時序

```mermaid
sequenceDiagram
    participant UI as "web/index.html"
    participant Srv as "web_server.py"
    participant Store as "src/shoe_store.py"
    participant Ext as "Garmin / Open-Meteo"

    UI->>Srv: "GET /api/data"
    Srv-->>UI: "shoes, insoles, logs, garminByDate, androidStepsByDate, settings"

    UI->>Srv: "POST /api/log (date, shoe_id, insole_id, weather_*)"
    Srv->>Ext: "fetch_morning_weather() (auto)"
    Srv->>Store: "log_daily_wear() (雙主檔累加 / 同日扣回)"
    Store-->>Srv: "更新 CSV 完成"
    Srv-->>UI: "回傳最新狀態 JSON"

    UI->>Srv: "POST /api/shoe/add 或 /api/shoe/update"
    Srv->>Store: "add_shoe() / update_shoe() (含 variant, cost, start_date)"
    Srv-->>UI: "回傳最新狀態 JSON"

    UI->>Srv: "POST /api/settings/save"
    Srv-->>UI: "寫入 data/settings.json 並回傳最新狀態"
```

---

## 4. 模組與 API 規格總覽

| 檔案 / 路徑 | 層級 | 核心職責 |
| :--- | :--- | :--- |
| `src/fetch_garmin.py` | 資料收集層 | `login_garmin()` 支援 `~/.garminconnect` Token 快取；呼叫 `get_sleep_data()` 抓取 `sleep_hours / sleep_score / deep_sleep_hours / light_sleep_hours / rem_sleep_hours / awake_sleep_hours / sleep_goal_hours / overnight_hrv / skin_temp_dev_c`（取自 `dailySleepDTO` 與頂層欄位），並由 `get_stats()` 取得 `body_battery_charged / body_battery_drained`、由 `get_fitnessage_data()` 取得 `fitness_age / chronological_age / fitness_age_target / bmi`；透過 `_resolve_device_name()`（`get_device_last_used()` / `get_devices()`，單次連線快取）自動取得真實手錶型號填入 `device_name`（失敗時退回 `"Garmin Device"`）；支援批量回補、`--delay`、`--skip-existing`、`--demo` |
| `src/android_fallback.py` | 資料收集層 | 解析 Google Fit / Takeout / Sheets（`steps, distance_km, total_kcal, active_min, heart_points`）；僅於 Garmin 缺檔或 0 步時補齊；`upsert_android_step_entry()` 獨立寫入 `data/android_data/manual_google_fit.csv`（優先權：`Garmin > 手動 > Takeout／雲端`） |
| `src/shoe_store.py` | 資料存取層 | 管理 `shoes_master.csv`（15 欄，含 `replaces_shoe_id` 前後代欄位）、`insoles_master.csv`、`daily_log.csv`；支援 `add_shoe()`、`update_shoe()`（含 `variant / cost / start_date / replaces_shoe_id`）、`update_insole_status()`、`I00` 不跨鞋累加與 `HOME` 無鞋墊防呆 |
| `src/optional_rules/` | 選用規則層 | `tw_calendar.py`（台灣假日／補班日）、`weather_client.py`（Open-Meteo，預設新竹市 `24.8138, 120.9675`）、`rules_engine.py` |
| `src/drive_shoes_loader.py` | 備用工具 | 舊版 Google Drive 鞋款匯入工具 |
| `daily_job.py` | 排程入口 | 每日抓昨日 Garmin 數據，遇 0 步自動嘗試 Android 備援 |
| `web_server.py` | 表現層（API） | HTTP 伺服器（`WEB_GUI_HOST` 預設 `127.0.0.1`、`WEB_GUI_PORT` 預設 `8502`）；內建 `garmin_data/` 與 `android_data/` 記憶體簽章快取（採單次目錄 `stat().st_mtime_ns` 並快取 `garmin_meta`，免每次掃描 2,300+ 檔；寫入 API 透過 `_invalidate_data_caches()` 主動失效）與 HTTP `gzip` 壓縮回應；管理 `data/settings.json`；日誌採 `RotatingFileHandler` 寫入 `logs/daily_job.log`（大量補齊僅寫 `range=` 摘要） |
| `web/index.html` | 表現層（UI） | Garmin 原廠風格 RWD 單頁儀表板（7 分頁、共用語意圖表色譜、統一 `--radius-sm / --radius / --radius-pill` 圓角變數、3 級提示排版系統（`.hint-text` 靜態說明／`.callout-info` 左藍條引導／`.callout-warn` 左橘條警示／`.manual-steps-box` 左強調邊框）與 `renderSourceBadge()` 來源標籤元件、深／亮色高對比模式且圖表採 Lazy render 切換無 lag、零 Emoji、`minmax(0, 1fr)` 手機版排版）；左上角顯示 `web/icon.svg`（智慧手錶置中跑鞋 Logo）＋`GARGO`（`GAR` 取 Garmin 藍、`GO` 取 Google 藍 `#4285F4`／紅 `#EA4335`）；首頁拆分為固定「今日聚焦」（恢復度／7 日目標環／前日摘要／7 日平均／GitHub 風格近一年滾動活動熱力圖（右側直式年份快捷欄 `#heatmapYearRail`，手機自動改橫排滑動），支援點擊格子檢視分類摘要（`身體 / 鞋款 / 環境` 三欄卡片）並一鍵「前往編輯」跳轉至 `#log`，下方附 `Languages` 風格資料來源**分段水平比例條**（`#heatmapSourceBar`）與 `Contribution activity` 風格**穿鞋時間軸＋佔比長條**（`#heatmapActivityTimeline`，點擊鞋名可直接編輯））與動態「區間統計總覽」（`當日 / 7 天 / 14 天 / 30 天` 切換，頂部整合 GitHub `Insights Pulse` 風格 `#focusPulseWrap` 一體成型總覽盒＋雙進度條＋4 等分數字格＋一句話區間摘要與 Top 5 穿鞋直條卡，下方接環狀指標、KPI 總覽與 8 張 4×2 關鍵分析指標，預設 `週（7 天）`）；全域統計區間預設 `7d`（近 7 天，避免一次繪製數千天圖表吃資源），且 `#charts` 與 `#analysis` 明確以徽章區分 `隨區間聯動`、`全期累積` 與 `固定週期對照`；全域 `.pill-group` 於手機版採單排橫滑不換行，`#trendGroupPills` 參考 Garmin 官網改為底線分頁列；今日聚焦標題列（`.focus-head-controls`）於手機版改為上下堆疊並維持 `當日 / 7 天 / 14 天 / 30 天` 單排等寬，每日目標環（`.goal-week-rings`）改為支援**左右滑動的近 30 天橫向捲動列**（手機版可視區固定顯示 7 顆、桌機可橫滑／觸控板瀏覽，附 `MM/DD` 短日期且點選日期不再跳動視窗），並支援 `manual_google_fit.csv` 備援回填（藍 Garmin／綠 手動／橘 Android），區間 KPI 卡（`#kpiSection`）於手機版採緊湊 2×2 排版；月曆參考 Google 日曆風格（今日圓形藍底、假日青綠膠囊、鞋款圓角膠囊標籤與 3 色來源圓點），手機版改用單字星期、`k` 千步縮寫、小水滴雨天圖示與放寬卡片寬度（`.cal-card`）；待選鞋日期清單內建範圍篩選器（`30 天 / 90 天 / 1 年 / 全部`，預設 `30 天`）；鞋款累積里程採細分生命週期色階（庫存虛線靛紫／磨合 0-10% 藍／黃金 10-40% 翠綠／穩定 40-65% 青綠／衰敗 65-85% 橘黃／警戒過期 ≥85% 紅／淘汰淡灰）並附色票圖例；分類篩選 `#shoeFilterPills` 於手機版參考 Garmin 官網風格改為「圖示上／文字下＋藍底線」滿版橫滑列；鞋墊總覽（`.insoles-table-wrap`）於手機版自動轉為卡片式排版避免欄位裁切；表單 `.form-grid` 於窄螢幕改為單欄避免下拉截斷；裝備分析頂部 4 張洞察卡顯示 Top 3 排行，並新增「上下樓與鞋款負荷分析」（`stairsByShoeChart` + 含鞋底特性／每萬步爬升表格）；`.stairs-table-wrap` 與 `.shoe-stats-wrap` 於手機版自動轉為雙欄卡片式排版避免欄位裁切；支援過去日期手動補登／修改 Google Fit 5 欄位（`.manual-steps-grid` 桌機 5 欄／手機 3 欄緊湊排版，並明確標示來源為 `手動補登`、`Takeout 匯入` 或 `尚未建檔`）；雙來源比較表（`.sc-table-wrap`）手機版緊湊不裁切，僅於兩邊皆 `> 0` 時計算差值，並統一來源標籤（`Garmin` / `手動補登` / `Google Fit` / `待補`）；歷史紀錄表（`.history-table-wrap`）同步使用 `renderSourceBadge()`，於手機版自動轉為卡片式排版並將篩選列整齊排成 3 列，內建日期範圍（預設 `30d`）、來源與鞋款篩選器，超載篩選按鈕文字隨 `daily_overload_steps` 動態更新；頁尾採 Garmin 風格深黑導覽列（`.site-footer`） |
| `web/css/styles.css` | 表現層（樣式） | 由 `web/index.html` 抽離之獨立樣式表（1,946 行，含深／亮色變數、RWD、雙欄篩選抽屜、價格階梯圖、Garmin 頁尾與手機版卡片式表格，由 `web_server.py` 支援 `gzip` 輸出） |
| `web/icon.svg` / `web/manifest.json` | PWA 資源 | 智慧手錶（彩虹 7 色漸層錶環）置中天藍跑鞋向量圖示與 Web App Manifest（名稱 `GarGo · Gear Analytics`、`standalone`） |
| `Dockerfile` / `docker-compose.yml` | 部署層 | Synology NAS Container Manager 輕量映像（採用不含 `streamlit` 的 `requirements-web.txt`），掛載 `data/`、`logs/`、`.env:ro`、`garmin_tokens/` 與 `./web:/app/web:ro` |
| `scripts/register_windows_task.ps1` | 排程腳本 | 透過 `schtasks` 註冊每日定時執行 `daily_job.py` |
| `scripts/deploy_nas.bat` | 部署腳本 | （`.gitignore` 排除）透過 SMB 僅同步程式碼至 NAS，絕不覆蓋 `data/`、`logs/`、`.env`、`garmin_tokens/` |

### `web_server.py` API 端點
- `GET`：`/`、`/index.html`、`/css/*`、`/js/*`（含 `gzip`）、`/icon.svg`、`/manifest.json`、`/api/shoe-image/<filename>`（讀取 `data/shoes_images/` 本機鞋照）、`/api/data`、`/api/logs`（最後 200 行）、`/api/holidays?year=YYYY`
- `POST`：`/api/log`（支援 `manual_steps / manual_distance_km / manual_heart_points / manual_kcal / manual_active_min`；無真實 Garmin 步數時僅於前端有實際編輯（`dirty` 旗標）且數值與既有 Takeout 資料不同時，才另存至 `manual_google_fit.csv` 與 fallback JSON，避免單純選鞋存檔誤將 Takeout 轉標為手動補登；**`date >= today` 強制回傳 HTTP `400` 禁止手補**）、`/api/android/batch-upsert`（多日批次寫入 `manual_google_fit.csv`，略過今日／未來）、`/api/toggle-status`、`/api/shoe/add`、`/api/shoe/update`、`/api/insole/status`、`/api/settings/save`（更新 `data/settings.json` 非機密參數）、`/api/sync-garmin`（上限 180 天 + `skip_existing`）、`/api/sync-android`、`POST /api/sync-drive`（備用）

---

## 5. 資料模型規格

### 5.1 `data/shoes_master.csv`（18 欄位）
- `shoe_id, brand, model, variant, slot, insole, max_steps_limit, start_date, total_steps, status, daily_steps_limit, waterproof, default_insole_id, cost, replaces_shoe_id, retired_date, series, retire_reason`
- `shoe_id` 採 **4 碼**內部主鍵（`A010`、`B010`…，`HOME` 維持不變）；介面優先顯示 `brand model variant`。
- `retired_date`：選填，退役／報廢日期；「每日選鞋」下拉會直接隱藏 `date < start_date` 或 `date > retired_date` 之鞋款（保留 `HOME` 與該日既有紀錄），且 `/api/log` 後端同步卡控回傳 HTTP `400`。
- `series`：選填，系列群組／姐妹鞋名稱（支援跨品牌同型歸類，如 `A040 / A050 / A120 / O020` 歸為 `ASICS 復古板鞋`）；`#shoeLineageCard` 優先依 `series` 分組並顯示合計步數與價格，鞋款卡片同步顯示群組標籤，編輯視窗支援 `#mShoeSeries` 輸入與既有系列自動建議。
- 陳化與環境／負荷／痛點健康度折算：現役鞋款健康度（`remainPct`）以里程為主，並加計持有超過 2 年之陳化扣減 `agePenalty = min(20, (ageYears - 2) / 8 × 20)`（滿 3 年 `−2.5%`、滿 5 年 `−7.5%`、滿 10 年封頂 `−20%`）、雨天損耗 `rainPenalty = min(5, rainDays × 0.5)`（降雨 `≥ 60%`）、高負荷／樓層 `loadPenalty = min(5, heavyDays × 0.3)`（`≥ 15,000` 步或上樓 `≥ 10` 層）及痛點回饋 `painPenalty = min(8, painDays × 2)`（含 `疼痛 / (明顯) / (劇痛)`），同步反映於電池格水位、懸停明細與生命週期色階。
- `replaces_shoe_id`：選填，記錄此雙接替之前代 `shoe_id`；鞋款卡片自動顯示 `前代 / 後繼` 標籤與**陳化風險徽章**（非退役且距 `start_date` 滿 `3–4.9` 年標橘、`≥ 5` 年標紅，提醒檢查中底硬化／脫膠），且「鞋款總覽」支援雙欄多條件篩選抽屜（`hasSoleTrait()` 自動忽略 `無/非/沒` 否定詞如 `無緩震與足弓支撐`）、底部同時提供樹狀「世代接替族譜」、`BASIC → HIGH`「價格定位階梯圖」、ASICS 風格「鞋底特性 → `└` 子系列」分類樹，以及自動偵測之「同品牌系列家族」（可透過 `#lineageSortSelect` 切換 `狀態 / 日期 / 步數 / 價格 / 編號` 排序，點擊節點可直接編輯）；支援 `列表 / 格狀` 切換（預設 `列表`；有補本機鞋照時可切 `格狀` 雙欄瀏覽）與選填本機鞋照 `data/shoes_images/<shoe_id>.png|jpg|webp`（已列入 `.gitignore`）。
- `variant`：分支／版本（如 `ATC`、`PLATINUM`、`Gore-tex`、`Sportswear`、`奧運限定版`）。
- 退役去向 `retire_reason`（選填，與 `slot` 鞋種徹底分離）：`光榮除役`（正常耗盡，計入花費與耐用度）、`捐出 / 售出`（中途釋出，計入實際支出但與正常壽命區隔）、`試穿退貨`（已退款，自動排除於持有成本與總花費統計之外）。
- `cost`：購入價格（NT$，遺忘舊鞋填 `0` 不參與平均與每萬步成本計算）。
- `slot`：統一為 **`主分類 / 輔助說明`**；主分類精簡為 5 大類（`運動跑鞋 / 越野跑鞋 / 休閒板鞋 / 重機車靴 / 休閒皮靴`），退役原因為 `光榮除役 / 久穿不合捐出 / 試穿退貨`；輔助特性（`支撐 / 緩震 / 彈力 / 越野 / 防碾`、`真皮/皮革 / 麂皮 / 假皮`、`關節保護 / 打檔片`）與 `/` 後備註並存，不增開稀疏欄位。
- `status`：`active`（現役）/ `stock`（庫存）/ `retired`（已退役）；`HOME` 不計入鞋款總覽卡片、品牌佔比與壽命統計。

### 5.2 `data/insoles_master.csv`（5 欄位）
- `insole_id, insole_name, total_steps, status, notes`（8 款鞋墊樣式，含雙層疊加組合 `I05`～`I07`；`I00` 原廠鞋墊不跨鞋累加，已淘汰款式自每日選鞋下拉排除）。

### 5.3 `data/daily_log.csv`（16 欄位）
- `date, shoe_id, insole_id, steps, distance_km, floors_ascended, floors_descended, activities_count, garmin_gear, is_overload, decision_rule, morning_rain_prob, confirmed, source, device_name, notes`
- 同日更新時先扣回舊紀錄步數（實體鞋與非 `I00` 鞋墊）再重新累加；`notes` 支援情境與體感快選標籤（`輕鬆 / 剛好 / 痠痛 / 出國 / 國內旅遊 / 出差 / 展覽 / 重機騎乘 / 跑步比賽`；分析頁相容舊紀錄之 `商務出差`／`展覽久站` 自動歸入 `出差 / 展覽`）。

### 5.4 `data/settings.json`（非機密個人化參數）
- 設定頁依語意分為三組排版：`警戒與超載`（2 欄）、`恢復度計算（前日負荷 × 睡眠）`（桌機 4 欄／平板 2×2／手機 1 欄）、`裝置顯示名稱`（獨立一列）；「系統執行日誌」（`.sys-log-table-wrap`）於手機版轉為雙列卡片式顯示，卡片副標（`.card-header .section-meta`）固定為 `block` 避免行內 `<code>` 垂直斷欄；頁面底部提供 GitHub 風格 **Danger Zone**（強制覆寫重抓近 7 天 Garmin、重設 `settings.json` 為預設值、清除瀏覽器 `garmin_shoe_*` 介面偏好，皆附二次確認）。
- `daily_overload_steps`（預設 `15000`）、`shoe_limit_warn_pct`（預設 `80`）
- `load_low_steps`（預設 `8000`，`× 0.8`）、`load_high_steps`（預設 `15000`，`× 0.5`）
- `sleep_good_hours`（預設 `7.0`，`× 1.0`）、`sleep_warn_hours`（預設 `6.0`，`× 0.85`）
- `android_device_name`（預設 `"Android Phone"`，用於 Google Fit 備援與手動補登之裝置顯示名稱）

---

## 6. 關鍵演算法規格

### 6.1 今日恢復度與動態建議步數上限
```text
今日恢復度 (%) = 前日負荷係數 × 睡眠係數 × 100
今日建議上限   = 基準上限（體感動態調整） × 前日負荷係數 × 睡眠係數
```
- **基準上限**：初始取 `daily_steps_limit`（為 `0` 則取實測最高步數）；有 `剛好` 紀錄時取中位數；有 `輕鬆` 紀錄且 `≥ 基準 × 0.85` 時上修；有 `痠痛` 紀錄時下修至 `min(痠痛步數) × 0.9`。
- **前日負荷係數**：依前一日步數（`< load_low_steps` → `1.0`、`load_low ~ load_high` → `0.8`、`≥ load_high_steps` → `0.5`）。
- **睡眠係數**：依當日 Garmin 睡眠資料（`≥ sleep_good_hours` 或分數 `≥ 80` → `1.0`、`≥ sleep_warn_hours` 或分數 `≥ 65` → `0.85`、其餘 → `0.7`；無資料時不打折 `1.0`）。

### 6.2 公開程式碼隔離與 Synology NAS 部署規範
- `.gitignore` 排除 `.env`、`.garminconnect/`、`garmin_tokens/`、`logs/`、`*.bak`、`*.backup.csv`、`data/garmin_data/`、`data/android_data/`、`data/*.csv`、`data/*.json`（僅保留 `data/*.example.csv`）。
- **Synology NAS 已實測部署驗證**（Container Manager / Docker Compose）：
  - 掛載路徑 `/volume1/docker/garmin-shoe-tracker/{data,logs,.env,garmin_tokens}`；啟動前須先確保 **`logs/` 目錄已存在**（`mkdir -p logs`），避免 Synology Docker `Bind mount failed`。
  - `.env` 勿覆寫為 Windows `GARMIN_TOKENSTORE` 路徑，讓容器內自動對應 `/root/.garminconnect`。
  - 每日自動抓取透過 **DSM 任務排程表（`root` / `08:30`）** 執行 `docker exec garmin-shoe-tracker python daily_job.py`（自動抓 Garmin 含睡眠，0 步或缺檔時自動走 `ANDROID_STEPS_URL` / `data/android_data/` 備援，並寫入 `logs/daily_job.log`）。
  - **SSH 僅供部署排查臨時開啟**（安全性「中」即可），完成後建議關閉；`web_server.py` 無內建帳密登入，外網連線應透過 **Tailscale** 或具驗證機制之反向代理，嚴禁直接對公網開放 `8502` Port。
