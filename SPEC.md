# 系統規格書 (SPEC.md) — GaGo（`garmin-shoe-tracker`）

- **品牌顯示名稱**：GaGo（`GA`rmin + `GO`ogle）
- **專案／倉庫名稱**：`garmin-shoe-tracker`
- **專案路徑**：`C:\Users\Figno\.gemini\antigravity\scratch\garmin-shoe-tracker`
- **最後更新**：2027-01-01

---

## 1. 專案概述與核心目標

本系統採用務實二層輕量架構（表現層與資料／收集層分離，無資料庫引擎，採本機 CSV + JSON 儲存；個人資料已完整透過 `.gitignore` 與公開程式碼隔離）：
1. **Garmin 每日與歷史數據收集**：透過 `src/fetch_garmin.py` 與每日排程 `daily_job.py` 抓取步數、距離、樓層、卡路里、靜止心率、身體電量、壓力、**睡眠（時數／分數／深睡／REM）**與活動／Gear，存至 `data/garmin_data/`。
2. **Android（Google Fit）歷史與備援**：透過 `src/android_fallback.py` 讀取 `ANDROID_STEPS_URL` 或 `data/android_data/`（彙總 Google Takeout），於 Garmin 缺檔或 `total_steps == 0` 時補齊並標記 `source: "android_google_fit"`。
3. **實體鞋 × 鞋墊雙主檔與 Garmin 原廠風 Web GUI**：提供 **7 個 SPA 分頁**（`今日聚焦 / 每日選鞋 / 數據趨勢 / 裝備分析 / 鞋款總覽 / 歷史紀錄 / 設定`），支援手機瀏覽、Synology NAS Docker 部署、台灣與日本全區域天氣查詢、台灣國定假日高亮、動態建議步數上限、持有成本分析及 Web 端個人化參數設定。

---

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
| `src/fetch_garmin.py` | 資料收集層 | `login_garmin()` 支援 `~/.garminconnect` Token 快取；呼叫 `get_sleep_data()` 抓取 `sleep_hours / sleep_score / deep_sleep_hours / rem_sleep_hours`；支援批量回補、`--delay`、`--skip-existing`、`--demo` |
| `src/android_fallback.py` | 資料收集層 | 解析 Google Fit / Takeout / Sheets（`steps, distance_km, total_kcal, active_min, heart_points`）；僅於 Garmin 缺檔或 0 步時補齊 |
| `src/shoe_store.py` | 資料存取層 | 管理 `shoes_master.csv`（14 欄）、`insoles_master.csv`、`daily_log.csv`；支援 `add_shoe()`、`update_shoe()`（含 `variant / cost / start_date`）、`update_insole_status()`、`I00` 不跨鞋累加與 `HOME` 無鞋墊防呆 |
| `src/optional_rules/` | 選用規則層 | `tw_calendar.py`（台灣假日／補班日）、`weather_client.py`（Open-Meteo，預設新竹市 `24.8138, 120.9675`）、`rules_engine.py` |
| `src/drive_shoes_loader.py` | 備用工具 | 舊版 Google Drive 鞋款匯入工具 |
| `daily_job.py` | 排程入口 | 每日抓昨日 Garmin 數據，遇 0 步自動嘗試 Android 備援 |
| `web_server.py` | 表現層（API） | HTTP 伺服器（`WEB_GUI_HOST` 預設 `127.0.0.1`、`WEB_GUI_PORT` 預設 `8502`）；管理 `data/settings.json`；日誌採 `RotatingFileHandler` 寫入 `logs/daily_job.log`（大量補齊僅寫 `range=` 摘要） |
| `web/index.html` | 表現層（UI） | Garmin 原廠風格 RWD 單頁儀表板（7 分頁、共用語意圖表色譜、深／亮色高對比模式、零 Emoji、`minmax(0, 1fr)` 手機版排版） |
| `Dockerfile` / `docker-compose.yml` | 部署層 | Synology NAS Container Manager 輕量映像（採用不含 `streamlit` 的 `requirements-web.txt`），掛載 `data/`、`logs/`、`.env:ro` 與 `garmin_tokens/` |
| `scripts/register_windows_task.ps1` | 排程腳本 | 透過 `schtasks` 註冊每日定時執行 `daily_job.py` |

### `web_server.py` API 端點
- `GET`：`/`、`/index.html`、`/icon.svg`、`/manifest.json`、`/api/data`、`/api/logs`（最後 200 行）、`/api/holidays?year=YYYY`
- `POST`：`/api/log`（Garmin 缺檔時可採 Google Fit 記帳）、`/api/toggle-status`、`/api/shoe/add`、`/api/shoe/update`、`/api/insole/status`、`/api/settings/save`（更新 `data/settings.json` 非機密參數）、`/api/sync-garmin`（上限 180 天 + `skip_existing`）、`/api/sync-android`、`POST /api/sync-drive`（備用）

---

## 5. 資料模型規格

### 5.1 `data/shoes_master.csv`（14 欄位）
- `shoe_id, brand, model, variant, slot, insole, max_steps_limit, start_date, total_steps, status, daily_steps_limit, waterproof, default_insole_id, cost`
- `shoe_id` 採 **4 碼**內部主鍵（`A010`、`B010`…，`HOME` 維持不變）；介面優先顯示 `brand model variant`。
- `variant`：分支／版本（如 `ATC`、`PLATINUM`、`Gore-tex`、`Sportswear`、`奧運限定版`）。
- `cost`：購入價格（NT$，遺忘舊鞋填 `0` 不參與平均與每萬步成本計算）。
- `slot`：統一為 **`主分類 / 輔助說明`**；主分類精簡為 5 大類（`運動跑鞋 / 越野跑鞋 / 休閒板鞋 / 重機車靴 / 休閒皮靴`），退役原因為 `光榮除役 / 久穿不合捐出 / 試穿退貨`；輔助特性（`支撐 / 緩震 / 彈力 / 越野 / 防碾`、`真皮/皮革 / 麂皮 / 假皮`、`關節保護 / 打檔片`）與 `/` 後備註並存，不增開稀疏欄位。
- `status`：`active`（現役）/ `stock`（庫存）/ `retired`（已退役）；`HOME` 不計入鞋款總覽卡片、品牌佔比與壽命統計。

### 5.2 `data/insoles_master.csv`（5 欄位）
- `insole_id, insole_name, total_steps, status, notes`（8 款鞋墊樣式，含雙層疊加組合 `I05`～`I07`；`I00` 原廠鞋墊不跨鞋累加，已淘汰款式自每日選鞋下拉排除）。

### 5.3 `data/daily_log.csv`（16 欄位）
- `date, shoe_id, insole_id, steps, distance_km, floors_ascended, floors_descended, activities_count, garmin_gear, is_overload, decision_rule, morning_rain_prob, confirmed, source, device_name, notes`
- 同日更新時先扣回舊紀錄步數（實體鞋與非 `I00` 鞋墊）再重新累加；`notes` 支援情境與體感快選標籤（`輕鬆 / 剛好 / 痠痛 / 出國 / 國內旅遊 / 展覽久站 / 重機騎乘 / 跑步比賽 / 商務出差`）。

### 5.4 `data/settings.json`（非機密個人化參數）
- `daily_overload_steps`（預設 `15000`）、`shoe_limit_warn_pct`（預設 `80`）
- `load_low_steps`（預設 `8000`，`× 0.8`）、`load_high_steps`（預設 `15000`，`× 0.5`）
- `sleep_good_hours`（預設 `7.0`，`× 1.0`）、`sleep_warn_hours`（預設 `6.0`，`× 0.85`）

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
