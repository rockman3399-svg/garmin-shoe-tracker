"""Taiwan workday, weekend, and national holiday classifier."""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path
from typing import Any

import holidays

DEFAULT_OVERRIDE_PATH = Path(__file__).resolve().parent / "tw_holidays_override.json"

_WEEKDAY_NAMES = ("週一", "週二", "週三", "週四", "週五", "週六", "週日")


@dataclass(frozen=True)
class DayTypeInfo:
    date_str: str
    weekday: int
    is_weekend: bool
    is_tw_holiday: bool
    is_workday: bool
    reason: str


def _parse_date(target_date: str | date) -> date:
    if isinstance(target_date, date):
        return target_date
    return datetime.strptime(target_date, "%Y-%m-%d").date()


def load_overrides(path: Path | None = None) -> dict[str, Any]:
    """Load optional tw_holidays_override.json for makeup workdays & extra holidays."""
    target = path or DEFAULT_OVERRIDE_PATH
    if not target.exists():
        return {"extra_holidays": {}, "makeup_workdays": []}
    try:
        data = json.loads(target.read_text(encoding="utf-8"))
        return {
            "extra_holidays": data.get("extra_holidays") or {},
            "makeup_workdays": data.get("makeup_workdays") or [],
        }
    except Exception:
        return {"extra_holidays": {}, "makeup_workdays": []}


def classify_taiwan_day(
    target_date: str | date,
    override_path: Path | None = None,
) -> DayTypeInfo:
    """Classify a date as Taiwan workday vs weekend/holiday."""
    d = _parse_date(target_date)
    date_str = d.isoformat()
    weekday = d.weekday()
    weekday_label = _WEEKDAY_NAMES[weekday]

    overrides = load_overrides(override_path)
    makeup_workdays = set(overrides.get("makeup_workdays", []))
    extra_holidays = overrides.get("extra_holidays", {})

    if date_str in makeup_workdays:
        return DayTypeInfo(
            date_str=date_str,
            weekday=weekday,
            is_weekend=weekday >= 5,
            is_tw_holiday=False,
            is_workday=True,
            reason=f"補班日 ({weekday_label})",
        )

    if date_str in extra_holidays:
        holiday_name = str(extra_holidays[date_str] or "自訂假日")
        return DayTypeInfo(
            date_str=date_str,
            weekday=weekday,
            is_weekend=weekday >= 5,
            is_tw_holiday=True,
            is_workday=False,
            reason=f"國定/自訂假日：{holiday_name}",
        )

    tw_holidays = holidays.country_holidays("TW", years=d.year)
    if d in tw_holidays:
        holiday_name = str(tw_holidays.get(d) or "國定假日")
        return DayTypeInfo(
            date_str=date_str,
            weekday=weekday,
            is_weekend=weekday >= 5,
            is_tw_holiday=True,
            is_workday=False,
            reason=f"台灣國定假日：{holiday_name}",
        )

    if weekday >= 5:
        return DayTypeInfo(
            date_str=date_str,
            weekday=weekday,
            is_weekend=True,
            is_tw_holiday=False,
            is_workday=False,
            reason=f"週末假日 ({weekday_label})",
        )

    return DayTypeInfo(
        date_str=date_str,
        weekday=weekday,
        is_weekend=False,
        is_tw_holiday=False,
        is_workday=True,
        reason=f"平日工作日 ({weekday_label})",
    )
