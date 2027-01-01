"""Lightweight local HTTP server bridging web/index.html to Garmin, CSVs, and Google Drive."""

from __future__ import annotations

import json
import logging
import os
import socket
import time
import webbrowser
from datetime import date, datetime, timedelta
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from logging.handlers import RotatingFileHandler
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs

import holidays
from dotenv import load_dotenv

from src.android_fallback import (
    backfill_missing_garmin_days,
    build_fallback_record,
    collect_android_steps,
    load_android_steps_from_local_dir,
)
from src.drive_shoes_loader import sync_shoes_from_drive_url
from src.fetch_garmin import (
    DEFAULT_OUTPUT_DIR,
    fetch_daily_data,
    load_garmin_json,
    login_garmin,
    save_as_json,
)
from src.optional_rules.tw_calendar import load_overrides
from src.optional_rules.weather_client import fetch_morning_weather
from src.shoe_store import (
    add_shoe,
    load_daily_log,
    load_insoles,
    load_shoes,
    log_daily_wear,
    update_insole_status,
    update_shoe,
    update_shoe_status,
)

load_dotenv()

BASE_DIR = Path(__file__).resolve().parent
WEB_INDEX = BASE_DIR / "web" / "index.html"
HOST = os.getenv("WEB_GUI_HOST", "127.0.0.1").strip() or "127.0.0.1"
PORT = int(os.getenv("WEB_GUI_PORT", "8502"))
LOG_FILE = BASE_DIR / "logs" / "daily_job.log"


def _setup_web_logger() -> logging.Logger:
    LOG_FILE.parent.mkdir(parents=True, exist_ok=True)
    logger = logging.getLogger("web_server")
    logger.setLevel(logging.INFO)
    if not logger.handlers:
        handler = RotatingFileHandler(
            LOG_FILE, maxBytes=5 * 1024 * 1024, backupCount=5, encoding="utf-8"
        )
        handler.setFormatter(logging.Formatter("%(asctime)s [%(levelname)s] [WEB] %(message)s"))
        logger.addHandler(handler)
    return logger


WEB_LOGGER = _setup_web_logger()


def _mask_email(email: str) -> str:
    clean = email.strip()
    if not clean or "@" not in clean:
        return ""
    local, domain = clean.split("@", 1)
    if len(local) <= 2:
        return f"{local[0]}***@{domain}"
    return f"{local[:2]}***@{domain}"


def _fmt_mtime(path: Path) -> str:
    if not path.exists():
        return "-"
    return datetime.fromtimestamp(path.stat().st_mtime).strftime("%Y-%m-%d %H:%M:%S")


SETTINGS_JSON = BASE_DIR / "data" / "settings.json"


def _load_user_settings() -> dict[str, Any]:
    if not SETTINGS_JSON.exists():
        return {}
    try:
        raw = json.loads(SETTINGS_JSON.read_text(encoding="utf-8"))
        return raw if isinstance(raw, dict) else {}
    except Exception:
        return {}


def _save_user_settings(data: dict[str, Any]) -> None:
    SETTINGS_JSON.parent.mkdir(parents=True, exist_ok=True)
    SETTINGS_JSON.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


