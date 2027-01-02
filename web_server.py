"""Lightweight local HTTP server bridging web/index.html to Garmin, CSVs, and Google Drive."""

from __future__ import annotations

import gzip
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
    upsert_android_step_entry,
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

    g_meta = _GARMIN_CACHE.get("meta") or {}
    if not g_meta:
        _load_garmin_by_date_cached()
        g_meta = _GARMIN_CACHE.get("meta") or {}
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
        "android_device_name": str(user_cfg.get("android_device_name") or "").strip() or "Android Phone",
        "weather_location": os.getenv("WEATHER_LOCATION_NAME", "Hsinchu").strip() or "Hsinchu",
        "weather_lat": os.getenv("WEATHER_LAT", "24.8138").strip() or "24.8138",
        "weather_lon": os.getenv("WEATHER_LON", "120.9675").strip() or "120.9675",
        "web_gui_port": PORT,
        "sync_status": {
            "garmin_count": g_meta.get("count", 0),
            "garmin_range": g_meta.get("range", "-"),
            "garmin_last_sync": g_meta.get("last_sync", "-"),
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


_GARMIN_CACHE: dict[str, Any] = {"sig": None, "data": {}, "meta": {}}
_ANDROID_CACHE: dict[str, Any] = {"sig": None, "data": {}}


def _invalidate_data_caches() -> None:
    _GARMIN_CACHE["sig"] = None
    _ANDROID_CACHE["sig"] = None


def _dir_signature(directory: Path, pattern: str = "*") -> int:
    if not directory.exists():
        return 0
    try:
        return directory.stat().st_mtime_ns
    except OSError:
        return 0


def _load_garmin_by_date_cached() -> dict[str, Any]:
    sig = _dir_signature(DEFAULT_OUTPUT_DIR, "garmin_*.json")
    if _GARMIN_CACHE["sig"] == sig and _GARMIN_CACHE["meta"]:
        return _GARMIN_CACHE["data"]
    garmin_by_date: dict[str, Any] = {}
    newest_mtime = 0.0
    newest_fetched = "-"
    if DEFAULT_OUTPUT_DIR.exists():
        for json_path in sorted(DEFAULT_OUTPUT_DIR.glob("garmin_*.json")):
            try:
                data = json.loads(json_path.read_text(encoding="utf-8"))
                d_str = data.get("date")
                if d_str:
                    garmin_by_date[str(d_str)] = data
                mt = json_path.stat().st_mtime
                if mt >= newest_mtime:
                    newest_mtime = mt
                    newest_fetched = str(data.get("fetched_at") or datetime.fromtimestamp(mt).strftime("%Y-%m-%d %H:%M:%S"))
            except Exception:
                continue
    dates_sorted = sorted(garmin_by_date.keys())
    _GARMIN_CACHE["sig"] = sig
    _GARMIN_CACHE["data"] = garmin_by_date
    _GARMIN_CACHE["meta"] = {
        "count": len(garmin_by_date),
        "range": f"{dates_sorted[0]} ~ {dates_sorted[-1]}" if dates_sorted else "-",
        "last_sync": newest_fetched,
    }
    return garmin_by_date


def _load_android_cached() -> dict[str, dict[str, Any]]:
    android_dir = BASE_DIR / "data" / "android_data"
    sig = _dir_signature(android_dir, "*")
    if _ANDROID_CACHE["sig"] == sig:
        return _ANDROID_CACHE["data"]
    data = load_android_steps_from_local_dir(android_dir)
    _ANDROID_CACHE["sig"] = sig
    _ANDROID_CACHE["data"] = data
    return data


SHOE_IMAGES_DIR = BASE_DIR / "data" / "shoes_images"
_IMAGE_MIME = {
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".webp": "image/webp",
}


def _list_shoe_images() -> dict[str, str]:
    if not SHOE_IMAGES_DIR.exists():
        return {}
    result: dict[str, str] = {}
    for p in sorted(SHOE_IMAGES_DIR.iterdir()):
        if p.is_file() and p.suffix.lower() in _IMAGE_MIME:
            result[p.stem] = f"/api/shoe-image/{p.name}"
    return result


def _build_state_payload() -> dict[str, Any]:
    shoes_df = load_shoes()
    insoles_df = load_insoles()
    log_df = load_daily_log()

    return {
        "ok": True,
        "shoes": shoes_df.to_dict(orient="records"),
        "insoles": insoles_df.to_dict(orient="records"),
        "logs": log_df.to_dict(orient="records"),
        "garminByDate": _load_garmin_by_date_cached(),
        "androidStepsByDate": _load_android_cached(),
        "shoeImages": _list_shoe_images(),
        "settings": _build_settings_summary(),
    }


class DashboardHandler(BaseHTTPRequestHandler):
    def log_message(self, format: str, *args: Any) -> None:
        return

    def _send_bytes(self, body: bytes, content_type: str, status: int = HTTPStatus.OK) -> None:
        accept_enc = self.headers.get("Accept-Encoding", "")
        use_gzip = "gzip" in accept_enc and len(body) > 1024
        if use_gzip:
            body = gzip.compress(body, compresslevel=5)
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        if use_gzip:
            self.send_header("Content-Encoding", "gzip")
            self.send_header("Vary", "Accept-Encoding")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _send_json(self, payload: dict[str, Any], status: int = HTTPStatus.OK) -> None:
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self._send_bytes(body, "application/json; charset=utf-8", status)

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
            self._send_bytes(WEB_INDEX.read_bytes(), "text/html; charset=utf-8")
            return

        if path.startswith("/css/") or path.startswith("/js/"):
            rel = path.lstrip("/")
            if ".." in rel.split("/"):
                self.send_error(HTTPStatus.BAD_REQUEST, "Invalid path")
                return
            asset_file = BASE_DIR / "web" / rel
            if not asset_file.is_file():
                self.send_error(HTTPStatus.NOT_FOUND, f"{path} not found")
                return
            ctype = "text/css; charset=utf-8" if rel.endswith(".css") else "application/javascript; charset=utf-8"
            self._send_bytes(asset_file.read_bytes(), ctype)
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

        if path.startswith("/api/shoe-image/"):
            fname = Path(path.removeprefix("/api/shoe-image/")).name
            img_path = SHOE_IMAGES_DIR / fname
            if not img_path.is_file() or img_path.suffix.lower() not in _IMAGE_MIME:
                self.send_error(HTTPStatus.NOT_FOUND, "Image not found")
                return
            img_bytes = img_path.read_bytes()
            self.send_response(HTTPStatus.OK)
            self.send_header("Content-Type", _IMAGE_MIME[img_path.suffix.lower()])
            self.send_header("Cache-Control", "public, max-age=86400")
            self.send_header("Content-Length", str(len(img_bytes)))
            self.end_headers()
            self.wfile.write(img_bytes)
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

            if shoe_id != "HOME":
                shoes_df_chk = load_shoes()
                s_row = shoes_df_chk[shoes_df_chk["shoe_id"] == shoe_id]
                if not s_row.empty:
                    sd = str(s_row.iloc[0].get("start_date") or "").strip()
                    rd = str(s_row.iloc[0].get("retired_date") or "").strip()
                    logs_df_chk = load_daily_log()
                    same_existing = False
                    if not logs_df_chk.empty:
                        m_ex = logs_df_chk[logs_df_chk["date"] == date_str]
                        if not m_ex.empty and str(m_ex.iloc[0].get("shoe_id") or "").strip() == shoe_id:
                            same_existing = True
                    if not same_existing:
                        if sd and date_str < sd:
                            self._send_json(
                                {"ok": False, "error": f"{shoe_id} 的購入/啟用日為 {sd}，不可選在 {date_str}"},
                                HTTPStatus.BAD_REQUEST,
                            )
                            return
                        if rd and date_str > rd:
                            self._send_json(
                                {"ok": False, "error": f"{shoe_id} 已於 {rd} 退役/報廢，不可選在 {date_str}"},
                                HTTPStatus.BAD_REQUEST,
                            )
                            return

            manual_steps_raw = body.get("manual_steps")
            manual_steps = 0
            if manual_steps_raw not in (None, ""):
                try:
                    manual_steps = max(0, int(round(float(manual_steps_raw))))
                except ValueError:
                    manual_steps = 0

            def _opt_num(val: Any, is_float: bool = False) -> float | int | None:
                if val in (None, ""):
                    return None
                try:
                    n = max(0.0, float(val))
                    return round(n, 2) if is_float else int(round(n))
                except ValueError:
                    return None

            manual_dist = _opt_num(body.get("manual_distance_km"), is_float=True)
            manual_hp = _opt_num(body.get("manual_heart_points"))
            manual_kcal = _opt_num(body.get("manual_kcal"))
            manual_act_min = _opt_num(body.get("manual_active_min"))

            def _build_manual_summary(base_sum: dict[str, Any] | None = None) -> dict[str, Any]:
                out = dict(base_sum or {})
                out["total_steps"] = manual_steps
                out["distance_km"] = manual_dist if manual_dist is not None and manual_dist > 0 else round(manual_steps * 0.00075, 2)
                out.setdefault("floors_ascended", 0.0)
                out.setdefault("floors_descended", 0.0)
                if manual_hp is not None:
                    out["heart_points"] = manual_hp
                if manual_kcal is not None:
                    out["total_kcal"] = manual_kcal
                if manual_act_min is not None:
                    out["moderate_intensity_min"] = manual_act_min
                return out

            garmin_data = load_garmin_json(date_str, DEFAULT_OUTPUT_DIR)
            has_manual_payload = manual_steps > 0
            today_iso = date.today().isoformat()
            if has_manual_payload and date_str >= today_iso:
                self._send_json(
                    {"ok": False, "error": f"{date_str} 尚未結束（今日或未來日期不可手動補登或修改 Google Fit 數據）"},
                    HTTPStatus.BAD_REQUEST,
                )
                return

            garmin_source = str((garmin_data or {}).get("source") or "")
            garmin_steps = int(((garmin_data or {}).get("summary") or {}).get("total_steps", 0) or 0)
            has_real_garmin_steps = (
                garmin_data is not None
                and garmin_steps > 0
                and garmin_source not in ("android_google_fit", "manual")
            )

            if has_manual_payload and not has_real_garmin_steps:
                existing_android = _load_android_cached().get(date_str)
                matches_takeout = False
                if existing_android and existing_android.get("source") != "manual":
                    def _same_num(a: Any, b: Any) -> bool:
                        if a is None:
                            return True
                        try:
                            return abs(float(a) - float(b or 0)) < 1e-6
                        except (TypeError, ValueError):
                            return False
                    matches_takeout = (
                        _same_num(manual_steps, existing_android.get("steps"))
                        and _same_num(manual_dist, existing_android.get("distance_km"))
                        and _same_num(manual_kcal, existing_android.get("total_kcal"))
                        and _same_num(manual_act_min, existing_android.get("active_min"))
                        and _same_num(manual_hp, existing_android.get("heart_points"))
                    )
                if matches_takeout:
                    dev_name = str(_load_user_settings().get("android_device_name") or "").strip() or "Android Phone"
                    garmin_data = build_fallback_record(date_str, existing_android, device_name=dev_name)
                else:
                    saved_android = upsert_android_step_entry(
                        date_str=date_str,
                        steps=manual_steps,
                        distance_km=manual_dist,
                        total_kcal=manual_kcal,
                        active_min=manual_act_min,
                        heart_points=manual_hp,
                    )
                    base_sum = (garmin_data or {}).get("summary") or {}
                    merged_sum = _build_manual_summary(base_sum)
                    merged_sum["distance_km"] = saved_android["distance_km"]
                    merged_sum["total_kcal"] = saved_android["total_kcal"]
                    merged_sum["moderate_intensity_min"] = saved_android["active_min"]
                    merged_sum["heart_points"] = saved_android["heart_points"]
                    garmin_data = {
                        "date": date_str,
                        "source": "android_google_fit",
                        "device_name": str(_load_user_settings().get("android_device_name") or "").strip() or "Android Phone",
                        "summary": merged_sum,
                        "activities": (garmin_data or {}).get("activities", []),
                    }
                    save_as_json(garmin_data, DEFAULT_OUTPUT_DIR)
                    _invalidate_data_caches()
            elif garmin_data is None:
                android_entry = load_android_steps_from_local_dir().get(date_str)
                if android_entry and int(android_entry.get("steps", 0)) > 0:
                    dev_name = str(_load_user_settings().get("android_device_name") or "").strip() or "Android Phone"
                    garmin_data = build_fallback_record(date_str, android_entry, device_name=dev_name)
                else:
                    self._send_json(
                        {"ok": False, "error": f"找不到 {date_str} 的 Garmin 或 Google Fit 數據，請先同步或輸入手動補步數"},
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
                    replaces_shoe_id=str(body.get("replaces_shoe_id") or "").strip(),
                    retired_date=str(body.get("retired_date") or "").strip(),
                    series=str(body.get("series") or "").strip(),
                    retire_reason=str(body.get("retire_reason") or "").strip(),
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
                    replaces_shoe_id=str(body.get("replaces_shoe_id") or "").strip() if "replaces_shoe_id" in body else None,
                    retired_date=str(body.get("retired_date") or "").strip() if "retired_date" in body else None,
                    series=str(body.get("series") or "").strip() if "series" in body else None,
                    retire_reason=str(body.get("retire_reason") or "").strip() if "retire_reason" in body else None,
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
                if body.get("android_device_name") is not None:
                    cur["android_device_name"] = str(body.get("android_device_name") or "").strip() or "Android Phone"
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
                if synced > 0:
                    _invalidate_data_caches()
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
                dev_name = str(_load_user_settings().get("android_device_name") or "").strip() or "Android Phone"
                filled_dates = backfill_missing_garmin_days(android_map, DEFAULT_OUTPUT_DIR, device_name=dev_name)
                if filled_dates:
                    _invalidate_data_caches()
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

        if path == "/api/android/batch-upsert":
            raw_text = str(body.get("text") or "").strip()
            if not raw_text:
                self._send_json({"ok": False, "error": "請先貼上至少一行日期與步數資料"}, HTTPStatus.BAD_REQUEST)
                return
            today_iso = date.today().isoformat()
            saved: list[str] = []
            skipped: list[str] = []
            for raw_line in raw_text.splitlines():
                line = raw_line.strip()
                if not line or line.lower().startswith("date"):
                    continue
                parts = [p.strip().replace(",", "") if idx > 0 else p.strip() for idx, p in enumerate(line.split(","))]
                if len(parts) < 2:
                    parts = line.split()
                if len(parts) < 2:
                    skipped.append(line)
                    continue
                d_str = parts[0].replace("/", "-")
                if not (len(d_str) == 10 and d_str[4] == "-" and d_str[7] == "-"):
                    skipped.append(line)
                    continue
                if d_str >= today_iso:
                    skipped.append(f"{d_str}(今日/未來)")
                    continue
                try:
                    steps_val = max(0, int(round(float(parts[1].replace(",", "")))))
                except ValueError:
                    skipped.append(line)
                    continue
                if steps_val <= 0:
                    skipped.append(line)
                    continue
                def _pf(i: int) -> float | None:
                    if len(parts) <= i or parts[i] == "":
                        return None
                    try:
                        return max(0.0, float(parts[i].replace(",", "")))
                    except ValueError:
                        return None
                dist_v = _pf(2)
                kcal_v = int(round(_pf(3))) if _pf(3) is not None else None
                act_v = int(round(_pf(4))) if _pf(4) is not None else None
                hp_v = _pf(5)
                upsert_android_step_entry(
                    date_str=d_str,
                    steps=steps_val,
                    distance_km=dist_v,
                    total_kcal=kcal_v,
                    active_min=act_v,
                    heart_points=hp_v,
                )
                saved.append(d_str)
            if saved:
                _invalidate_data_caches()
            WEB_LOGGER.info("批次手動補登 Google Fit count=%d skipped=%d", len(saved), len(skipped))
            payload = _build_state_payload()
            payload["saved_dates"] = saved
            payload["skipped_items"] = skipped
            self._send_json(payload)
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
