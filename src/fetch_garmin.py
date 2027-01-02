"""Garmin Connect daily stats & activity fetcher with local token caching."""

from __future__ import annotations

import argparse
import csv
import getpass
import json
import os
import sys
import time
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any

from dotenv import load_dotenv
from garminconnect import Garmin

load_dotenv()

DEFAULT_TOKENSTORE = Path(os.getenv("GARMIN_TOKENSTORE", "~/.garminconnect")).expanduser()
DEFAULT_OUTPUT_DIR = Path(__file__).resolve().parent.parent / "data" / "garmin_data"

CADENCE_KEYS = (
    "averageRunningCadenceInStepsPerMinute",
    "averageWalkCadenceInStepsPerMinute",
    "averageBikingCadenceInRevPerMinute",
)


def _prompt_mfa() -> str:
    """Prompt user for MFA code when interactive login requires it."""
    return input("請輸入 Garmin MFA 驗證碼: ").strip()


def _resolve_tokenstore(tokenstore: Path | str | None) -> Path:
    if tokenstore is None:
        raw = os.getenv("GARMIN_TOKENSTORE", "~/.garminconnect")
        return Path(raw).expanduser()
    return Path(tokenstore).expanduser()


def _dump_tokens(garmin: Garmin, tokenstore_path: Path) -> None:
    """Persist Garmin auth tokens across garminconnect v0.3+ (client.dump) and v0.2 (garth.dump)."""
    tokenstore_path.mkdir(parents=True, exist_ok=True)
    if hasattr(garmin, "client") and hasattr(garmin.client, "dump"):
        garmin.client.dump(str(tokenstore_path))
    elif hasattr(garmin, "garth") and hasattr(garmin.garth, "dump"):
        garmin.garth.dump(str(tokenstore_path))


def login_garmin(
    tokenstore: Path | str | None = None,
    email: str | None = None,
    password: str | None = None,
    interactive: bool = True,
) -> Garmin:
    """Authenticate with Garmin Connect, preferring cached local tokens."""
    load_dotenv(override=True)
    tokenstore_path = _resolve_tokenstore(tokenstore)

    if tokenstore_path.exists() and any(tokenstore_path.iterdir()):
        try:
            garmin = Garmin()
            garmin.login(str(tokenstore_path))
            return garmin
        except Exception:
            pass

    resolved_email = email or os.getenv("GARMIN_EMAIL")
    resolved_password = password or os.getenv("GARMIN_PASSWORD")

    if (not resolved_email or not resolved_password) and interactive and sys.stdin.isatty():
        if not resolved_email:
            resolved_email = input("請輸入 Garmin 帳號 (Email): ").strip()
        if not resolved_password:
            resolved_password = getpass.getpass("請輸入 Garmin 密碼: ")

    if not resolved_email or not resolved_password:
        raise RuntimeError(
            "找不到有效的 Garmin 本地快取 Token 或登入帳密。"
            "請先設定 .env 中的 GARMIN_EMAIL / GARMIN_PASSWORD，"
            "或在終端機執行 `python fetch_garmin.py` 完成首次登入以建立快取。"
        )

    garmin = Garmin(
        email=resolved_email,
        password=resolved_password,
        prompt_mfa=_prompt_mfa if interactive else None,
    )
    garmin.login()

    _dump_tokens(garmin, tokenstore_path)
    return garmin


def _extract_gear_names(gear_items: Any) -> list[str]:
    """Extract deduplicated gear names from get_activity_gear() response."""
    if not gear_items:
        return []

    items = gear_items if isinstance(gear_items, list) else [gear_items]
    names: list[str] = []
    seen: set[str] = set()

    for item in items:
        if not isinstance(item, dict):
            continue
        display_name = (item.get("displayName") or "").strip()
        custom_model = (item.get("customMakeModel") or "").strip()
        make = (item.get("gearMakeName") or "").strip()
        model = (item.get("gearModelName") or "").strip()
        fallback = f"{make} {model}".strip()

        name = display_name or custom_model or fallback
        if name and name not in seen:
            seen.add(name)
            names.append(name)

    return names


