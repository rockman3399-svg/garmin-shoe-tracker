# Garmin 用鞋分析系統 (Garmin Shoe Tracker)

個人運動鞋履里程追蹤與分析工具，整合「Garmin Connect 每日數據收集」、「Google Fit (Android) 歷史與備援資料」、「實體鞋與鞋墊雙主檔追蹤」、「台灣／日本天氣紀錄」與「Garmin 原廠極簡風格 Web GUI（支援手機同 Wi-Fi 瀏覽）」。

---

## 核心功能

1. **Garmin 每日與批量數據收集** (`src/fetch_garmin.py` / `daily_job.py`)
   - 抓取指定日期或區間的總步數、距離、樓層、卡路里、靜止心率、身體電量、壓力與活動明細（含步頻與 Garmin Gear）。
   - 支援本地 Token 快取（預設 `~/.garminconnect`）、`--days` / `--start-date` / `--end-date` 批量回補、`--delay` 請求間隔、`--skip-existing` 斷點續抓與 `--demo` 模擬數據模式。
2. **Android（Google Fit）歷史與備援** (`src/android_fallback.py`)
   - 支援讀取 `ANDROID_STEPS_URL`（Google Sheets / Drive）與本機 `data/android_data/`（已彙總 Google Takeout 2,366 天：`steps, distance_km, total_kcal, active_min, heart_points`）。
   - 僅於 Garmin 缺檔或 `total_steps == 0` 時補齊並標記 `source: "android_google_fit"`，絕不覆蓋有效手錶數據；僅有 Google Fit 的日期也可直接選鞋儲存。
3. **Web GUI（`web_server.py` + `web/index.html`）**
   - 採 Garmin 原廠極簡風格（支援系統深／亮色自動偵測與零 Emoji），6 個 SPA 分頁：
     - **今日聚焦**：`日 / 週 / 月` 環狀指標、Google Fit 7 天迷你雙環列、前一日與過去 7 天摘要。
     - **每日選鞋**：極簡每月行事曆（含年份／月份快速選單、台灣六日與國定假日高亮、來源藍／橘圓點、下雨標記）、單排 7 天橫向滑動打卡條、鞋款＋鞋墊＋全台灣 22 縣市與日本 17 城市天氣地點選單。
     - **數據趨勢**：步數趨勢與 7 日移動平均、星期平均分布、最高單日 vs 自覺上限、壽命 Top 10、品牌佔比（排除 `HOME`）、多週期平均對照表與柱狀圖（7/14/30/90 天）、Insights 分布圖、Garmin vs Google Fit 並排比較與差值著色。
     - **鞋款總覽**：左側分類側欄（手機可左右滑動）、狀態分區（現役 / 庫存 / 已退役）與排序、Web 直接新增／編輯鞋款（含 4 碼自動編號與預設搭配鞋墊自動帶入）、鞋墊總覽與狀態切換（`I00` 原廠不跨鞋累加）。
     - **歷史紀錄**：完整顯示日期、鞋款、鞋墊、步數、距離、樓層、天氣、來源／裝置與備註。
     - **設定**：集中管理 Garmin 同步／補抓、Android 備援同步、每週起始日（週一／週日）、各來源同步時間狀態與唯讀 `logs/daily_job.log` 日誌檢視。
   - 支援手機版 RWD 兩條線 `=` 漢堡收折選單與副選項橫向滑動。

---

## 快速開始

### 1. 建立 Python 虛擬環境與安裝套件

```powershell
python -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements.txt
copy .env.example .env
copy data\shoes_master.example.csv data\shoes_master.csv
copy data\insoles_master.example.csv data\insoles_master.csv
copy data\daily_log.example.csv data\daily_log.csv
```

### 2. 環境變數設定 (`.env`)

| 變數名稱 | 說明 | 預設值 |
| :--- | :--- | :--- |
| `GARMIN_EMAIL` / `GARMIN_PASSWORD` | Garmin Connect 登入帳密 | 必填（建立 Token 後優先讀快取） |
| `GARMIN_TOKENSTORE` | 本地驗證 Token 快取目錄 | `~/.garminconnect` |
| `ANDROID_STEPS_URL` / `ANDROID_STEPS_SHEET` | Android 備援步數 Google Sheets 連結與工作表 | 選填（未填則讀 `data/android_data/`） |
| `WEB_GUI_HOST` | `web_server.py` 綁定位址（設 `0.0.0.0` 供手機同 Wi-Fi 瀏覽） | `127.0.0.1` |
| `WEB_GUI_PORT` | `web_server.py` 連接埠 | `8502` |
| `WEATHER_LAT` / `WEATHER_LON` | 預設天氣查詢座標（新竹市） | `24.8138` / `120.9675` |
| `WEATHER_TIMEZONE` / `WEATHER_LOCATION_NAME` | 預設天氣時區與名稱 | `Asia/Taipei` / `Hsinchu` |
| `DAILY_OVERLOAD_STEPS` / `SHOE_LIMIT_WARN_PCT` | 單日超載門檻 / 鞋款壽命警戒百分比 | `15000` / `80` |

