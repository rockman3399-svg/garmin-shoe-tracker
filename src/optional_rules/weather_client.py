"""Free Open-Meteo weather client for morning precipitation probability."""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from typing import Any

import requests
from dotenv import load_dotenv

load_dotenv()

OPEN_METEO_URL = "https://api.open-meteo.com/v1/forecast"


@dataclass(frozen=True)
class WeatherReport:
    date_str: str
    location_name: str
    morning_max_rain_prob: int | None
    morning_hourly: dict[str, int] = field(default_factory=dict)
    is_rainy: bool = False
    source: str = "open-meteo"
    error: str | None = None


def _env_float(key: str, default: float) -> float:
    try:
        return float(os.getenv(key, str(default)))
    except ValueError:
        return default


def _env_int(key: str, default: int) -> int:
    try:
        return int(os.getenv(key, str(default)))
    except ValueError:
        return default


def fetch_morning_weather(
    target_date: str,
    lat: float | None = None,
    lon: float | None = None,
    timezone: str | None = None,
    location_name: str | None = None,
    rain_threshold: int | None = None,
    demo_rain_prob: int | None = None,
) -> WeatherReport:
    """Fetch 06:00-12:00 hourly precipitation probability from Open-Meteo."""
    load_dotenv()
    resolved_lat = lat if lat is not None else _env_float("WEATHER_LAT", 24.8138)
    resolved_lon = lon if lon is not None else _env_float("WEATHER_LON", 120.9675)
    resolved_tz = timezone or os.getenv("WEATHER_TIMEZONE", "Asia/Taipei")
    resolved_loc = location_name or os.getenv("WEATHER_LOCATION_NAME", "Hsinchu")
    threshold = rain_threshold if rain_threshold is not None else _env_int("RAIN_PROB_THRESHOLD", 60)

    if demo_rain_prob is not None:
        prob = max(0, min(100, int(demo_rain_prob)))
        return WeatherReport(
            date_str=target_date,
            location_name=resolved_loc,
            morning_max_rain_prob=prob,
            morning_hourly={f"{target_date}T08:00": prob},
            is_rainy=prob > threshold,
            source="demo",
            error=None,
        )

    params: dict[str, Any] = {
        "latitude": resolved_lat,
        "longitude": resolved_lon,
        "hourly": "precipitation_probability",
        "timezone": resolved_tz,
        "start_date": target_date,
        "end_date": target_date,
    }

    try:
        resp = requests.get(OPEN_METEO_URL, params=params, timeout=15)
        resp.raise_for_status()
        payload = resp.json()
        hourly = payload.get("hourly") or {}
        times = hourly.get("time") or []
        probs = hourly.get("precipitation_probability") or []

        morning_hourly: dict[str, int] = {}
        prefix = f"{target_date}T"
        for ts, prob in zip(times, probs):
            if not isinstance(ts, str) or not ts.startswith(prefix):
                continue
            try:
                hour = int(ts[len(prefix) : len(prefix) + 2])
            except ValueError:
                continue
            if 6 <= hour <= 12 and prob is not None:
                morning_hourly[ts] = int(prob)

        if not morning_hourly:
            return WeatherReport(
                date_str=target_date,
                location_name=resolved_loc,
                morning_max_rain_prob=None,
                morning_hourly={},
                is_rainy=False,
                source="unavailable",
                error="Open-Meteo 未回傳該日期上午時段降雨機率（可能超出預報天數範圍）",
            )

        max_prob = max(morning_hourly.values())
        return WeatherReport(
            date_str=target_date,
            location_name=resolved_loc,
            morning_max_rain_prob=max_prob,
            morning_hourly=morning_hourly,
            is_rainy=max_prob > threshold,
            source="open-meteo",
            error=None,
        )
    except Exception as exc:
        return WeatherReport(
            date_str=target_date,
            location_name=resolved_loc,
            morning_max_rain_prob=None,
            morning_hourly={},
            is_rainy=False,
            source="unavailable",
            error=str(exc),
        )