def _extract_cadence(activity: dict[str, Any]) -> float | None:
    """Extract average cadence (spm/rpm) from an activity summary dict."""
    for key in CADENCE_KEYS:
        val = activity.get(key)
        if val is not None:
            try:
                return round(float(val), 1)
            except (TypeError, ValueError):
                continue
    return None


def _validate_date(target_date: str) -> str:
    """Validate YYYY-MM-DD date string."""
    datetime.strptime(target_date, "%Y-%m-%d")
    return target_date


def _resolve_device_name(api: Garmin) -> str:
    """Resolve the user's real Garmin device display name (cached per api session)."""
    cached = getattr(api, "_cached_device_name", None)
    if isinstance(cached, str) and cached:
        return cached

    name = ""
    try:
        last_used = api.get_device_last_used() or {}
        if isinstance(last_used, dict):
            for key in ("lastUsedDeviceName", "productDisplayName", "deviceName", "displayName"):
                val = str(last_used.get(key) or "").strip()
                if val:
                    name = val
                    break
    except Exception:
        pass

    if not name:
        try:
            devices = api.get_devices() or []
            if isinstance(devices, list) and devices:
                chosen = next(
                    (
                        d for d in devices
                        if isinstance(d, dict) and (d.get("primaryDevice") or d.get("primaryActivityTrackerIndicator"))
                    ),
                    devices[0],
                )
                if isinstance(chosen, dict):
                    for key in ("productDisplayName", "displayName", "deviceTypeSimpleName", "partNumber"):
                        val = str(chosen.get(key) or "").strip()
                        if val:
                            name = val
                            break
        except Exception:
            pass

    resolved = name or "Garmin Device"
    try:
        setattr(api, "_cached_device_name", resolved)
    except Exception:
        pass
    return resolved


