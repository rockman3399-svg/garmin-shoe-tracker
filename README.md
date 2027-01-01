# GarGo · Gear Analytics (`garmin-shoe-tracker`)

個人運動鞋履里程追蹤與分析工具，整合 **Garmin Connect（含睡眠）**、**Google Fit (Android) 歷史與備援**、**鞋款 × 鞋墊雙主檔** 與 **GarGo Web GUI**（支援手機主畫面 PWA 圖示與 Synology NAS Docker 部署）。

> 完整架構圖、欄位規格、API 端點與演算法公式請見 [SPEC.md](SPEC.md)。

---

## 核心功能

- **雙來源數據整合**：自動抓取 Garmin Connect（步數與動態目標、距離、樓層與上樓目標、心率、身體電量、壓力、睡眠與睡眠需求 `sleep_goal_hours`、活動）；缺檔或 0 步時自動由 Google Fit 補齊，絕不覆蓋手錶數據。**過去日期**無 Garmin 步數時，可直接在「每日選鞋」手動補登或修改 Google Fit 5 欄位（獨立存於 `data/android_data/manual_google_fit.csv`，優先權：`Garmin > 手動 > Takeout／雲端`），今日與未來日期自動鎖定不可手補。
- **每日選鞋與恢復度**：月曆（台灣假日高亮）＋7 日滑動打卡條、台灣 4 區／日本 7 區（47 都道府縣）與全球熱門城市（韓國／港澳東南亞／歐洲／美加紐澳，支援 `國內（台灣） / 日本（47 都道府縣） / 韓國 / 中國大陸／港澳 / 東南亞 / 歐美／紐澳` 6 段分流與點選 `出國` 自動切換）天氣地點、體感與情境快選，並依「前日負荷 × 睡眠」即時計算今日恢復度與建議上限。
- **趨勢與交叉分析**：拆分「雙 G 通用」與「Garmin 專屬」兩類趨勢圖、多週期平均、雙源比較（步數／距離／卡路里／活動時間）與 Pearson 相關係數矩陣。
- **裝備與成本洞察**：品牌／類型／鞋墊組合關聯、月均／年化／每萬步持有成本、折舊損耗、舒適度、品牌忠誠度與場景適合度分析。
- **鞋櫃與鞋墊資產管理**：5 大分類＋特殊材質／鞋底特性勾選、剩餘壽命電量格 icon、預設收合已退役卡片區、雙主檔自動累計（`I00` 原廠不跨鞋混算）。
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
web/         # index.html（7 分頁儀表板）、css/styles.css（獨立樣式表）、icon.svg、manifest.json
.vscode/     # launch.json（F5 除錯）與 tasks.json（一鍵 py_compile / 啟動伺服器）
scripts/     # Windows 排程腳本；deploy_nas.bat（本機開發後 SMB 同步程式碼至 NAS，含在 .gitignore）
AGENTS.md / README.md / SPEC.md
daily_job.py / web_server.py / app.py / Dockerfile / docker-compose.yml
```
