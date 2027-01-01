# Garmin 用鞋分析系統 (Garmin Shoe Tracker)

個人運動鞋履里程追蹤與分析工具，整合「Garmin Connect 每日數據收集（含睡眠）」、「Google Fit (Android) 歷史與備援資料」、「實體鞋與鞋墊雙主檔追蹤」、「台灣／日本全區域天氣紀錄」與「Garmin 原廠風格 Web GUI（支援手機瀏覽與 Synology NAS Docker 部署）」。

---

## 核心功能

1. **Garmin 每日與批量數據收集** (`src/fetch_garmin.py` / `daily_job.py`)
   - 抓取總步數、距離、樓層、卡路里、靜止心率、身體電量、壓力、**睡眠（總時數、分數、深睡、REM）**與活動明細（含步頻與 Garmin Gear）。
   - 支援本地 Token 快取（預設 `~/.garminconnect`）、`--days` / `--start-date` / `--end-date` 批量回補、`--delay` 請求間隔、`--skip-existing` 斷點續抓與 `--demo` 模擬數據模式。
2. **Android（Google Fit）歷史與備援** (`src/android_fallback.py`)
   - 支援讀取 `ANDROID_STEPS_URL`（Google Sheets / Drive）與本機 `data/android_data/`（彙總 Google Takeout：`steps, distance_km, total_kcal, active_min, heart_points`）。
   - 僅於 Garmin 缺檔或 `total_steps == 0` 時補齊並標記 `source: "android_google_fit"`，絕不覆蓋有效手錶數據；僅有 Google Fit 的日期也可直接選鞋儲存。
3. **Web GUI（`web_server.py` + `web/index.html`）**
   - 採 Garmin 原廠風格、**共用語意圖表色譜**（主藍／輔靛／琥珀橘／警示紅）、支援深／亮色自動偵測（明亮模式強化卡片邊界對比）與零 Emoji。
   - **7 個 SPA 分頁**：
     - **今日聚焦**：`今日恢復度`（前日負荷 × 睡眠係數）、`日 / 週 / 月` 環狀指標（含睡眠細項）、Google Fit 7 天迷你雙環列、同步聯動的區間 KPI 與關鍵分析指標。
     - **每日選鞋**：分組年月切換器行事曆（台灣六日與國定假日高亮）、單排 7 天橫向滑動打卡條、明確的 `已存檔 / 尚未存檔` 標記、**台灣 4 區（22 縣市）＋日本 7 區（47 都道府縣）** 天氣地點選單（預設自動查詢並依日期記憶地點）、體感／情境一鍵快選標籤（`輕鬆 / 剛好 / 痠痛 / 出國 / 展覽久站 / 重機騎乘 / 跑步比賽 / 商務出差`），以及透明顯示公式的 **動態建議步數上限**。
     - **數據趨勢**：每日步數趨勢與 7 日移動平均、星期平均分布、多週期平均比較（前一日 / 7 / 14 / 30 / 90 天）、Insights 歷史分布，以及可依區間篩選並切換 `步數 / 距離 / 卡路里 / 活動時間` 的 **Garmin vs Google Fit 比較**。
     - **裝備分析**：頂部 4 格分析結論（主力品牌、最能走組合、最划算鞋款、最接近壽命）、最高單日 vs 上限、累積壽命 Top 10、品牌佔比、**裝備關聯分析**（`品牌 / 類型 / 鞋款 × 鞋墊`）、**鞋履持有成本總覽**（月均 / 年化 / 每萬步成本）與 **各鞋款實測表現排行**。
     - **鞋款總覽**：分組左側篩選欄（`狀態` / `鞋種分類` / `特殊材質`）、**剩餘壽命電量格 icon**（依磨耗三段變色與水位填充）、精簡卡片排版、預設收合且保留展開狀態的 **已退役鞋款卡片區**、Web 直接新增／編輯鞋款（品牌與類型下拉＋可新增、分支版本 `variant`、防水勾選、材質勾選 `真皮/皮革 / 麂皮 / 假皮`、鞋底特性 `支撐 / 緩震 / 彈力 / 越野 / 防碾`、價格 `cost` 與購入日期 `start_date`），以及分區可排序的 **鞋墊總覽**。
     - **歷史紀錄**：加高表格視窗，完整顯示日期、品牌型號版本、鞋墊名稱、步數、距離、樓層、天氣、來源／裝置與備註。
     - **設定**：集中管理 Garmin 同步／補抓、Android 備援同步、每週起始日（週一／週日）、**個人化門檻與恢復度參數面板**（存 `data/settings.json`）、同步時間狀態與 **結構化表格日誌檢視**（最新在頂端）。
   - 支援手機版 RWD 兩條線 `=` 漢堡收折選單與 CSS Grid `minmax(0, 1fr)` 對齊排版。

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
| `GARMIN_EMAIL` / `GARMIN_PASSWORD` | Garmin Connect 登入帳密（僅留本機 `.env`，不進網頁表單） | 必填（建立 Token 後優先讀快取） |
| `GARMIN_TOKENSTORE` | 本地驗證 Token 快取目錄 | `~/.garminconnect` |
| `ANDROID_STEPS_URL` / `ANDROID_STEPS_SHEET` | Android 備援步數 Google Sheets 連結與工作表 | 選填（未填則讀 `data/android_data/`） |
| `WEB_GUI_HOST` | `web_server.py` 綁定位址（設 `0.0.0.0` 供手機同 Wi-Fi 瀏覽） | `127.0.0.1` |
| `WEB_GUI_PORT` | `web_server.py` 連接埠 | `8502` |
| `WEATHER_LAT` / `WEATHER_LON` | 預設天氣查詢座標（新竹市） | `24.8138` / `120.9675` |
| `WEATHER_TIMEZONE` / `WEATHER_LOCATION_NAME` | 預設天氣時區與名稱 | `Asia/Taipei` / `Hsinchu` |
| `DAILY_OVERLOAD_STEPS` / `SHOE_LIMIT_WARN_PCT` | 單日超載門檻 / 鞋款壽命警戒百分比（可由網頁「設定」覆寫） | `15000` / `80` |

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

