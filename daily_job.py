"""Daily automated Garmin data collector (with optional Google Drive sync & rule auto-log)."""

from __future__ import annotations

import argparse
import logging
import os
from datetime import date, timedelta
from pathlib import Path
from typing import Any

from dotenv import load_dotenv

from src.android_fallback import apply_android_fallback, collect_android_steps
from src.drive_shoes_loader import sync_shoes_from_drive_url
from src.fetch_garmin import (
    DEFAULT_OUTPUT_DIR,
    fetch_daily_data,
    generate_demo_data,
    login_garmin,
    save_as_csv,
    save_as_json,
)
from src.optional_rules.rules_engine import evaluate_daily_rules
from src.optional_rules.tw_calendar import classify_taiwan_day
from src.optional_rules.weather_client import fetch_morning_weather
from src.shoe_store import load_daily_log, load_shoes, log_daily_wear

load_dotenv()

BASE_DIR = Path(__file__).resolve().parent
LOG_DIR = BASE_DIR / "logs"


def _setup_logger() -> logging.Logger:
    LOG_DIR.mkdir(parents=True, exist_ok=True)
    logger = logging.getLogger("daily_job")
    logger.setLevel(logging.INFO)
    if not logger.handlers:
        fmt = logging.Formatter("%(asctime)s [%(levelname)s] %(message)s")
        file_handler = logging.FileHandler(LOG_DIR / "daily_job.log", encoding="utf-8")
        file_handler.setFormatter(fmt)
        stream_handler = logging.StreamHandler()
        stream_handler.setFormatter(fmt)
        logger.addHandler(file_handler)
        logger.addHandler(stream_handler)
    return logger


def _env_int(key: str, default: int) -> int:
    try:
        return int(os.getenv(key, str(default)))
    except ValueError:
        return default


def _env_float(key: str, default: float) -> float:
    try:
        return float(os.getenv(key, str(default)))
    except ValueError:
        return default


def _collect_gear_str(activities: list[dict[str, Any]]) -> str:
    gears: list[str] = []
    seen: set[str] = set()
    for act in activities:
        for gear in act.get("gear_names", []):
            if gear and gear not in seen:
                seen.add(gear)
                gears.append(gear)
    return "; ".join(gears)


