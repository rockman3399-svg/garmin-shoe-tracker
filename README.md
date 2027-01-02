# GarGo · Gear Analytics (`garmin-shoe-tracker`)

專注於 **「鞋款 × 鞋墊 × 生理適應性」** 的分析工具——目的**不是**取代 Garmin Connect 做日常健康管理，而是整合 **Garmin Connect（含睡眠與生理指標）**、**Google Fit (Android) 歷史與備援** 及 **鞋款 × 鞋墊雙主檔**，找出每一雙鞋搭配不同鞋墊與活動量下，對身體負擔最低、隔日恢復最穩的組合。

> 支援手機主畫面 PWA 圖示與 Synology NAS Docker 部署；完整架構圖、欄位規格、API 端點與演算法公式請見 [SPEC.md](SPEC.md)。

---

## 核心功能

- **鞋款 × 隔日生理恢復適應性**：配對穿著日 `D` 與隔日 `D+1` 的 Garmin 數據（含 `HOME` 居家基準列），量化各鞋款＋主要鞋墊在 `全部 / ≥ 8,000 / ≥ 12,000 步` 負荷下的 **隔日 Δ 靜止心率、Δ 平均壓力、Δ 睡眠分數與平均充電**。
- **雙來源數據整合**：自動抓取 Garmin Connect（步數與動態目標、距離、樓層與上樓目標、心率、身體電量、壓力、睡眠與睡眠需求 `sleep_goal_hours`、活動）；缺檔或 0 步時自動由 Google Fit 補齊，絕不覆蓋手錶數據。**過去日期**無 Garmin 步數時，可直接在「每日選鞋」手動補登或修改 Google Fit 5 欄位（獨立存於 `data/android_data/manual_google_fit.csv`，優先權：`Garmin > 手動 > Takeout／雲端`），今日與未來日期自動鎖定不可手補。
- **每日選鞋與恢復度**：頂列精簡為 6 項文字分頁＋右上角圖示入口（重新整理／深淺切換／行事曆「每日選鞋」／人像「健康狀態」），手機免開漢堡選單即可一鍵直達。支援月曆（台灣假日高亮）、6 段分流天氣地點、體感與情境快選，並依「前日負荷 × 睡眠」即時計算今日恢復度與建議上限。
- **統一時間區間與交叉分析**：全站採用一致的滾動區間（`7 天 / 14 天 / 30 天 / 90 天 / 1 年 / 全部`；首頁聚焦與健康彙總為 `當日 / 7 天 / 14 天 / 30 天`），涵蓋雙源比較、多週期平均、上下樓負荷、持有成本與 Pearson 相關係數矩陣。
- **鞋櫃、世代接替與系列家族（`series`）**：5 大分類＋特殊材質／鞋底特性勾選、陳化風險徽章、剩餘壽命電量格與 `replaces_shoe_id` 世代接替樹；支援選填 `series` 將跨品牌同型／姐妹鞋（如 `Japan S / Japan Pro / GSM SD`）歸為同一家族並統計合計步數與價格（`I00` 原廠鞋墊不跨鞋混算）。
- **個人化設定**：網頁直接調整超載／壽命／負荷／睡眠門檻（存 `data/settings.json`），帳密僅留本機 `.env`。

---

## 快速開始

```powershell
python -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements.txt
copy .env.example .env
copy data\shoes_master.example.csv data\shoes_master.csv
copy data\insoles_master.example.csv data\insoles_master.csv
copy data\daily_log.example.csv data\daily_log.csv
```

填入 `.env` 的 `GARMIN_EMAIL` / `GARMIN_PASSWORD`（首次抓取需完成 MFA 建立 `~/.garminconnect` Token 快取）：

```powershell
# 首次抓今日 Garmin 數據
.venv\Scripts\python.exe -m src.fetch_garmin --format both

# 啟動 Web GUI（預設 http://localhost:8502；.env 設 WEB_GUI_HOST=0.0.0.0 可供手機同 Wi-Fi 瀏覽）
.venv\Scripts\python.exe web_server.py
```

### 本機開發與快速預覽