# 補抓近期睡眠資料（不加 --skip-existing 以覆寫舊 JSON）
.venv\Scripts\python.exe -m src.fetch_garmin --days 45 --delay 1.2 --format json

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
    shoes_master.example.csv    # 公開範例模板（14 欄）
    insoles_master.example.csv  # 公開範例模板（5 欄）
    daily_log.example.csv       # 公開範例模板（16 欄）
    shoes_master.csv            # 個人實體鞋主檔（已列入 .gitignore）
    insoles_master.csv          # 個人鞋墊款式主檔（已列入 .gitignore）
    daily_log.csv               # 個人每日用鞋與天氣／來源紀錄（已列入 .gitignore）
    settings.json               # 個人化門檻與恢復度參數（已列入 .gitignore）
    garmin_data/                # Garmin 每日 JSON / CSV（已列入 .gitignore）
    android_data/               # Google Fit Takeout / 匯出 CSV（已列入 .gitignore）
  src/
    fetch_garmin.py             # Garmin Connect 抓取器（含睡眠、批量回補與 device_name）
    android_fallback.py         # Android 備援讀取（steps/distance/kcal/active_min/heart_points）
    drive_shoes_loader.py       # 備用舊版 Google Drive 鞋款匯入工具
    shoe_store.py               # 雙主檔讀寫、新增／編輯鞋款（含 variant / cost / start_date）
    optional_rules/
      tw_calendar.py            # 台灣工作日、六日、國定假日與補班日判斷
      weather_client.py         # Open-Meteo 天氣查詢（預設新竹市）
      rules_engine.py           # 自動輪替選鞋規則（選用）
  web/
    index.html                  # Garmin 原廠風格 RWD 單頁儀表板（7 分頁）
  scripts/
    register_windows_task.ps1   # Windows 工作排程註冊腳本
  .vscode/
    settings.json / launch.json # VS Code 預設 .venv 與 F5 除錯組態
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

1. 將專案放到 NAS 專屬私人資料夾（例如 `\\<NAS-HOST>\docker\garmin-shoe-tracker`，對應 `/volume1/docker/garmin-shoe-tracker`），**排除** `.venv`、`.git`、`__pycache__`、`.vscode`、`logs`，並準備：
   - `.env`（由 `.env.example` 複製填寫；勿寫死 Windows `GARMIN_TOKENSTORE` 路徑，容器內會自動對應 `/root/.garminconnect`）
   - `data/`（複製本機的 `shoes_master.csv`、`insoles_master.csv`、`daily_log.csv`、`settings.json` 及需要保留的 `garmin_data/`、`android_data/`）
   - `garmin_tokens/`（將本機已登入成功的 `~/.garminconnect` 內容複製進來，可避開 NAS 上的 MFA / Cloudflare 驗證）
   - **務必預先建立 `logs/` 目錄**（Synology Docker 不會自動建立不存在的 bind mount 資料夾，否則會出現 `Bind mount failed: .../logs does not exist`）。
2. **啟動容器**（擇一）：
   - **DSM Container Manager**：新增專案 → 路徑選 `/docker/garmin-shoe-tracker` → 使用現有 `docker-compose.yml` 建置並啟動。
   - **SSH（臨時開啟即可，安全性「中」即足夠）**：
     ```bash
     cd /volume1/docker/garmin-shoe-tracker
     mkdir -p logs
     sudo docker compose up -d --build
     ```
   - 啟動後瀏覽 **`http://<NAS-IP>:8502`**（驗證成功後建議順手關閉 DSM 的 SSH 功能）。
3. **每日自動抓取資料（Synology 任務排程表）**：
   - 路徑：**DSM 控制台 → 任務排程表 → 新增 → 排程任務 → 使用者定義的指令碼**
   - 使用者：`root`；排程：每天 **`08:30`**
   - 指令碼：
     ```bash
     docker exec garmin-shoe-tracker python daily_job.py
     ```
   - **自動抓取行為說明**：
     - 透過掛載的 `garmin_tokens/` 自動抓昨日 **Garmin Connect** 步數、距離、樓層、卡路里、心率、身體電量、壓力、**睡眠** 與活動明細。
     - 若昨日 Garmin 缺檔或步數為 `0`，自動嘗試 **Android（Google Fit）備援**（有設 `.env` 的 `ANDROID_STEPS_URL` 即線上讀取 Google Sheets，否則讀 `data/android_data/`）。
     - 執行結果會寫入 `logs/daily_job.log`，存檔後可先手動按一次「執行」，再到網頁「設定 → 系統執行日誌」確認是否成功。
4. **外網安全連線建議**：切勿直接將 `8502` Port 開到公網（Port Forwarding）。建議安裝 **Tailscale**（DSM 套件中心＋手機 App，全程 WireGuard 加密且零公網暴露），或透過 Cloudflare Access / 反向代理搭配驗證機制連線。

---

## VS Code 偵錯

專案已內建 `.vscode/settings.json`（自動鎖定 `.venv` 解譯器與匯入路徑）與 `.vscode/launch.json`（提供 `Web GUI Server`、`Daily Job`、`Fetch Garmin`、`Streamlit App` 等 F5 除錯組態）。