def fetch_daily_data(api: Garmin, target_date: str) -> dict[str, Any]:
    """Fetch daily wellness summary and all activities with gear for target_date."""
    _validate_date(target_date)

    stats = api.get_stats(target_date) or {}
    total_steps = int(stats.get("totalSteps") or 0)
    distance_meters = float(stats.get("totalDistanceMeters") or 0.0)
    distance_km = round(distance_meters / 1000.0, 2)
    floors_ascended = round(float(stats.get("floorsAscended") or 0.0), 1)
    floors_descended = round(float(stats.get("floorsDescended") or 0.0), 1)

    raw_activities = api.get_activities_by_date(target_date, target_date) or []
    activities: list[dict[str, Any]] = []

    for act in raw_activities:
        if not isinstance(act, dict):
            continue
        activity_id = act.get("activityId")
        activity_type_obj = act.get("activityType")
        activity_type = (
            activity_type_obj.get("typeKey", "")
            if isinstance(activity_type_obj, dict)
            else ""
        )

        gear_names: list[str] = []
        if activity_id is not None:
            try:
                gear_raw = api.get_activity_gear(activity_id)
                gear_names = _extract_gear_names(gear_raw)
            except Exception:
                gear_names = []

        activities.append(
            {
                "activity_id": activity_id,
                "activity_name": act.get("activityName") or "未命名活動",
                "activity_type": activity_type,
                "start_time_local": act.get("startTimeLocal") or "",
                "duration_min": round(float(act.get("duration") or 0.0) / 60.0, 1),
                "distance_km": round(float(act.get("distance") or 0.0) / 1000.0, 2),
                "steps": int(act.get("steps") or 0),
                "avg_cadence_spm": _extract_cadence(act),
                "avg_hr": act.get("averageHR"),
                "max_hr": act.get("maxHR"),
                "calories": int(act.get("calories") or 0),
                "gear_names": gear_names,
            }
        )

    # Optional sleep data (gracefully ignored if unavailable)
    sleep_hours: float | None = None
    sleep_score: int | None = None
    deep_sleep_hours: float | None = None
    light_sleep_hours: float | None = None
    rem_sleep_hours: float | None = None
    awake_sleep_hours: float | None = None
    sleep_goal_hours: float | None = None
    overnight_hrv: float | None = None
    skin_temp_dev_c: float | None = None
    try:
        sleep_raw = api.get_sleep_data(target_date) or {}
        daily_sleep = sleep_raw.get("dailySleepDTO") or {} if isinstance(sleep_raw, dict) else {}
        sleep_sec = float(daily_sleep.get("sleepTimeSeconds") or 0.0)
        if sleep_sec > 0:
            sleep_hours = round(sleep_sec / 3600.0, 2)
        deep_sec = float(daily_sleep.get("deepSleepSeconds") or 0.0)
        if deep_sec > 0:
            deep_sleep_hours = round(deep_sec / 3600.0, 2)
        light_sec = float(daily_sleep.get("lightSleepSeconds") or 0.0)
        if light_sec > 0:
            light_sleep_hours = round(light_sec / 3600.0, 2)
        rem_sec = float(daily_sleep.get("remSleepSeconds") or 0.0)
        if rem_sec > 0:
            rem_sleep_hours = round(rem_sec / 3600.0, 2)
        awake_sec = float(daily_sleep.get("awakeSleepSeconds") or 0.0)
        if awake_sec > 0:
            awake_sleep_hours = round(awake_sec / 3600.0, 2)
        overall_score = ((daily_sleep.get("sleepScores") or {}).get("overall") or {}).get("value")
        if overall_score is not None:
            sleep_score = int(overall_score)
        sleep_need = daily_sleep.get("sleepNeed") or {}
        need_min = float(sleep_need.get("actual") or sleep_need.get("baseline") or 0.0)
        if need_min > 0:
            sleep_goal_hours = round(need_min / 60.0, 2)
        raw_hrv = sleep_raw.get("avgOvernightHrv") if isinstance(sleep_raw, dict) else None
        if raw_hrv is not None:
            overnight_hrv = round(float(raw_hrv), 1)
        raw_temp = sleep_raw.get("avgSkinTempDeviationC") if isinstance(sleep_raw, dict) else None
        if raw_temp is not None:
            skin_temp_dev_c = round(float(raw_temp), 2)
    except Exception:
        pass

    # Optional fitness age & BMI (gracefully ignored if unavailable)
    fitness_age: float | None = None
    chronological_age: int | None = None
    fitness_age_target: float | None = None
    bmi_val: float | None = None
    try:
        fa = api.get_fitnessage_data(target_date) or {}
        if isinstance(fa, dict):
            if fa.get("fitnessAge") is not None:
                fitness_age = round(float(fa["fitnessAge"]), 1)
            if fa.get("chronologicalAge") is not None:
                chronological_age = int(fa["chronologicalAge"])
            if fa.get("achievableFitnessAge") is not None:
                fitness_age_target = round(float(fa["achievableFitnessAge"]), 1)
            bmi_comp = ((fa.get("components") or {}).get("bmi") or {}).get("value")
            if bmi_comp is not None:
                bmi_val = round(float(bmi_comp), 1)
    except Exception:
        pass

    return {
        "date": target_date,
        "fetched_at": datetime.now().isoformat(timespec="seconds"),
        "source": "garmin",
        "device_name": _resolve_device_name(api),
        "summary": {
            "total_steps": total_steps,
            "daily_step_goal": int(stats.get("dailyStepGoal") or 10000),
            "distance_km": distance_km,
            "floors_ascended": floors_ascended,
            "floors_descended": floors_descended,
            "floors_goal": int(stats.get("userFloorsAscendedGoal") or stats.get("floorsAscendedGoal") or 10),
            "active_kcal": int(stats.get("activeKilocalories") or 0),
            "total_kcal": int(stats.get("totalKilocalories") or 0),
            "resting_hr": stats.get("restingHeartRate"),
            "min_hr": stats.get("minHeartRate"),
            "max_hr": stats.get("maxHeartRate"),
            "avg_stress": stats.get("averageStressLevel"),
            "body_battery_high": stats.get("bodyBatteryHighestValue"),
            "body_battery_low": stats.get("bodyBatteryLowestValue"),
            "body_battery_charged": stats.get("bodyBatteryChargedValue"),
            "body_battery_drained": stats.get("bodyBatteryDrainedValue"),
            "moderate_intensity_min": int(stats.get("moderateIntensityMinutes") or 0),
            "vigorous_intensity_min": int(stats.get("vigorousIntensityMinutes") or 0),
            "sleep_hours": sleep_hours,
            "sleep_score": sleep_score,
            "deep_sleep_hours": deep_sleep_hours,
            "light_sleep_hours": light_sleep_hours,
            "rem_sleep_hours": rem_sleep_hours,
            "awake_sleep_hours": awake_sleep_hours,
            "sleep_goal_hours": sleep_goal_hours,
            "overnight_hrv": overnight_hrv,
            "skin_temp_dev_c": skin_temp_dev_c,
            "fitness_age": fitness_age,
            "chronological_age": chronological_age,
            "fitness_age_target": fitness_age_target,
            "bmi": bmi_val,
        },
        "activities": activities,
    }