1. **啟動本機伺服器**（擇一）：
   - **終端機**：`.venv\Scripts\python.exe web_server.py`（或雙擊 `open_web_gui.bat`）
   - **VS Code 除錯**：直接按 **F5** 選擇 `Web GUI Server`（支援中斷點除錯）
2. **瀏覽網址**：`http://localhost:8502`
3. **預覽速度**：
   - 修改 **`web/index.html`、`web/css/styles.css`、`web/icon.svg`、`web/manifest.json`**：存檔後瀏覽器按 **`Ctrl + F5`** 立即生效。
   - 修改 **`web_server.py` 或 `src/*.py`**：重啟一次 `web_server.py`（或按 VS Code 重啟按鈕）。
4. **同步更新到 NAS**：
   - 本機測試完成後執行 **`scripts/deploy_nas.bat`**（只同步程式碼，**不覆蓋** NAS 上的 `data/`、`logs/`、`.env`、`garmin_tokens/`）。
   - 啟用 `./web:/app/web:ro` 掛載後，只改介面重新整理網頁即可；有改 Python 才需在 Container Manager 按一次「重建」。

### 常用 CLI 指令

```powershell
# 批量回補歷史 Garmin 數據（已抓過自動跳過）
.venv\Scripts\python.exe -m src.fetch_garmin --days 90 --delay 1.2 --skip-existing --format both

# 補抓睡眠資料（不加 --skip-existing 覆寫舊 JSON）
.venv\Scripts\python.exe -m src.fetch_garmin --days 45 --delay 1.2 --format json

# 每日排程收集昨日數據 / 註冊 Windows 排程（預設 08:30）
.venv\Scripts\python.exe daily_job.py
powershell -ExecutionPolicy Bypass -File .\scripts\register_windows_task.ps1
```

---

## Synology NAS 部署（Container Manager / Docker）

1. 將專案放到 NAS 私人資料夾（如 `/volume1/docker/garmin-shoe-tracker`，排除 `.venv / .git / __pycache__ / .vscode / logs`），並準備：
   - `.env`（勿寫死 Windows `GARMIN_TOKENSTORE` 路徑，容器內會自動對應 `/root/.garminconnect`）
   - `data/`（個人 CSV、`settings.json`、`garmin_data/`、`android_data/`）
   - `garmin_tokens/`（複製本機 `~/.garminconnect` 內容，避開 NAS MFA / Cloudflare）
   - **預先建立 `logs/` 目錄**（`mkdir -p logs`，避免 Synology Docker `Bind mount failed`）
2. 啟動容器（擇一）：
   - **DSM Container Manager**：新增專案指到 `/docker/garmin-shoe-tracker` → 使用 `docker-compose.yml` 建置啟動。
   - **SSH（安全性「中」即可，部署完建議關閉）**：
     ```bash
     cd /volume1/docker/garmin-shoe-tracker
     mkdir -p logs
     sudo docker compose up -d --build
     ```
   - 瀏覽 **`http://<NAS-IP>:8502`**。
3. **每日自動抓資料**：DSM **控制台 → 任務排程表 → 新增 → 使用者定義的指令碼**（使用者 `root`、每天 `08:30`）：
   ```bash
   docker exec garmin-shoe-tracker python daily_job.py
   ```
   執行紀錄可至網頁「設定 → 系統執行日誌」確認。
4. **外網安全連線**：切勿將 `8502` Port 直接開到公網；建議安裝 **Tailscale**（WireGuard 加密、零公網暴露）。

---

## 專案結構

```text
data/        # 主檔模板 (*.example.csv)；個人資料與 settings.json 皆在 .gitignore
src/         # fetch_garmin / android_fallback / shoe_store / optional_rules
web/         # index.html（8 分頁儀表板）、css/styles.css（獨立樣式表）、icon.svg、manifest.json
.vscode/     # launch.json（F5 除錯）與 tasks.json（一鍵 py_compile / 啟動伺服器）
scripts/     # Windows 排程腳本；deploy_nas.bat（本機開發後 SMB 同步程式碼至 NAS，含在 .gitignore）
AGENTS.md / README.md / SPEC.md
daily_job.py / web_server.py / app.py / Dockerfile / docker-compose.yml
```