def _build_settings_summary() -> dict[str, Any]:
    load_dotenv(override=True)
    user_cfg = _load_user_settings()
    raw_tokenstore = os.getenv("GARMIN_TOKENSTORE", "~/.garminconnect")
    tokenstore_path = Path(raw_tokenstore).expanduser()
    token_exists = tokenstore_path.exists() and any(tokenstore_path.iterdir())
    android_dir = BASE_DIR / "data" / "android_data"
    android_file_list = (
        [p for p in android_dir.iterdir() if p.is_file() and p.suffix.lower() in (".csv", ".json")]
        if android_dir.exists()
        else []
    )
    android_files = len(android_file_list)
    android_last_mtime = (
        datetime.fromtimestamp(max(p.stat().st_mtime for p in android_file_list)).strftime("%Y-%m-%d %H:%M:%S")
        if android_file_list
        else "-"
    )

    garmin_files = sorted(DEFAULT_OUTPUT_DIR.glob("garmin_*.json")) if DEFAULT_OUTPUT_DIR.exists() else []
    garmin_dates = [p.stem.replace("garmin_", "") for p in garmin_files]
    garmin_last_mtime = (
        datetime.fromtimestamp(max(p.stat().st_mtime for p in garmin_files)).strftime("%Y-%m-%d %H:%M:%S")
        if garmin_files
        else "-"
    )
    latest_fetched_at = "-"
    if garmin_files:
        try:
            newest_p = max(garmin_files, key=lambda p: p.stat().st_mtime)
            latest_fetched_at = str(json.loads(newest_p.read_text(encoding="utf-8")).get("fetched_at") or garmin_last_mtime)
        except Exception:
            latest_fetched_at = garmin_last_mtime

    shoes_csv = BASE_DIR / "data" / "shoes_master.csv"
    daily_log_csv = BASE_DIR / "data" / "daily_log.csv"
    return {
        "garmin_email_masked": _mask_email(os.getenv("GARMIN_EMAIL", "")),
        "garmin_password_set": bool(os.getenv("GARMIN_PASSWORD", "").strip()),
        "garmin_tokenstore": str(tokenstore_path),
        "garmin_token_exists": token_exists,
        "google_drive_shoes_url": os.getenv("GOOGLE_DRIVE_SHOES_URL", "").strip(),
        "google_drive_shoes_sheet": os.getenv("GOOGLE_DRIVE_SHOES_SHEET", "0").strip() or "0",
        "android_steps_url": os.getenv("ANDROID_STEPS_URL", "").strip(),
        "android_steps_sheet": os.getenv("ANDROID_STEPS_SHEET", "0").strip() or "0",
        "android_local_files": android_files,
        "daily_overload_steps": int(user_cfg.get("daily_overload_steps", os.getenv("DAILY_OVERLOAD_STEPS", "15000"))),
        "shoe_limit_warn_pct": float(user_cfg.get("shoe_limit_warn_pct", os.getenv("SHOE_LIMIT_WARN_PCT", "80"))),
        "load_low_steps": int(user_cfg.get("load_low_steps", 8000)),
        "load_high_steps": int(user_cfg.get("load_high_steps", 15000)),
        "sleep_good_hours": float(user_cfg.get("sleep_good_hours", 7.0)),
        "sleep_warn_hours": float(user_cfg.get("sleep_warn_hours", 6.0)),
        "weather_location": os.getenv("WEATHER_LOCATION_NAME", "Hsinchu").strip() or "Hsinchu",
        "weather_lat": os.getenv("WEATHER_LAT", "24.8138").strip() or "24.8138",
        "weather_lon": os.getenv("WEATHER_LON", "120.9675").strip() or "120.9675",
        "web_gui_port": PORT,
        "sync_status": {
            "garmin_count": len(garmin_files),
            "garmin_range": f"{garmin_dates[0]} ~ {garmin_dates[-1]}" if garmin_dates else "-",
            "garmin_last_sync": latest_fetched_at,
            "android_last_sync": android_last_mtime,
            "shoes_last_update": _fmt_mtime(shoes_csv),
            "log_last_update": _fmt_mtime(daily_log_csv),
        },
        "paths": {
            "shoes_csv": "data/shoes_master.csv",
            "daily_log_csv": "data/daily_log.csv",
            "garmin_dir": "data/garmin_data/",
            "android_dir": "data/android_data/",
        },
    }


def _build_state_payload() -> dict[str, Any]:
    shoes_df = load_shoes()
    insoles_df = load_insoles()
    log_df = load_daily_log()

    garmin_by_date: dict[str, Any] = {}
    if DEFAULT_OUTPUT_DIR.exists():
        for json_path in sorted(DEFAULT_OUTPUT_DIR.glob("garmin_*.json")):
            try:
                data = json.loads(json_path.read_text(encoding="utf-8"))
                d_str = data.get("date")
                if d_str:
                    garmin_by_date[str(d_str)] = data
            except Exception:
                continue

    return {
        "ok": True,
        "shoes": shoes_df.to_dict(orient="records"),
        "insoles": insoles_df.to_dict(orient="records"),
        "logs": log_df.to_dict(orient="records"),
        "garminByDate": garmin_by_date,
        "androidStepsByDate": load_android_steps_from_local_dir(),
        "settings": _build_settings_summary(),
    }


