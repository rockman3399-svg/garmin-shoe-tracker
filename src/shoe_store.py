"""Data persistence layer for shoes_master.csv and daily_log.csv."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pandas as pd

BASE_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = BASE_DIR / "data"
SHOES_CSV = DATA_DIR / "shoes_master.csv"
INSOLES_CSV = DATA_DIR / "insoles_master.csv"
DAILY_LOG_CSV = DATA_DIR / "daily_log.csv"

INSOLES_COLUMNS = ["insole_id", "insole_name", "total_steps", "status", "notes"]

SHOES_COLUMNS = [
    "shoe_id",
    "brand",
    "model",
    "variant",
    "slot",
    "insole",
    "max_steps_limit",
    "start_date",
    "total_steps",
    "status",
    "daily_steps_limit",
    "waterproof",
    "default_insole_id",
    "cost",
    "replaces_shoe_id",
    "retired_date",
    "series",
    "retire_reason",
]

LOG_COLUMNS = [
    "date",
    "shoe_id",
    "insole_id",
    "steps",
    "distance_km",
    "floors_ascended",
    "floors_descended",
    "activities_count",
    "garmin_gear",
    "is_overload",
    "decision_rule",
    "morning_rain_prob",
    "confirmed",
    "source",
    "device_name",
    "notes",
]

_SHOE_STR_COLS = ["shoe_id", "brand", "model", "variant", "slot", "insole", "start_date", "status", "waterproof", "default_insole_id"]
_SHOE_INT_COLS = ["max_steps_limit", "total_steps", "daily_steps_limit", "cost"]


def load_shoes(path: Path = SHOES_CSV) -> pd.DataFrame:
    """Load shoes_master.csv with enforced column types."""
    if not path.exists():
        return pd.DataFrame(columns=SHOES_COLUMNS)

    df = pd.read_csv(path, dtype=str, keep_default_na=False)
    for col in SHOES_COLUMNS:
        if col not in df.columns:
            df[col] = ""
    df = df[SHOES_COLUMNS].copy()

    for col in _SHOE_STR_COLS:
        df[col] = df[col].astype(str).str.strip()
    for col in _SHOE_INT_COLS:
        df[col] = pd.to_numeric(df[col], errors="coerce").fillna(0).astype(int)

    # Default insole id fallback (HOME has no insole)
    empty_default = (df["default_insole_id"] == "") & (df["shoe_id"] != "HOME")
    df.loc[empty_default, "default_insole_id"] = "I00"

    return df


def save_shoes(df: pd.DataFrame, path: Path = SHOES_CSV) -> None:
    """Persist shoes_master.csv."""
    out = df[SHOES_COLUMNS].copy()
    out.to_csv(path, index=False, encoding="utf-8")


def load_insoles(path: Path = INSOLES_CSV) -> pd.DataFrame:
    """Load insoles_master.csv with enforced column types."""
    if not path.exists():
        return pd.DataFrame(columns=INSOLES_COLUMNS)

    df = pd.read_csv(path, dtype=str, keep_default_na=False)
    if df.empty:
        return pd.DataFrame(columns=INSOLES_COLUMNS)

    for col in INSOLES_COLUMNS:
        if col not in df.columns:
            df[col] = ""
    df = df[INSOLES_COLUMNS].copy()
    df["insole_id"] = df["insole_id"].astype(str).str.strip()
    df["insole_name"] = df["insole_name"].astype(str).str.strip()
    df["total_steps"] = pd.to_numeric(df["total_steps"], errors="coerce").fillna(0).astype(int)
    df["status"] = df["status"].astype(str).str.strip().replace("", "active")
    df["notes"] = df["notes"].astype(str)
    return df


def save_insoles(df: pd.DataFrame, path: Path = INSOLES_CSV) -> None:
    """Persist insoles_master.csv."""
    out = df[INSOLES_COLUMNS].copy()
    out.to_csv(path, index=False, encoding="utf-8")


def load_daily_log(path: Path = DAILY_LOG_CSV) -> pd.DataFrame:
    """Load daily_log.csv with enforced column types and backward compatibility."""
    if not path.exists():
        return pd.DataFrame(columns=LOG_COLUMNS)

    df = pd.read_csv(path, dtype=str, keep_default_na=False)
    if df.empty:
        return pd.DataFrame(columns=LOG_COLUMNS)

    defaults: dict[str, Any] = {
        "insole_id": "I00",
        "decision_rule": "",
        "morning_rain_prob": "",
        "confirmed": "True",
        "source": "",
        "device_name": "",
    }
    for col in LOG_COLUMNS:
        if col not in df.columns:
            df[col] = defaults.get(col, "")
    df = df[LOG_COLUMNS].copy()

    df["date"] = df["date"].astype(str).str.strip()
    df["shoe_id"] = df["shoe_id"].astype(str).str.strip()
    df["insole_id"] = df["insole_id"].astype(str).str.strip().replace("", "I00")
    df["steps"] = pd.to_numeric(df["steps"], errors="coerce").fillna(0).astype(int)
    df["distance_km"] = pd.to_numeric(df["distance_km"], errors="coerce").fillna(0.0).astype(float)
    df["floors_ascended"] = pd.to_numeric(df["floors_ascended"], errors="coerce").fillna(0.0).astype(float)
    df["floors_descended"] = pd.to_numeric(df["floors_descended"], errors="coerce").fillna(0.0).astype(float)
    df["activities_count"] = pd.to_numeric(df["activities_count"], errors="coerce").fillna(0).astype(int)
    df["garmin_gear"] = df["garmin_gear"].astype(str)
    df["is_overload"] = df["is_overload"].astype(str).str.lower().isin(["true", "1", "yes"])
    df["decision_rule"] = df["decision_rule"].astype(str).str.strip()
    df["morning_rain_prob"] = df["morning_rain_prob"].astype(str).str.strip()
    df["confirmed"] = df["confirmed"].astype(str).str.lower().isin(["true", "1", "yes", ""])
    df["source"] = df["source"].astype(str).str.strip()
    df["device_name"] = df["device_name"].astype(str).str.strip()
    df["notes"] = df["notes"].astype(str)
    return df


def save_daily_log(df: pd.DataFrame, path: Path = DAILY_LOG_CSV) -> None:
    """Persist daily_log.csv."""
    out = df[LOG_COLUMNS].copy()
    out.to_csv(path, index=False, encoding="utf-8")


def log_daily_wear(
    date_str: str,
    shoe_id: str,
    steps: int,
    distance_km: float = 0.0,
    floors_ascended: float = 0.0,
    floors_descended: float = 0.0,
    activities_count: int = 0,
    garmin_gear: str = "",
    overload_threshold: int = 15000,
    notes: str = "",
    decision_rule: str = "manual",
    morning_rain_prob: float | int | None = None,
    confirmed: bool = True,
    source: str = "",
    device_name: str = "",
    insole_id: str = "I00",
    shoes_path: Path = SHOES_CSV,
    insoles_path: Path = INSOLES_CSV,
    log_path: Path = DAILY_LOG_CSV,
) -> dict[str, Any]:
    """Log or update daily shoe + insole wear and adjust total_steps without double-counting."""
    shoes_df = load_shoes(shoes_path)
    if shoe_id not in shoes_df["shoe_id"].values:
        raise ValueError(f"找不到鞋款 ID: {shoe_id}")

    insoles_df = load_insoles(insoles_path)
    clean_insole_id = "" if shoe_id == "HOME" else (insole_id or "I00").strip()

    steps_int = max(0, int(steps))
    is_overload = steps_int > int(overload_threshold)
    rain_str = "" if morning_rain_prob is None else str(int(round(float(morning_rain_prob))))

    log_df = load_daily_log(log_path)
    existing_mask = log_df["date"] == date_str
    updated_existing = bool(existing_mask.any())

    row_values = [
        date_str,
        shoe_id,
        clean_insole_id,
        steps_int,
        round(float(distance_km), 2),
        round(float(floors_ascended), 1),
        round(float(floors_descended), 1),
        int(activities_count),
        str(garmin_gear),
        bool(is_overload),
        str(decision_rule),
        rain_str,
        bool(confirmed),
        str(source),
        str(device_name),
        str(notes),
    ]

    if updated_existing:
        prev_idx = log_df.index[existing_mask][0]
        prev_shoe_id = str(log_df.at[prev_idx, "shoe_id"])
        prev_insole_id = str(log_df.at[prev_idx, "insole_id"] or "I00")
        prev_steps = int(log_df.at[prev_idx, "steps"])

        prev_shoe_mask = shoes_df["shoe_id"] == prev_shoe_id
        if prev_shoe_mask.any():
            curr_total = int(shoes_df.loc[prev_shoe_mask, "total_steps"].iloc[0])
            shoes_df.loc[prev_shoe_mask, "total_steps"] = max(0, curr_total - prev_steps)

        if (
            not insoles_df.empty
            and prev_insole_id != "I00"
            and prev_insole_id in insoles_df["insole_id"].values
        ):
            prev_in_mask = insoles_df["insole_id"] == prev_insole_id
            curr_in_total = int(insoles_df.loc[prev_in_mask, "total_steps"].iloc[0])
            insoles_df.loc[prev_in_mask, "total_steps"] = max(0, curr_in_total - prev_steps)

        log_df.loc[prev_idx, LOG_COLUMNS] = row_values
    else:
        new_row = pd.DataFrame([dict(zip(LOG_COLUMNS, row_values))])
        log_df = pd.concat([log_df, new_row], ignore_index=True)

    target_mask = shoes_df["shoe_id"] == shoe_id
    new_total_steps = int(shoes_df.loc[target_mask, "total_steps"].iloc[0]) + steps_int
    max_steps_limit = int(shoes_df.loc[target_mask, "max_steps_limit"].iloc[0])
    shoes_df.loc[target_mask, "total_steps"] = new_total_steps

    if (
        not insoles_df.empty
        and clean_insole_id != "I00"
        and clean_insole_id in insoles_df["insole_id"].values
    ):
        in_mask = insoles_df["insole_id"] == clean_insole_id
        insoles_df.loc[in_mask, "total_steps"] = int(insoles_df.loc[in_mask, "total_steps"].iloc[0]) + steps_int
        save_insoles(insoles_df, insoles_path)

    save_shoes(shoes_df, shoes_path)
    save_daily_log(log_df, log_path)

    return {
        "updated_existing": updated_existing,
        "shoe_id": shoe_id,
        "insole_id": clean_insole_id,
        "added_steps": steps_int,
        "new_total_steps": new_total_steps,
        "max_steps_limit": max_steps_limit,
        "is_overload": is_overload,
        "reached_limit": max_steps_limit > 0 and new_total_steps >= max_steps_limit,
    }


def add_shoe(
    shoe_id: str,
    brand: str,
    model: str,
    slot: str,
    insole: str = "原廠鞋墊",
    max_steps_limit: int = 750000,
    start_date: str = "",
    total_steps: int = 0,
    status: str = "stock",
    daily_steps_limit: int = 0,
    waterproof: str = "",
    default_insole_id: str = "I00",
    variant: str = "",
    cost: int = 0,
    replaces_shoe_id: str = "",
    retired_date: str = "",
    series: str = "",
    retire_reason: str = "",
    shoes_path: Path = SHOES_CSV,
) -> None:
    """Append a new shoe to shoes_master.csv."""
    clean_id = shoe_id.strip()
    if not clean_id:
        raise ValueError("shoe_id 不可為空")

    shoes_df = load_shoes(shoes_path)
    if clean_id in shoes_df["shoe_id"].values:
        raise ValueError(f"鞋款 ID '{clean_id}' 已存在")

    new_row = pd.DataFrame(
        [
            {
                "shoe_id": clean_id,
                "brand": brand.strip(),
                "model": model.strip(),
                "variant": variant.strip(),
                "slot": slot.strip(),
                "insole": insole.strip(),
                "max_steps_limit": max(0, int(max_steps_limit)),
                "start_date": start_date.strip(),
                "total_steps": max(0, int(total_steps)),
                "status": status.strip() or "stock",
                "daily_steps_limit": max(0, int(daily_steps_limit)),
                "waterproof": waterproof.strip(),
                "default_insole_id": "" if clean_id == "HOME" else (default_insole_id.strip() or "I00"),
                "cost": max(0, int(cost)),
                "replaces_shoe_id": "" if clean_id == "HOME" else replaces_shoe_id.strip(),
                "retired_date": "" if clean_id == "HOME" else retired_date.strip(),
                "series": "" if clean_id == "HOME" else series.strip(),
                "retire_reason": "" if clean_id == "HOME" else retire_reason.strip(),
            }
        ]
    )
    shoes_df = pd.concat([shoes_df, new_row], ignore_index=True)
    save_shoes(shoes_df, shoes_path)


def update_shoe(
    shoe_id: str,
    brand: str | None = None,
    model: str | None = None,
    variant: str | None = None,
    slot: str | None = None,
    insole: str | None = None,
    max_steps_limit: int | None = None,
    start_date: str | None = None,
    status: str | None = None,
    daily_steps_limit: int | None = None,
    waterproof: str | None = None,
    default_insole_id: str | None = None,
    cost: int | None = None,
    replaces_shoe_id: str | None = None,
    retired_date: str | None = None,
    series: str | None = None,
    retire_reason: str | None = None,
    shoes_path: Path = SHOES_CSV,
) -> None:
    """Update editable fields for an existing shoe without losing total_steps."""
    clean_id = shoe_id.strip()
    shoes_df = load_shoes(shoes_path)
    mask = shoes_df["shoe_id"] == clean_id
    if not mask.any():
        raise ValueError(f"找不到鞋款 ID: {clean_id}")

    if brand is not None:
        shoes_df.loc[mask, "brand"] = brand.strip()
    if model is not None:
        shoes_df.loc[mask, "model"] = model.strip()
    if variant is not None:
        shoes_df.loc[mask, "variant"] = variant.strip()
    if slot is not None:
        shoes_df.loc[mask, "slot"] = slot.strip()
    if insole is not None:
        shoes_df.loc[mask, "insole"] = insole.strip()
    if max_steps_limit is not None:
        shoes_df.loc[mask, "max_steps_limit"] = max(0, int(max_steps_limit))
    if start_date is not None:
        shoes_df.loc[mask, "start_date"] = start_date.strip()
    if status is not None and status.strip():
        shoes_df.loc[mask, "status"] = status.strip()
    if daily_steps_limit is not None:
        shoes_df.loc[mask, "daily_steps_limit"] = max(0, int(daily_steps_limit))
    if waterproof is not None:
        shoes_df.loc[mask, "waterproof"] = waterproof.strip()
    if default_insole_id is not None:
        shoes_df.loc[mask, "default_insole_id"] = (
            "" if clean_id == "HOME" else (default_insole_id.strip() or "I00")
        )
    if cost is not None:
        shoes_df.loc[mask, "cost"] = max(0, int(cost))
    if replaces_shoe_id is not None:
        clean_rep = "" if clean_id == "HOME" or replaces_shoe_id.strip() == clean_id else replaces_shoe_id.strip()
        shoes_df.loc[mask, "replaces_shoe_id"] = clean_rep
    if retired_date is not None:
        shoes_df.loc[mask, "retired_date"] = "" if clean_id == "HOME" else retired_date.strip()
    if series is not None:
        shoes_df.loc[mask, "series"] = "" if clean_id == "HOME" else series.strip()
    if retire_reason is not None:
        shoes_df.loc[mask, "retire_reason"] = "" if clean_id == "HOME" else retire_reason.strip()
    save_shoes(shoes_df, shoes_path)


def update_shoe_status(
    shoe_id: str,
    status: str,
    shoes_path: Path = SHOES_CSV,
) -> None:
    """Update status ('active' or 'retired') for an existing shoe."""
    shoes_df = load_shoes(shoes_path)
    mask = shoes_df["shoe_id"] == shoe_id.strip()
    if not mask.any():
        raise ValueError(f"找不到鞋款 ID: {shoe_id}")

    shoes_df.loc[mask, "status"] = status.strip()
    save_shoes(shoes_df, shoes_path)


def update_insole_status(
    insole_id: str,
    status: str,
    insoles_path: Path = INSOLES_CSV,
) -> None:
    """Update status ('active' or 'retired') for an existing insole style."""
    insoles_df = load_insoles(insoles_path)
    clean_id = insole_id.strip()
    mask = insoles_df["insole_id"] == clean_id
    if not mask.any():
        raise ValueError(f"找不到鞋墊 ID: {clean_id}")
    insoles_df.loc[mask, "status"] = status.strip() or "active"
    save_insoles(insoles_df, insoles_path)


def find_shoe_by_slot(shoes_df: pd.DataFrame, slot_keyword: str) -> pd.Series | None:
    """Find the first active shoe whose slot contains slot_keyword (case-insensitive)."""
    if shoes_df.empty:
        return None
    active = shoes_df[shoes_df["status"] == "active"]
    if active.empty:
        return None
    keyword = slot_keyword.strip().lower()
    matched = active[active["slot"].str.lower().str.contains(keyword, na=False, regex=False)]
    if matched.empty:
        return None
    return matched.iloc[0]


def get_last_rotation_slot(
    log_df: pd.DataFrame,
    slot3_id: str | None,
    slot4_id: str | None,
    before_date: str | None = None,
) -> str | None:
    """Return the most recently used shoe_id among {slot3_id, slot4_id} prior to before_date."""
    candidates = {sid for sid in (slot3_id, slot4_id) if sid}
    if log_df.empty or not candidates:
        return None

    filtered = log_df[log_df["shoe_id"].isin(candidates)].copy()
    if before_date:
        filtered = filtered[filtered["date"] < before_date]
    if filtered.empty:
        return None

    filtered = filtered.sort_values("date", ascending=False)
    return str(filtered.iloc[0]["shoe_id"])


def get_shoe_limit_status(
    row: pd.Series,
    warn_pct: float = 80.0,
    projected_add_steps: int = 0,
) -> dict[str, Any]:
    """Compute cumulative step usage and proximity to max_steps_limit."""
    limit = max(1, int(row["max_steps_limit"]))
    total_steps = max(0, int(row["total_steps"]) + max(0, int(projected_add_steps)))
    usage_pct = round((total_steps / limit) * 100.0, 1)
    remaining_steps = max(0, limit - total_steps)

    if usage_pct >= 100.0:
        level = "exceeded"
    elif usage_pct >= warn_pct:
        level = "warning"
    else:
        level = "ok"

    return {
        "shoe_id": str(row["shoe_id"]),
        "label": f"{row['brand']} {row['model']}".strip(),
        "slot": str(row["slot"]),
        "total_steps": total_steps,
        "max_steps_limit": limit,
        "usage_pct": usage_pct,
        "remaining_steps": remaining_steps,
        "level": level,
    }
