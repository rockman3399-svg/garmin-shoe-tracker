"""Android (Google Fit / Health Connect) step fallback loader for days without Garmin watch data."""

from __future__ import annotations

import io
import json
import os
import re
from pathlib import Path
from typing import Any

import pandas as pd
import requests
from dotenv import load_dotenv

from src.drive_shoes_loader import build_download_url
from src.fetch_garmin import DEFAULT_OUTPUT_DIR, save_as_json

BASE_DIR = Path(__file__).resolve().parent.parent
DEFAULT_ANDROID_DIR = BASE_DIR / "data" / "android_data"
EST_KM_PER_STEP = 0.00075

DATE_ALIASES = ("date", "day", "日期", "紀錄日期", "record_date", "start_date")
STEPS_ALIASES = ("steps", "step_count", "total_steps", "歩數", "步數", "總步數", "每日步數")
DIST_ALIASES = ("distance_km", "distance", "距離", "距離(km)", "步行距離")
KCAL_ALIASES = ("total_kcal", "calories", "kcal", "卡路里", "總卡路里")
ACT_MIN_ALIASES = ("active_min", "moderate_intensity_min", "活動分鐘", "心肺強化時間")
HP_ALIASES = ("heart_points", "心肺強化分數")


def _find_column(columns: list[str], aliases: tuple[str, ...]) -> str | None:
    lower_map = {str(c).strip().lower(): c for c in columns}
    for alias in aliases:
        if alias.lower() in lower_map:
            return lower_map[alias.lower()]
    return None


def _normalize_date(raw: Any) -> str | None:
    text = str(raw or "").strip()
    if not text or text.lower() == "nan":
        return None
    m = re.search(r"(\d{4})[-/](\d{1,2})[-/](\d{1,2})", text)
    if not m:
        return None
    return f"{int(m.group(1)):04d}-{int(m.group(2)):02d}-{int(m.group(3)):02d}"


def _parse_number(raw: Any) -> float:
    text = str(raw or "").strip().replace(",", "")
    if not text or text.lower() == "nan":
        return 0.0
    try:
        return float(text)
    except ValueError:
        return 0.0


def parse_android_dataframe(df: pd.DataFrame) -> dict[str, dict[str, Any]]:
    """Extract {YYYY-MM-DD: {steps, distance_km}} from a DataFrame with flexible column names."""
    if df is None or df.empty:
        return {}

    cols = [str(c) for c in df.columns]
    date_col = _find_column(cols, DATE_ALIASES)
    steps_col = _find_column(cols, STEPS_ALIASES)
    dist_col = _find_column(cols, DIST_ALIASES)
    kcal_col = _find_column(cols, KCAL_ALIASES)
    act_col = _find_column(cols, ACT_MIN_ALIASES)
    hp_col = _find_column(cols, HP_ALIASES)

    if not date_col or not steps_col:
        return {}

    result: dict[str, dict[str, Any]] = {}
    for _, row in df.iterrows():
        d_str = _normalize_date(row.get(date_col))
        if not d_str:
            continue
        steps = max(0, int(round(_parse_number(row.get(steps_col)))))
        if steps <= 0:
            continue
        dist = _parse_number(row.get(dist_col)) if dist_col else 0.0
        # Handle distance exported in meters if clearly oversized compared to steps
        if dist > 200 and steps > 0:
            dist = dist / 1000.0
        if dist <= 0:
            dist = round(steps * EST_KM_PER_STEP, 2)
        else:
            dist = round(dist, 2)

        kcal = max(0, int(round(_parse_number(row.get(kcal_col))))) if kcal_col else 0
        act_min = max(0, int(round(_parse_number(row.get(act_col))))) if act_col else 0
        hp = max(0.0, round(_parse_number(row.get(hp_col)), 1)) if hp_col else 0.0

        prev = result.get(d_str)
        if not prev or steps > prev["steps"]:
            result[d_str] = {
                "steps": steps,
                "distance_km": dist,
                "total_kcal": kcal,
                "active_min": act_min,
                "heart_points": hp,
            }
    return result


def _load_from_bytes(content: bytes, fmt_hint: str, sheet_name: str | int = 0) -> dict[str, dict[str, Any]]:
    buf = io.BytesIO(content)
    if fmt_hint == "csv":
        df = pd.read_csv(buf)
        return parse_android_dataframe(df)
    try:
        target = int(sheet_name) if str(sheet_name).strip().isdigit() else sheet_name
        df = pd.read_excel(buf, sheet_name=target)
        return parse_android_dataframe(df)
    except Exception:
        buf.seek(0)
        df = pd.read_csv(buf)
        return parse_android_dataframe(df)


def load_android_steps_from_url(url: str, sheet_name: str | int = 0) -> dict[str, dict[str, Any]]:
    """Download Google Sheets / Drive CSV or Excel containing daily Google Fit step counts."""
    download_url, fmt_hint = build_download_url(url)
    resp = requests.get(download_url, timeout=20, allow_redirects=True)
    resp.raise_for_status()
    return _load_from_bytes(resp.content, fmt_hint=fmt_hint, sheet_name=sheet_name)


