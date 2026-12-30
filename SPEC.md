# 系統規格書 (SPEC.md) — Garmin 用鞋分析系統

- **專案名稱**：Garmin Shoe Tracker（Garmin 數據收集與個人鞋款追蹤系統）
- **專案路徑**：`C:\Users\Figno\.gemini\antigravity\scratch\garmin-shoe-tracker`
- **最後更新**：2026-12-31

---

## 1. 專案概述與核心目標

本系統採用務實二層輕量架構（表現層與資料／收集層分離，無資料庫引擎，採本機 CSV + JSON 儲存）：
1. **Garmin 每日與歷史數據收集**：透過 `src/fetch_garmin.py` 與每日排程 `daily_job.py` 抓取步數、距離、樓層、卡路里、靜止心率、身體電量、壓力與活動／Gear，存至 `data/garmin_data/`。
2. **Android（Google Fit）歷史與備援**：透過 `src/android_fallback.py` 讀取 `ANDROID_STEPS_URL` 或 `data/android_data/`（已彙總 Google Takeout 2,366 天），於 Garmin 缺檔或 `total_steps == 0` 時補齊並標記 `source: "android_google_fit"`。
3. **實體鞋 × 鞋墊雙主檔與 Garmin 原廠風 Web GUI**：提供 6 個 SPA 分頁（`今日聚焦 / 每日選鞋 / 數據趨勢 / 鞋款總覽 / 歷史紀錄 / 設定`），支援手機同 Wi-Fi 瀏覽、RWD 漢堡收折選單、台灣與日本縣市天氣查詢、台灣國定假日高亮及 Web 端直接新增／編輯鞋款。

---

## 2. 系統架構與資料流

```mermaid
flowchart TD
    Scheduler["Windows Task Scheduler"] --> DailyJob["daily_job.py"]
    DailyJob --> FetchGarmin["src/fetch_garmin.py"]
    DailyJob --> AndroidFB["src/android_fallback.py"]
    FetchGarmin --> GarminJSON["data/garmin_data/ (JSON & CSV)"]
    AndroidFB --> AndroidCSV["data/android_data/ (Takeout CSV)"]

    ShoeStore["src/shoe_store.py"] <--> DataCSV["data/shoes_master / insoles / daily_log"]
    GarminJSON --> WebServer["web_server.py"]
    AndroidCSV --> WebServer
    DataCSV <--> WebServer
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
    Srv->>Store: "add_shoe() / update_shoe()"
    Srv-->>UI: "回傳最新狀態 JSON"
```

---

## 4. 模組與 API 規格總覽

| 檔案 / 路徑 | 層級 | 核心職責 |
| :--- | :--- | :--- |
| `src/fetch_garmin.py` | 資料收集層 | `login_garmin()` 支援 `~/.garminconnect` Token 快取；支援 `--date`、`--days`、`--start-date`、`--end-date`、`--delay`、`--skip-existing`、`--format`、`--demo`；帶入 `source` 與 `device_name` |
| `src/android_fallback.py` | 資料收集層 | 解析 Google Fit / Takeout / Sheets（`steps, distance_km, total_kcal, active_min, heart_points`）；僅於 Garmin 缺檔或 0 步時補齊 |
| `src/shoe_store.py` | 資料存取層 | 管理 `shoes_master.csv`、`insoles_master.csv`、`daily_log.csv`；支援 `add_shoe()`、`update_shoe()`、`update_insole_status()`、`I00` 不跨鞋累加與 `HOME` 無鞋墊防呆 |
| `src/optional_rules/` | 選用規則層 | `tw_calendar.py`（台灣假日／補班日）、`weather_client.py`（Open-Meteo，預設新竹市 `24.8138, 120.9675`）、`rules_engine.py` |
| `src/drive_shoes_loader.py` | 備用工具 | 舊版 Google Drive 鞋款匯入工具（Web 設定頁已移除入口以防誤覆蓋） |
| `daily_job.py` | 排程入口 | 每日抓昨日 Garmin 數據，遇 0 步自動嘗試 Android 備援 |
| `web_server.py` | 表現層（API） | HTTP 伺服器（`WEB_GUI_HOST` 預設 `127.0.0.1`、`WEB_GUI_PORT` 預設 `8502`）；日誌採 `RotatingFileHandler` 寫入 `logs/daily_job.log` |
| `web/index.html` | 表現層（UI） | Garmin 原廠風格 RWD 單頁儀表板（零 Emoji，自動跟隨裝置深／亮色，含漢堡選單與副選項橫向滑動） |
| `scripts/register_windows_task.ps1` | 排程腳本 | 透過 `schtasks` 註冊每日定時執行 `daily_job.py` |

### `web_server.py` API 端點
- `GET`：`/api/data`、`/api/logs`（最後 200 行）、`/api/holidays?year=YYYY`
- `POST`：`/api/log`（Garmin 缺檔時可採 Google Fit 記帳）、`/api/toggle-status`、`/api/shoe/add`、`/api/shoe/update`、`/api/insole/status`、`/api/sync-garmin`（上限 180 天 + `skip_existing`）、`/api/sync-android`、`POST /api/sync-drive`（備用）

---

## 5. 資料模型規格

### 5.1 `data/shoes_master.csv`（12 欄位）
- `shoe_id, brand, model, slot, insole, max_steps_limit, start_date, total_steps, status, daily_steps_limit, waterproof, default_insole_id`
- 編號採 **4 碼**（`A010`、`B010`…，`HOME` 維持不變）；`status` 支援 `active`（現役）/ `stock`（庫存）/ `retired`（已退役）；`HOME` 不計入鞋款總覽卡片、品牌佔比與壽命統計。

### 5.2 `data/insoles_master.csv`（5 欄位）
- `insole_id, insole_name, total_steps, status, notes`（7 款鞋墊樣式；`I00` 原廠鞋墊不跨鞋累加，已淘汰款式自每日選鞋下拉排除）。

### 5.3 `data/daily_log.csv`（16 欄位）
- `date, shoe_id, insole_id, steps, distance_km, floors_ascended, floors_descended, activities_count, garmin_gear, is_overload, decision_rule, morning_rain_prob, confirmed, source, device_name, notes`
- 同日更新時先扣回舊紀錄步數（實體鞋與非 `I00` 鞋墊）再重新累加。

---

## 6. 環境變數（`.env.example`）
- **Garmin**：`GARMIN_EMAIL`、`GARMIN_PASSWORD`、`GARMIN_TOKENSTORE`
- **Android 備援**：`ANDROID_STEPS_URL`、`ANDROID_STEPS_SHEET`
- **Web Server**：`WEB_GUI_HOST`（預設 `127.0.0.1`）、`WEB_GUI_PORT`（預設 `8502`）
- **天氣（預設新竹市）**：`WEATHER_LAT`（`24.8138`）、`WEATHER_LON`（`120.9675`）、`WEATHER_TIMEZONE`（`Asia/Taipei`）、`WEATHER_LOCATION_NAME`（`Hsinchu`）
- **門檻**：`DAILY_OVERLOAD_STEPS`（`15000`）、`SHOE_LIMIT_WARN_PCT`（`80`）、`ALERT_STEPS_THRESHOLD`（`8000`）、`RAIN_PROB_THRESHOLD`（`60`）