### 3. 啟動 Web GUI

```powershell
# 雙擊 open_web_gui.bat，或直接執行：
.venv\Scripts\python.exe web_server.py
```
- 本機網址：`http://localhost:8502`
- 若 `.env` 設 `WEB_GUI_HOST=0.0.0.0`，啟動時會自動印出同 Wi-Fi 手機連線網址（如 `http://192.168.0.x:8502`）。

---

## 常用 CLI 指令

```powershell
# 抓取今日 Garmin 數據（首次登入需完成 MFA，之後自動快取 Token）
.venv\Scripts\python.exe -m src.fetch_garmin --format both

# 批量回補歷史 Garmin 數據（建議單次 30~90 天，已抓過自動跳過）
.venv\Scripts\python.exe -m src.fetch_garmin --days 90 --delay 1.2 --skip-existing --format both
.venv\Scripts\python.exe -m src.fetch_garmin --start-date 2026-10-03 --end-date 2026-12-31 --delay 1.2 --skip-existing --format both

# 每日排程收集昨日 Garmin 數據（無步數自動以 Google Fit 備援）
.venv\Scripts\python.exe daily_job.py

# 註冊 Windows 每日定時排程（預設 08:30）
powershell -ExecutionPolicy Bypass -File .\scripts\register_windows_task.ps1
```

---

## 專案目錄結構

```text
garmin-shoe-tracker/
  data/
    shoes_master.csv            # 實體鞋主檔（4 碼編號 A010/B010...，含 HOME 與 default_insole_id）
    insoles_master.csv          # 鞋墊款式主檔（7 款，I00 原廠不跨鞋累加）
    daily_log.csv               # 每日用鞋與天氣／來源紀錄（16 欄）
    garmin_data/                # Garmin 每日 JSON / CSV（已列入 .gitignore）
    android_data/               # Google Fit Takeout / 匯出 CSV（已列入 .gitignore）
  src/
    fetch_garmin.py             # Garmin Connect 抓取器（含批量回補與 device_name）
    android_fallback.py         # Android 備援讀取（支援 steps/distance/kcal/active_min/heart_points）
    drive_shoes_loader.py       # 備用舊版 Google Drive 鞋款匯入工具
    shoe_store.py               # 雙主檔讀寫、新增／編輯鞋款與鞋墊狀態管理
    optional_rules/
      tw_calendar.py            # 台灣工作日、六日、國定假日與補班日判斷
      weather_client.py         # Open-Meteo 天氣查詢（預設新竹市）
      rules_engine.py           # 自動輪替選鞋規則（選用）
  web/
    index.html                  # Garmin 原廠風格 RWD 單頁儀表板
  scripts/
    register_windows_task.ps1   # Windows 工作排程註冊腳本
  .vscode/
    settings.json / launch.json # VS Code 預設 .venv 與 7 組 F5 除錯組態
  daily_job.py                  # 每日排程入口
  web_server.py                 # 本地 HTTP 伺服器（含 RotatingFileHandler 日誌）
  app.py                        # Streamlit 儀表板入口（選用）
  open_web_gui.bat              # 啟動 web_server.py 批次檔
  Dockerfile / docker-compose.yml / .dockerignore  # Synology NAS / Docker 部署檔
  requirements.txt / requirements-web.txt          # 完整套件與輕量 Web 套件清單
  README.md / SPEC.md / .env.example
```

---

## Synology NAS 部署（Container Manager / Docker）

1. 將專案放到 NAS（例如 `/volume1/docker/garmin-shoe-tracker`），並準備：
   - `.env`（由 `.env.example` 複製填寫）
   - `data/`（複製本機的 `shoes_master.csv`、`insoles_master.csv`、`daily_log.csv` 及需要保留的 `garmin_data/`、`android_data/`）
   - `garmin_tokens/`（直接把本機已登入成功的 `~/.garminconnect` 內容複製進來，可避開 NAS 上的 MFA / Cloudflare 驗證）
2. 在 Container Manager 建立專案並啟動 `docker-compose.yml`（或 SSH 執行 `docker compose up -d --build`）。
3. 啟動後瀏覽 `http://<NAS-IP>:8502`。
4. 每日自動同步可在 DSM「任務排程表」新增每日排程，執行：
   ```bash
   docker exec garmin-shoe-tracker python daily_job.py
   ```

---

## VS Code 偵錯

專案已內建 `.vscode/settings.json`（自動鎖定 `.venv` 解譯器與匯入路徑）與 `.vscode/launch.json`（提供 `Web GUI Server`、`Daily Job`、`Fetch Garmin`、`Streamlit App` 等 F5 除錯組態）。