def main() -> None:
    parser = argparse.ArgumentParser(
        description="每日自動抓取 Garmin 昨日數據並儲存 JSON/CSV（可選同步 Google Drive 鞋款與規則預記）"
    )
    parser.add_argument(
        "--date",
        default=(date.today() - timedelta(days=1)).isoformat(),
        help="目標日期 (YYYY-MM-DD)，預設為昨日",
    )
    parser.add_argument(
        "--demo",
        action="store_true",
        help="使用模擬 Garmin 數據，不連線 Garmin Connect",
    )
    parser.add_argument(
        "--demo-steps",
        type=int,
        default=None,
        help="搭配 --demo 使用，覆寫模擬步數",
    )
    parser.add_argument(
        "--sync-drive",
        action="store_true",
        help="先從 .env 的 GOOGLE_DRIVE_SHOES_URL 同步最新 Excel 鞋款清單",
    )
    parser.add_argument(
        "--auto-log",
        action="store_true",
        help="依台灣工作日/天氣規則自動預記鞋款（預設僅收集 Garmin 數據供 Web 手動選鞋）",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="預覽執行結果，不寫入檔案",
    )
    args = parser.parse_args()

    logger = _setup_logger()
    target_date = args.date
    overload_steps = _env_int("DAILY_OVERLOAD_STEPS", 15000)
    alert_steps = _env_int("ALERT_STEPS_THRESHOLD", 8000)
    rain_threshold = _env_int("RAIN_PROB_THRESHOLD", 60)
    warn_pct = _env_float("SHOE_LIMIT_WARN_PCT", 80.0)

    logger.info("=== 開始收集 Garmin 每日數據 (%s) ===", target_date)

    if args.sync_drive and not args.dry_run:
        drive_url = os.getenv("GOOGLE_DRIVE_SHOES_URL", "").strip()
        if drive_url:
            sheet_arg = os.getenv("GOOGLE_DRIVE_SHOES_SHEET", "0")
            synced = sync_shoes_from_drive_url(drive_url, sheet_name=sheet_arg)
            logger.info("已從 Google Drive 同步 %d 筆鞋款清單", len(synced))
        else:
            logger.warning("已指定 --sync-drive 但未設定 GOOGLE_DRIVE_SHOES_URL")

    if args.demo:
        garmin_data = generate_demo_data(target_date)
        if args.demo_steps is not None:
            garmin_data["summary"]["total_steps"] = max(0, int(args.demo_steps))
    else:
        api = login_garmin(interactive=False)
        garmin_data = fetch_daily_data(api, target_date)

    # Fallback to Android (Google Fit) only when Garmin has 0 steps
    if int((garmin_data.get("summary") or {}).get("total_steps", 0) or 0) == 0:
        try:
            android_map = collect_android_steps()
            garmin_data, used_fallback = apply_android_fallback(garmin_data, target_date, android_map)
            if used_fallback:
                logger.info("Garmin 當日步數為 0，已改用 Android Google Fit 備援步數 (%s)", target_date)
        except Exception as exc:
            logger.warning("Android 備援讀取失敗（維持 Garmin 原結果）：%s", exc)

    if not args.dry_run:
        json_path = save_as_json(garmin_data, DEFAULT_OUTPUT_DIR)
        save_as_csv(garmin_data, DEFAULT_OUTPUT_DIR)
        logger.info("已儲存 Garmin 數據: %s", json_path)

    summary = garmin_data.get("summary", {})
    activities = garmin_data.get("activities", [])
    total_steps = int(summary.get("total_steps", 0))
    distance_km = float(summary.get("distance_km", 0.0))
    floors_asc = float(summary.get("floors_ascended", 0.0))
    floors_desc = float(summary.get("floors_descended", 0.0))

    logger.info(
        "數據摘要 [%s] 步數: %s | 距離: %.2f km | 上樓: %.1f | 下樓: %.1f | 活動數: %d",
        target_date,
        f"{total_steps:,}",
        distance_km,
        floors_asc,
        floors_desc,
        len(activities),
    )

    if args.auto_log:
        day_info = classify_taiwan_day(target_date)
        weather = fetch_morning_weather(target_date=target_date, rain_threshold=rain_threshold)
        shoes_df = load_shoes()
        log_df = load_daily_log()
        decision = evaluate_daily_rules(
            date_str=target_date,
            total_steps=total_steps,
            day_info=day_info,
            weather=weather,
            shoes_df=shoes_df,
            log_df=log_df,
            alert_steps_threshold=alert_steps,
            rain_threshold=rain_threshold,
            warn_pct=warn_pct,
        )
        if decision.should_auto_log and decision.recommended_shoe_id and not args.dry_run:
            res = log_daily_wear(
                date_str=target_date,
                shoe_id=decision.recommended_shoe_id,
                steps=total_steps,
                distance_km=distance_km,
                floors_ascended=floors_asc,
                floors_descended=floors_desc,
                activities_count=len(activities),
                garmin_gear=_collect_gear_str(activities),
                overload_threshold=overload_steps,
                notes="; ".join(decision.trigger_reasons),
                decision_rule=decision.decision_rule,
                morning_rain_prob=weather.morning_max_rain_prob,
                confirmed=True,
                source=str(garmin_data.get("source") or "garmin"),
                device_name=str(garmin_data.get("device_name") or ""),
            )
            logger.info("已依規則寫入 %s，累積步數 -> %s", res["shoe_id"], f"{res['new_total_steps']:,}")

    logger.info("=== Garmin 每日數據收集結束 (%s) ===", target_date)


if __name__ == "__main__":
    main()