def generate_demo_data(target_date: str) -> dict[str, Any]:
    """Generate realistic mock Garmin data for local testing without credentials."""
    _validate_date(target_date)
    return {
        "date": target_date,
        "fetched_at": datetime.now().isoformat(timespec="seconds"),
        "source": "demo",
        "device_name": "Demo Device",
        "summary": {
            "total_steps": 16420,
            "daily_step_goal": 10000,
            "distance_km": 12.65,
            "floors_ascended": 14.0,
            "floors_descended": 12.0,
            "floors_goal": 10,
            "active_kcal": 620,
            "total_kcal": 2180,
            "resting_hr": 56,
            "min_hr": 51,
            "max_hr": 162,
            "avg_stress": 28,
            "body_battery_high": 88,
            "body_battery_low": 34,
            "body_battery_charged": 54,
            "body_battery_drained": 38,
            "moderate_intensity_min": 32,
            "vigorous_intensity_min": 18,
            "sleep_hours": 7.25,
            "sleep_score": 82,
            "deep_sleep_hours": 1.35,
            "light_sleep_hours": 4.05,
            "rem_sleep_hours": 1.65,
            "awake_sleep_hours": 0.25,
            "sleep_goal_hours": 7.5,
            "overnight_hrv": 46.0,
            "skin_temp_dev_c": 0.1,
            "fitness_age": 34.2,
            "chronological_age": 35,
            "fitness_age_target": 29.5,
            "bmi": 24.5,
        },
        "activities": [
            {
                "activity_id": 900001,
                "activity_name": "Morning Run",
                "activity_type": "running",
                "start_time_local": f"{target_date} 06:45:00",
                "duration_min": 42.5,
                "distance_km": 7.45,
                "steps": 7420,
                "avg_cadence_spm": 174.5,
                "avg_hr": 148,
                "max_hr": 162,
                "calories": 430,
                "gear_names": ["ASICS Gel-Kayano 31"],
            },
            {
                "activity_id": 900002,
                "activity_name": "Evening Walk",
                "activity_type": "walking",
                "start_time_local": f"{target_date} 19:20:00",
                "duration_min": 35.0,
                "distance_km": 3.10,
                "steps": 4120,
                "avg_cadence_spm": 116.0,
                "avg_hr": 104,
                "max_hr": 118,
                "calories": 190,
                "gear_names": ["New Balance 1080v14"],
            },
        ],
    }


