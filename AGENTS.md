# AGENTS.md — GarGo（`garmin-shoe-tracker`）開發規範

## 溝通與風格
- 一律使用繁體中文（台灣用語），回覆精簡、務實、直接講重點。
- 程式碼、介面與文件中禁止使用 Emoji。
- 引用檔案時提供可點擊的 `file:///` 連結（Windows 路徑使用正斜線）。

## 文件同步
- 每次修改程式碼、介面規則、API、資料結構或系統架構時，同步更新 `README.md` 與 `SPEC.md`。

## 變更與驗證
- 修改 Python 檔案後執行 `.venv\Scripts\python.exe -m py_compile <file>`；修改前端後確認本機頁面可正常載入且無 Console 錯誤。
- 所有修改**先只在本機開發與驗證**（`http://localhost:8502`）；未經明確確認前，不要部署到 `figno-nas` 或執行 `git push`。
- 嚴格保護機密與個人資料：`.env`、`garmin_tokens/`、`data/*.csv`、`data/*.json`、`data/garmin_data/`、`data/android_data/`、`logs/`、`scripts/deploy_nas.bat` 皆不可提交至公開版控或被覆蓋。

## 專案專屬資訊
- **本機啟動**：`.venv\Scripts\python.exe web_server.py`（預設 `http://localhost:8502`）
  - 只改 `web/` 靜態檔：瀏覽器按 `Ctrl + F5` 即可生效。
  - 修改 `web_server.py` 或 `src/*.py`：需重啟 `web_server.py`。
- **NAS 部署**（確認版本後才執行）：執行 `scripts/deploy_nas.bat`（僅同步程式碼，不動 `data/`、`logs/`、`.env`、`garmin_tokens/`）；若改動 Python，需在 DSM Container Manager 重建專案容器。
- **Google Fit / 手動補登優先權**：`Garmin 手錶實測（> 0 步） > 手動補登（data/android_data/manual_google_fit.csv） > Google Fit Takeout / 雲端備援`；`date >= today` 不可手動補登。