class DashboardHandler(BaseHTTPRequestHandler):
    def log_message(self, format: str, *args: Any) -> None:
        return

    def _send_json(self, payload: dict[str, Any], status: int = HTTPStatus.OK) -> None:
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _read_json_body(self) -> dict[str, Any]:
        length = int(self.headers.get("Content-Length", "0") or 0)
        if length <= 0:
            return {}
        raw = self.rfile.read(length)
        return json.loads(raw.decode("utf-8"))

    def do_GET(self) -> None:
        path = self.path.split("?")[0]
        if path in ("/", "/index.html"):
            if not WEB_INDEX.exists():
                self.send_error(HTTPStatus.NOT_FOUND, "web/index.html not found")
                return
            html_bytes = WEB_INDEX.read_bytes()
            self.send_response(HTTPStatus.OK)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(html_bytes)))
            self.end_headers()
            self.wfile.write(html_bytes)
            return

        if path in ("/icon.svg", "/manifest.json"):
            target_file = BASE_DIR / "web" / path.lstrip("/")
            if not target_file.exists():
                self.send_error(HTTPStatus.NOT_FOUND, f"{path} not found")
                return
            raw_bytes = target_file.read_bytes()
            ctype = "image/svg+xml" if path.endswith(".svg") else "application/manifest+json; charset=utf-8"
            self.send_response(HTTPStatus.OK)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(raw_bytes)))
            self.end_headers()
            self.wfile.write(raw_bytes)
            return

        if path == "/api/data":
            try:
                self._send_json(_build_state_payload())
            except Exception as exc:
                self._send_json({"ok": False, "error": str(exc)}, HTTPStatus.INTERNAL_SERVER_ERROR)
            return

        if path == "/api/holidays":
            qs = parse_qs(self.path.split("?", 1)[1]) if "?" in self.path else {}
            try:
                year = int((qs.get("year") or [str(date.today().year)])[0])
            except ValueError:
                year = date.today().year
            try:
                tw = holidays.country_holidays("TW", years=year, language="zh_TW")
                holiday_map = {d.isoformat(): str(name) for d, name in tw.items()}
                overrides = load_overrides()
                for d_str, name in (overrides.get("extra_holidays") or {}).items():
                    if str(d_str).startswith(f"{year}-"):
                        holiday_map[str(d_str)] = str(name or "自訂假日")
                makeup = [
                    str(d_str)
                    for d_str in (overrides.get("makeup_workdays") or [])
                    if str(d_str).startswith(f"{year}-")
                ]
                self._send_json(
                    {
                        "ok": True,
                        "year": year,
                        "holidays": holiday_map,
                        "makeup_workdays": makeup,
                    }
                )
            except Exception as exc:
                self._send_json({"ok": False, "error": str(exc)}, HTTPStatus.INTERNAL_SERVER_ERROR)
            return

        if path == "/api/logs":
            log_path = BASE_DIR / "logs" / "daily_job.log"
            if not log_path.exists():
                self._send_json({"ok": True, "path": "logs/daily_job.log", "lines": []})
                return
            try:
                lines = log_path.read_text(encoding="utf-8", errors="replace").splitlines()
                self._send_json({"ok": True, "path": "logs/daily_job.log", "lines": lines[-200:]})
            except Exception as exc:
                self._send_json({"ok": False, "error": str(exc)}, HTTPStatus.INTERNAL_SERVER_ERROR)
            return

        self.send_error(HTTPStatus.NOT_FOUND, "Not found")

    def do_POST(self) -> None:
        path = self.path.split("?")[0]
        try:
            body = self._read_json_body()
        except Exception as exc:
            self._send_json({"ok": False, "error": f"Invalid JSON: {exc}"}, HTTPStatus.BAD_REQUEST)
            return

        if path == "/api/log":
            date_str = str(body.get("date") or "").strip()
            shoe_id = str(body.get("shoe_id") or "").strip()
            insole_id = str(body.get("insole_id") or "I00").strip() or "I00"
            raw_rain = body.get("morning_rain_prob")
            w_loc = str(body.get("weather_location") or "").strip() or None
            w_lat = float(body["weather_lat"]) if body.get("weather_lat") not in (None, "") else None
            w_lon = float(body["weather_lon"]) if body.get("weather_lon") not in (None, "") else None
            w_tz = str(body.get("weather_tz") or "").strip() or None
            notes = str(body.get("notes") or "")
            if not date_str or not shoe_id:
                self._send_json({"ok": False, "error": "缺少 date 或 shoe_id"}, HTTPStatus.BAD_REQUEST)
                return

            garmin_data = load_garmin_json(date_str, DEFAULT_OUTPUT_DIR)
            if garmin_data is None:
                android_entry = load_android_steps_from_local_dir().get(date_str)
                if android_entry and int(android_entry.get("steps", 0)) > 0:
                    garmin_data = build_fallback_record(date_str, android_entry)
                else:
                    self._send_json(
                        {"ok": False, "error": f"找不到 {date_str} 的 Garmin 或 Google Fit 數據，請先同步"},
                        HTTPStatus.BAD_REQUEST,
                    )
                    return

            summary = garmin_data.get("summary", {})
            activities = garmin_data.get("activities", [])
            gears: list[str] = []
            for act in activities:
                for g in act.get("gear_names", []):
                    if g and g not in gears:
                        gears.append(g)

            rain_prob: int | None = None
            if raw_rain not in (None, "", "auto"):
                try:
                    rain_prob = max(0, min(100, int(round(float(raw_rain)))))
                except ValueError:
                    rain_prob = None
            else:
                weather = fetch_morning_weather(
                    target_date=date_str,
                    lat=w_lat,
                    lon=w_lon,
                    timezone=w_tz,
                    location_name=w_loc,
                )
                rain_prob = weather.morning_max_rain_prob

            overload_steps = int(os.getenv("DAILY_OVERLOAD_STEPS", "15000") or 15000)
            try:
                res = log_daily_wear(
                    date_str=date_str,
                    shoe_id=shoe_id,
                    steps=int(summary.get("total_steps", 0)),
                    distance_km=float(summary.get("distance_km", 0.0)),
                    floors_ascended=float(summary.get("floors_ascended", 0.0)),
                    floors_descended=float(summary.get("floors_descended", 0.0)),
                    activities_count=len(activities),
                    garmin_gear="; ".join(gears),
                    overload_threshold=overload_steps,
                    notes=notes,
                    decision_rule="manual",
                    morning_rain_prob=rain_prob,
                    confirmed=True,
                    source=str(garmin_data.get("source") or "garmin"),
                    device_name=str(garmin_data.get("device_name") or ""),
                    insole_id=insole_id,
                )
                payload = _build_state_payload()
                payload["result"] = res
                WEB_LOGGER.info(
                    "選鞋儲存 date=%s shoe=%s insole=%s steps=%s rain=%s",
                    date_str,
                    shoe_id,
                    res.get("insole_id") or "-",
                    res.get("added_steps", 0),
                    rain_prob if rain_prob is not None else "-",
                )
                self._send_json(payload)
            except Exception as exc:
                self._send_json({"ok": False, "error": str(exc)}, HTTPStatus.BAD_REQUEST)
            return

        if path == "/api/toggle-status":
            shoe_id = str(body.get("shoe_id") or "").strip()
            status = str(body.get("status") or "").strip()
            try:
                update_shoe_status(shoe_id, status)
                WEB_LOGGER.info("鞋款狀態變更 shoe=%s -> %s", shoe_id, status)
                self._send_json(_build_state_payload())
            except Exception as exc:
                self._send_json({"ok": False, "error": str(exc)}, HTTPStatus.BAD_REQUEST)
            return

        if path == "/api/insole/status":
            insole_id = str(body.get("insole_id") or "").strip()
            status = str(body.get("status") or "active").strip()
            try:
                update_insole_status(insole_id, status)
                WEB_LOGGER.info("鞋墊狀態變更 insole=%s -> %s", insole_id, status)
                self._send_json(_build_state_payload())
            except Exception as exc:
                self._send_json({"ok": False, "error": str(exc)}, HTTPStatus.BAD_REQUEST)
            return

        if path == "/api/shoe/add":
            shoe_id = str(body.get("shoe_id") or "").strip()
            brand = str(body.get("brand") or "").strip()
            model = str(body.get("model") or "").strip()
            variant = str(body.get("variant") or "").strip()
            slot = str(body.get("slot") or "").strip()
            default_insole_id = str(body.get("default_insole_id") or "I00").strip() or "I00"
            insole_df = load_insoles()
            insole_map = dict(zip(insole_df["insole_id"], insole_df["insole_name"])) if not insole_df.empty else {}
            insole_label = insole_map.get(default_insole_id, "原廠鞋墊")
            try:
                add_shoe(
                    shoe_id=shoe_id,
                    brand=brand,
                    model=model,
                    variant=variant,
                    slot=slot,
                    insole=insole_label,
                    max_steps_limit=int(body.get("max_steps_limit") or 750000),
                    start_date=str(body.get("start_date") or date.today().isoformat()).strip(),
                    total_steps=int(body.get("total_steps") or 0),
                    status=str(body.get("status") or "stock").strip(),
                    daily_steps_limit=int(body.get("daily_steps_limit") or 0),
                    waterproof=str(body.get("waterproof") or "").strip(),
                    default_insole_id=default_insole_id,
                    cost=int(body.get("cost") or 0),
                )
                WEB_LOGGER.info("新增鞋款 shoe=%s %s %s status=%s insole=%s", shoe_id, brand, model, body.get("status") or "stock", default_insole_id)
                self._send_json(_build_state_payload())
            except Exception as exc:
                WEB_LOGGER.error("新增鞋款失敗 shoe=%s: %s", shoe_id, exc)
                self._send_json({"ok": False, "error": str(exc)}, HTTPStatus.BAD_REQUEST)
            return

        if path == "/api/shoe/update":
            shoe_id = str(body.get("shoe_id") or "").strip()
            default_insole_id = str(body.get("default_insole_id") or "I00").strip() or "I00"
            insole_df = load_insoles()
            insole_map = dict(zip(insole_df["insole_id"], insole_df["insole_name"])) if not insole_df.empty else {}
            insole_label = "" if shoe_id == "HOME" else insole_map.get(default_insole_id, "原廠鞋墊")
            try:
                update_shoe(
                    shoe_id=shoe_id,
                    brand=str(body.get("brand") or "").strip(),
                    model=str(body.get("model") or "").strip(),
                    variant=str(body.get("variant") or "").strip(),
                    slot=str(body.get("slot") or "").strip(),
                    insole=insole_label,
                    max_steps_limit=int(body.get("max_steps_limit") or 0),
                    daily_steps_limit=int(body.get("daily_steps_limit") or 0),
                    waterproof=str(body.get("waterproof") or "").strip(),
                    status=str(body.get("status") or "").strip() or None,
                    start_date=str(body.get("start_date") or "").strip() or None,
                    default_insole_id=default_insole_id,
                    cost=int(body.get("cost") or 0),
                )
                WEB_LOGGER.info("編輯鞋款 shoe=%s status=%s insole=%s", shoe_id, body.get("status") or "-", default_insole_id)
                self._send_json(_build_state_payload())
            except Exception as exc:
                WEB_LOGGER.error("編輯鞋款失敗 shoe=%s: %s", shoe_id, exc)
                self._send_json({"ok": False, "error": str(exc)}, HTTPStatus.BAD_REQUEST)
            return

        if path == "/api/settings/save":
            try:
                cur = _load_user_settings()
                if body.get("daily_overload_steps") is not None:
                    cur["daily_overload_steps"] = max(1000, min(100000, int(body["daily_overload_steps"])))
                if body.get("shoe_limit_warn_pct") is not None:
                    cur["shoe_limit_warn_pct"] = max(10.0, min(100.0, float(body["shoe_limit_warn_pct"])))
                if body.get("load_low_steps") is not None:
                    cur["load_low_steps"] = max(1000, min(50000, int(body["load_low_steps"])))
                if body.get("load_high_steps") is not None:
                    cur["load_high_steps"] = max(2000, min(80000, int(body["load_high_steps"])))
                if body.get("sleep_good_hours") is not None:
                    cur["sleep_good_hours"] = max(4.0, min(12.0, float(body["sleep_good_hours"])))
                if body.get("sleep_warn_hours") is not None:
                    cur["sleep_warn_hours"] = max(3.0, min(10.0, float(body["sleep_warn_hours"])))
                _save_user_settings(cur)
                WEB_LOGGER.info("更新參數設定 %s", cur)
                self._send_json(_build_state_payload())
            except Exception as exc:
                WEB_LOGGER.error("更新參數設定失敗: %s", exc)
                self._send_json({"ok": False, "error": str(exc)}, HTTPStatus.BAD_REQUEST)
            return

        if path == "/api/sync-garmin":
            load_dotenv(override=True)
            days = max(1, min(180, int(body.get("days") or 7)))
            skip_existing = bool(body.get("skip_existing", False))
            delay_sec = max(0.0, min(5.0, float(body.get("delay", 0.8 if days > 7 else 0.0))))
            target_str = str(body.get("target_date") or date.today().isoformat()).strip()
            try:
                base_date = datetime.strptime(target_str, "%Y-%m-%d").date()
                api = login_garmin(interactive=False)
                synced = 0
                skipped = 0
                for offset in range(days):
                    d_str = (base_date - timedelta(days=offset)).isoformat()
                    out_file = DEFAULT_OUTPUT_DIR / f"garmin_{d_str}.json"
                    if skip_existing and out_file.exists():
                        skipped += 1
                        continue
                    data = fetch_daily_data(api, d_str)
                    save_as_json(data, DEFAULT_OUTPUT_DIR)
                    synced += 1
                    if delay_sec > 0 and offset < days - 1:
                        time.sleep(delay_sec)
                payload = _build_state_payload()
                payload["synced_days"] = synced
                payload["skipped_days"] = skipped
                WEB_LOGGER.info("Garmin 同步完成 days=%d synced=%d skipped=%d", days, synced, skipped)
                self._send_json(payload)
            except Exception as exc:
                WEB_LOGGER.error("Garmin 同步失敗: %s", exc)
                print(f"[SYNC ERROR] Garmin: {exc}", flush=True)
                self._send_json(
                    {
                        "ok": False,
                        "error": f"Garmin 同步失敗：{exc}（若為首次登入或需 MFA，請先在終端機執行 python -m src.fetch_garmin）",
                    },
                    HTTPStatus.BAD_REQUEST,
                )
            return

        if path == "/api/sync-drive":
            load_dotenv(override=True)
            drive_url = os.getenv("GOOGLE_DRIVE_SHOES_URL", "").strip()
            sheet_arg = os.getenv("GOOGLE_DRIVE_SHOES_SHEET", "0")
            if not drive_url:
                self._send_json(
                    {"ok": False, "error": "尚未在 .env 設定 GOOGLE_DRIVE_SHOES_URL"},
                    HTTPStatus.BAD_REQUEST,
                )
                return
            try:
                synced_df = sync_shoes_from_drive_url(drive_url, sheet_name=sheet_arg)
                payload = _build_state_payload()
                payload["synced_shoes"] = len(synced_df)
                WEB_LOGGER.info("Google Drive 鞋款同步完成 count=%d", len(synced_df))
                self._send_json(payload)
            except Exception as exc:
                WEB_LOGGER.error("Google Drive 同步失敗: %s", exc)
                print(f"[SYNC ERROR] Google Drive: {exc}", flush=True)
                self._send_json({"ok": False, "error": f"Google Drive 同步失敗：{exc}"}, HTTPStatus.BAD_REQUEST)
            return

        if path == "/api/sync-android":
            load_dotenv(override=True)
            try:
                android_map = collect_android_steps()
                if not android_map:
                    self._send_json(
                        {"ok": False, "error": "找不到 Android 備援步數（請設定 .env 的 ANDROID_STEPS_URL 或將 CSV/JSON 放入 data/android_data/）"},
                        HTTPStatus.BAD_REQUEST,
                    )
                    return
                filled_dates = backfill_missing_garmin_days(android_map, DEFAULT_OUTPUT_DIR)
                payload = _build_state_payload()
                payload["filled_dates"] = filled_dates
                payload["filled_count"] = len(filled_dates)
                if len(filled_dates) > 5:
                    sd = sorted(filled_dates)
                    dates_summary = f"{sd[0]} ~ {sd[-1]}"
                else:
                    dates_summary = ",".join(filled_dates)
                WEB_LOGGER.info("Android 備援補齊完成 count=%d range=%s", len(filled_dates), dates_summary)
                self._send_json(payload)
            except Exception as exc:
                WEB_LOGGER.error("Android 備援同步失敗: %s", exc)
                print(f"[SYNC ERROR] Android fallback: {exc}", flush=True)
                self._send_json({"ok": False, "error": f"Android 備援同步失敗：{exc}"}, HTTPStatus.BAD_REQUEST)
            return

        self.send_error(HTTPStatus.NOT_FOUND, "Not found")


def _detect_lan_ip() -> str | None:
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect(("8.8.8.8", 80))
            return s.getsockname()[0]
    except Exception:
        return None


def main() -> None:
    server = ThreadingHTTPServer((HOST, PORT), DashboardHandler)
    local_url = f"http://localhost:{PORT}"
    print(f"Garmin 用鞋分析 Web GUI 已啟動：{local_url} (bind={HOST})")
    if HOST == "0.0.0.0":
        lan_ip = _detect_lan_ip()
        if lan_ip:
            print(f"同 Wi-Fi 手機連線網址：http://{lan_ip}:{PORT}")
    print("按 Ctrl+C 可停止伺服器。")
    try:
        webbrowser.open(local_url)
    except Exception:
        pass
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\n已停止 Web 伺服器。")
        server.server_close()


if __name__ == "__main__":
    main()