def save_as_json(data: dict[str, Any], output_dir: Path | str = DEFAULT_OUTPUT_DIR) -> Path:
    """Save fetched daily Garmin payload as JSON."""
    out_dir = Path(output_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    out_path = out_dir / f"garmin_{data['date']}.json"
    out_path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    return out_path


def save_as_csv(
    data: dict[str, Any], output_dir: Path | str = DEFAULT_OUTPUT_DIR
) -> tuple[Path, Path]:
    """Save fetched daily Garmin summary and activities as UTF-8 BOM CSV files."""
    out_dir = Path(output_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    target_date = data["date"]

    summary_path = out_dir / f"garmin_{target_date}_summary.csv"
    summary = data.get("summary", {})
    with summary_path.open("w", newline="", encoding="utf-8-sig") as f:
        writer = csv.DictWriter(
            f,
            fieldnames=[
                "date",
                "source",
                "fetched_at",
                "total_steps",
                "distance_km",
                "floors_ascended",
                "floors_descended",
            ],
        )
        writer.writeheader()
        writer.writerow(
            {
                "date": target_date,
                "source": data.get("source", ""),
                "fetched_at": data.get("fetched_at", ""),
                "total_steps": summary.get("total_steps", 0),
                "distance_km": summary.get("distance_km", 0.0),
                "floors_ascended": summary.get("floors_ascended", 0.0),
                "floors_descended": summary.get("floors_descended", 0.0),
            }
        )

    activities_path = out_dir / f"garmin_{target_date}_activities.csv"
    with activities_path.open("w", newline="", encoding="utf-8-sig") as f:
        writer = csv.DictWriter(
            f,
            fieldnames=[
                "date",
                "activity_id",
                "activity_name",
                "activity_type",
                "start_time_local",
                "duration_min",
                "distance_km",
                "steps",
                "avg_cadence_spm",
                "gear_names",
            ],
        )
        writer.writeheader()
        for act in data.get("activities", []):
            writer.writerow(
                {
                    "date": target_date,
                    "activity_id": act.get("activity_id", ""),
                    "activity_name": act.get("activity_name", ""),
                    "activity_type": act.get("activity_type", ""),
                    "start_time_local": act.get("start_time_local", ""),
                    "duration_min": act.get("duration_min", 0.0),
                    "distance_km": act.get("distance_km", 0.0),
                    "steps": act.get("steps", 0),
                    "avg_cadence_spm": act.get("avg_cadence_spm", ""),
                    "gear_names": "; ".join(act.get("gear_names", [])),
                }
            )

    return summary_path, activities_path


def load_garmin_json(
    target_date: str, output_dir: Path | str = DEFAULT_OUTPUT_DIR
) -> dict[str, Any] | None:
    """Load cached daily Garmin JSON if present."""
    json_path = Path(output_dir) / f"garmin_{target_date}.json"
    if not json_path.exists():
        return None
    return json.loads(json_path.read_text(encoding="utf-8"))


def _build_target_dates(
    target_date: str,
    days: int | None,
    start_date: str | None,
    end_date: str | None,
) -> list[str]:
    """Resolve target date list (newest first) from CLI options."""
    if start_date or end_date:
        resolved_end = end_date or target_date
        _validate_date(resolved_end)
        end_dt = datetime.strptime(resolved_end, "%Y-%m-%d").date()
        if start_date:
            _validate_date(start_date)
            start_dt = datetime.strptime(start_date, "%Y-%m-%d").date()
            if start_dt > end_dt:
                raise ValueError("--start-date 不可晚於 --end-date")
            total = (end_dt - start_dt).days + 1
            return [(end_dt - timedelta(days=offset)).isoformat() for offset in range(total)]
        if days is not None:
            if days < 1:
                raise ValueError("--days 必須大於等於 1")
            return [(end_dt - timedelta(days=offset)).isoformat() for offset in range(days)]
        return [resolved_end]

    _validate_date(target_date)
    if days is None:
        return [target_date]
    if days < 1:
        raise ValueError("--days 必須大於等於 1")
    base_dt = datetime.strptime(target_date, "%Y-%m-%d").date()
    return [(base_dt - timedelta(days=offset)).isoformat() for offset in range(days)]


def _has_existing_outputs(target_date: str, output_dir: Path | str, fmt: str) -> bool:
    """Return True when all requested output files for target_date already exist."""
    base = Path(output_dir)
    checks: list[Path] = []
    if fmt in ("json", "both"):
        checks.append(base / f"garmin_{target_date}.json")
    if fmt in ("csv", "both"):
        checks.append(base / f"garmin_{target_date}_summary.csv")
        checks.append(base / f"garmin_{target_date}_activities.csv")
    return bool(checks) and all(p.exists() for p in checks)


def main() -> None:
    parser = argparse.ArgumentParser(
        description="抓取指定日期或區間的 Garmin 步數、距離、樓層與活動/Gear 數據"
    )
    parser.add_argument(
        "--date",
        default=date.today().isoformat(),
        help="目標日期 (YYYY-MM-DD)，預設為今日；搭配 --days 時作為結束日",
    )
    parser.add_argument(
        "--days",
        type=int,
        default=None,
        help="由 --date 或 --end-date 往前批量抓取 N 天（建議單次 30~90 天）",
    )
    parser.add_argument(
        "--start-date",
        default=None,
        help="批量抓取起始日 (YYYY-MM-DD)，需搭配 --end-date 或 --date",
    )
    parser.add_argument(
        "--end-date",
        default=None,
        help="批量抓取結束日 (YYYY-MM-DD)，預設為 --date",
    )
    parser.add_argument(
        "--delay",
        type=float,
        default=1.2,
        help="批量抓取時每日之間的間隔秒數（預設 1.2 秒）",
    )
    parser.add_argument(
        "--skip-existing",
        action="store_true",
        help="跳過輸出目錄中已存在對應檔案的日期（支援斷點續抓）",
    )
    parser.add_argument(
        "--format",
        choices=["json", "csv", "both"],
        default="json",
        help="輸出格式：json、csv 或 both（預設 json）",
    )
    parser.add_argument(
        "--output-dir",
        default=str(DEFAULT_OUTPUT_DIR),
        help="輸出目錄（預設 ./data/garmin_data）",
    )
    parser.add_argument(
        "--tokenstore",
        default=str(DEFAULT_TOKENSTORE),
        help="Garmin Token 本地快取目錄",
    )
    parser.add_argument(
        "--demo",
        action="store_true",
        help="使用模擬數據測試，不連線至 Garmin",
    )
    args = parser.parse_args()

    if args.delay < 0:
        raise ValueError("--delay 不可為負數")

    target_dates = _build_target_dates(
        target_date=args.date,
        days=args.days,
        start_date=args.start_date,
        end_date=args.end_date,
    )

    pending_dates = [
        d for d in target_dates
        if not (args.skip_existing and _has_existing_outputs(d, args.output_dir, args.format))
    ]
    skipped_count = len(target_dates) - len(pending_dates)
    if skipped_count:
        print(f"已跳過 {skipped_count} 天既有的檔案。")
    if not pending_dates:
        print("所有目標日期皆已存在，無須重新抓取。")
        return

    api = None
    if not args.demo:
        api = login_garmin(tokenstore=args.tokenstore, interactive=True)

    fetched_count = 0
    for idx, target_date in enumerate(pending_dates):
        try:
            data = (
                generate_demo_data(target_date)
                if args.demo
                else fetch_daily_data(api, target_date)
            )
        except Exception as exc:
            print(
                f"[{target_date}] 抓取失敗，已中止（本次已完成 {fetched_count} 天，可加 --skip-existing 續抓）：{exc}",
                file=sys.stderr,
            )
            sys.exit(1)

        if args.format in ("json", "both"):
            json_path = save_as_json(data, args.output_dir)
            print(f"已儲存 JSON: {json_path}")

        if args.format in ("csv", "both"):
            summary_path, activities_path = save_as_csv(data, args.output_dir)
            print(f"已儲存 Summary CSV: {summary_path}")
            print(f"已儲存 Activities CSV: {activities_path}")

        summary = data["summary"]
        print(
            f"[{data['date']}] 總步數: {summary['total_steps']:,} | "
            f"距離: {summary['distance_km']} km | "
            f"上樓: {summary['floors_ascended']} | 下樓: {summary['floors_descended']} | "
            f"活動數: {len(data['activities'])}"
        )
        fetched_count += 1

        if idx < len(pending_dates) - 1 and args.delay > 0:
            time.sleep(args.delay)

    if len(target_dates) > 1:
        print(f"批量抓取完成：成功 {fetched_count} 天，跳過 {skipped_count} 天。")


if __name__ == "__main__":
    main()