def load_android_steps_from_local_dir(android_dir: Path | str = DEFAULT_ANDROID_DIR) -> dict[str, dict[str, Any]]:
    """Load and merge daily steps from *.csv and *.json files placed in data/android_data/."""
    target = Path(android_dir)
    if not target.exists():
        return {}

    merged: dict[str, dict[str, Any]] = {}
    for file_path in sorted(target.iterdir()):
        if not file_path.is_file():
            continue
        suffix = file_path.suffix.lower()
        parsed: dict[str, dict[str, Any]] = {}
        try:
            if suffix == ".csv":
                parsed = parse_android_dataframe(pd.read_csv(file_path))
            elif suffix == ".json":
                payload = json.loads(file_path.read_text(encoding="utf-8"))
                if isinstance(payload, list):
                    parsed = parse_android_dataframe(pd.DataFrame(payload))
                elif isinstance(payload, dict):
                    for k, v in payload.items():
                        d_str = _normalize_date(k)
                        if not d_str:
                            continue
                        if isinstance(v, dict):
                            steps = max(0, int(round(_parse_number(v.get("steps")))))
                            dist = _parse_number(v.get("distance_km"))
                        else:
                            steps = max(0, int(round(_parse_number(v))))
                            dist = 0.0
                        if steps > 0:
                            parsed[d_str] = {
                                "steps": steps,
                                "distance_km": round(dist if dist > 0 else steps * EST_KM_PER_STEP, 2),
                            }
        except Exception:
            continue

        for d_str, entry in parsed.items():
            prev = merged.get(d_str)
            if not prev or entry["steps"] > prev["steps"]:
                merged[d_str] = entry
    return merged


def collect_android_steps(
    url: str | None = None,
    sheet_name: str | int = 0,
    android_dir: Path | str = DEFAULT_ANDROID_DIR,
) -> dict[str, dict[str, Any]]:
    """Combine Android steps from local directory and optional Google Sheets / Drive URL."""
    load_dotenv(override=True)
    merged = load_android_steps_from_local_dir(android_dir)
    resolved_url = (url if url is not None else os.getenv("ANDROID_STEPS_URL", "")).strip()
    resolved_sheet = sheet_name if url is not None else os.getenv("ANDROID_STEPS_SHEET", "0")
    if resolved_url:
        remote = load_android_steps_from_url(resolved_url, sheet_name=resolved_sheet)
        for d_str, entry in remote.items():
            prev = merged.get(d_str)
            if not prev or entry["steps"] > prev["steps"]:
                merged[d_str] = entry
    return merged


def build_fallback_record(date_str: str, entry: dict[str, Any]) -> dict[str, Any]:
    """Build a Garmin-compatible daily JSON payload marked as Android Google Fit fallback."""
    steps = int(entry["steps"])
    distance_km = float(entry.get("distance_km", round(steps * EST_KM_PER_STEP, 2)))
    total_kcal = int(entry.get("total_kcal", 0) or 0)
    active_min = int(entry.get("active_min", 0) or 0)
    heart_points = float(entry.get("heart_points", 0.0) or 0.0)
    return {
        "date": date_str,
        "source": "android_google_fit",
        "device_name": "Android Phone",
        "summary": {
            "total_steps": steps,
            "daily_step_goal": 10000,
            "distance_km": distance_km,
            "floors_ascended": 0.0,
            "floors_descended": 0.0,
            "floors_goal": 10,
            "active_kcal": 0,
            "total_kcal": total_kcal,
            "moderate_intensity_min": active_min,
            "vigorous_intensity_min": 0,
            "heart_points": heart_points,
            "resting_hr": None,
            "body_battery_high": None,
            "body_battery_low": None,
            "avg_stress": None,
        },
        "activities": [],
    }


def apply_android_fallback(
    garmin_data: dict[str, Any] | None,
    target_date: str,
    android_steps_map: dict[str, dict[str, Any]],
) -> tuple[dict[str, Any] | None, bool]:
    """Return (data, used_fallback). Never overwrites Garmin records with total_steps > 0."""
    if garmin_data is not None:
        curr_steps = int((garmin_data.get("summary") or {}).get("total_steps", 0) or 0)
        if curr_steps > 0:
            return garmin_data, False

    entry = android_steps_map.get(target_date)
    if not entry or int(entry.get("steps", 0)) <= 0:
        return garmin_data, False

    return build_fallback_record(target_date, entry), True


def backfill_missing_garmin_days(
    android_steps_map: dict[str, dict[str, Any]],
    output_dir: Path | str = DEFAULT_OUTPUT_DIR,
) -> list[str]:
    """Fill missing or 0-step daily JSON files in output_dir from android_steps_map."""
    out = Path(output_dir)
    out.mkdir(parents=True, exist_ok=True)
    filled_dates: list[str] = []

    for date_str, entry in sorted(android_steps_map.items()):
        json_path = out / f"garmin_{date_str}.json"
        existing: dict[str, Any] | None = None
        if json_path.exists():
            try:
                existing = json.loads(json_path.read_text(encoding="utf-8"))
            except Exception:
                existing = None
        new_data, used = apply_android_fallback(existing, date_str, android_steps_map)
        if used and new_data is not None:
            save_as_json(new_data, out)
            filled_dates.append(date_str)
    return filled_dates
