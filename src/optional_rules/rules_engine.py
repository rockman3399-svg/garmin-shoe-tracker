"""Automated shoe rotation rules engine & anomaly trigger evaluator."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

import pandas as pd

from src.shoe_store import find_shoe_by_slot, get_last_rotation_slot, get_shoe_limit_status
from src.optional_rules.tw_calendar import DayTypeInfo
from src.optional_rules.weather_client import WeatherReport


@dataclass
class RuleDecision:
    date_str: str
    day_info: DayTypeInfo
    weather: WeatherReport
    total_steps: int
    recommended_shoe_id: str | None
    recommended_shoe_label: str
    decision_rule: str
    should_auto_log: bool
    needs_confirmation: bool
    trigger_reasons: list[str] = field(default_factory=list)
    limit_alerts: list[dict[str, Any]] = field(default_factory=list)


def _format_shoe(row: pd.Series | None) -> str:
    if row is None:
        return "待手動選擇"
    return f"{row['shoe_id']} | {row['brand']} {row['model']} ({row['slot']})"


def evaluate_daily_rules(
    date_str: str,
    total_steps: int,
    day_info: DayTypeInfo,
    weather: WeatherReport,
    shoes_df: pd.DataFrame,
    log_df: pd.DataFrame,
    alert_steps_threshold: int = 8000,
    rain_threshold: int = 60,
    warn_pct: float = 80.0,
) -> RuleDecision:
    """Evaluate Taiwan workday rotation, rain backup override, and anomaly triggers."""
    slot3_shoe = find_shoe_by_slot(shoes_df, "Slot 3")
    slot4_shoe = find_shoe_by_slot(shoes_df, "Slot 4")
    rain_shoe = find_shoe_by_slot(shoes_df, "Rain")

    slot3_id = str(slot3_shoe["shoe_id"]) if slot3_shoe is not None else None
    slot4_id = str(slot4_shoe["shoe_id"]) if slot4_shoe is not None else None

    trigger_reasons: list[str] = []
    if weather.is_rainy:
        trigger_reasons.append(
            f"上午降雨機率 {weather.morning_max_rain_prob}% (> {rain_threshold}%)"
        )
    if total_steps > alert_steps_threshold:
        trigger_reasons.append(
            f"當日步數 {total_steps:,} 步 (> {alert_steps_threshold:,} 步)"
        )
    if not day_info.is_workday:
        trigger_reasons.append(f"非工作日（{day_info.reason}）")

    recommended_shoe: pd.Series | None = None
    decision_rule = "weekend_holiday_pending"
    should_auto_log = False
    needs_confirmation = False

    if weather.is_rainy and rain_shoe is not None:
        recommended_shoe = rain_shoe
        decision_rule = "rain_backup_auto"
        should_auto_log = True
        needs_confirmation = True
    elif not day_info.is_workday:
        recommended_shoe = None
        decision_rule = "weekend_holiday_pending"
        should_auto_log = False
        needs_confirmation = True
    else:
        last_rot_id = get_last_rotation_slot(
            log_df, slot3_id, slot4_id, before_date=date_str
        )
        if last_rot_id == slot3_id and slot4_shoe is not None:
            recommended_shoe = slot4_shoe
            decision_rule = "auto_workday_slot4"
        elif slot3_shoe is not None:
            recommended_shoe = slot3_shoe
            decision_rule = "auto_workday_slot3"
        elif slot4_shoe is not None:
            recommended_shoe = slot4_shoe
            decision_rule = "auto_workday_slot4"

        should_auto_log = recommended_shoe is not None
        needs_confirmation = total_steps > alert_steps_threshold

    limit_alerts: list[dict[str, Any]] = []
    seen_alert_ids: set[str] = set()

    existing_for_date = log_df[log_df["date"] == date_str] if not log_df.empty else pd.DataFrame()
    prev_shoe_id = str(existing_for_date.iloc[0]["shoe_id"]) if not existing_for_date.empty else None
    prev_steps = int(existing_for_date.iloc[0]["steps"]) if not existing_for_date.empty else 0

    if recommended_shoe is not None:
        rec_id = str(recommended_shoe["shoe_id"])
        net_add = max(0, total_steps - prev_steps) if prev_shoe_id == rec_id else total_steps
        rec_status = get_shoe_limit_status(
            recommended_shoe,
            warn_pct=warn_pct,
            projected_add_steps=net_add if should_auto_log else 0,
        )
        rec_status["is_recommended"] = True
        if rec_status["level"] in ("warning", "exceeded"):
            limit_alerts.append(rec_status)
            seen_alert_ids.add(rec_id)
            trigger_reasons.append(
                f"{rec_id} 累積步數達 {rec_status['usage_pct']}%（接近/超過自覺上限）"
            )
            needs_confirmation = True

    active_shoes = shoes_df[shoes_df["status"] == "active"]
    for _, row in active_shoes.iterrows():
        sid = str(row["shoe_id"])
        if sid in seen_alert_ids:
            continue
        status = get_shoe_limit_status(row, warn_pct=warn_pct)
        status["is_recommended"] = False
        if status["level"] in ("warning", "exceeded"):
            limit_alerts.append(status)
            seen_alert_ids.add(sid)

    return RuleDecision(
        date_str=date_str,
        day_info=day_info,
        weather=weather,
        total_steps=total_steps,
        recommended_shoe_id=str(recommended_shoe["shoe_id"]) if recommended_shoe is not None else None,
        recommended_shoe_label=_format_shoe(recommended_shoe),
        decision_rule=decision_rule,
        should_auto_log=should_auto_log,
        needs_confirmation=needs_confirmation,
        trigger_reasons=trigger_reasons,
        limit_alerts=limit_alerts,
    )
