"""Sync and normalize shoe inventory from Google Drive Excel / Google Sheets / local .xlsx."""

from __future__ import annotations

import argparse
import io
import os
import re
from datetime import date
from pathlib import Path
from typing import Any

import pandas as pd
import requests
from dotenv import load_dotenv

from src.shoe_store import SHOES_COLUMNS, SHOES_CSV, load_shoes, save_shoes

load_dotenv()

COLUMN_ALIASES: dict[str, tuple[str, ...]] = {
    "shoe_id": ("shoe_id", "id", "編號", "鞋款編號", "鞋號", "鞋子編號", "group no."),
    "brand": ("brand", "品牌", "廠牌"),
    "model": ("model", "型號", "鞋款", "名稱", "鞋款名稱"),
    "slot": ("slot", "定位", "用途", "輪替", "分類", "鞋款定位"),
    "insole": ("insole", "鞋墊", "搭配鞋墊"),
    "max_steps_limit": ("max_steps_limit", "總壽命上限", "壽命上限"),
    "start_date": ("start_date", "啟用日", "開始日期", "購入日期"),
    "total_steps": ("total_steps", "累積步數", "目前步數", "總步數"),
    "status": ("status", "狀態"),
    "daily_steps_limit": ("daily_steps_limit", "自覺上限步數(步)", "自覺上限步數", "單日上限"),
    "waterproof": ("waterproof", "防水功能", "防水"),
}

_DRIVE_FILE_RE = re.compile(r"drive\.google\.com/file/d/([a-zA-Z0-9_-]+)")
_DRIVE_ID_RE = re.compile(r"drive\.google\.com/.*?[?&]id=([a-zA-Z0-9_-]+)")
_SHEETS_RE = re.compile(r"docs\.google\.com/spreadsheets/d/([a-zA-Z0-9_-]+)")

_LIFETIME_BY_TIER: dict[str, int] = {
    "頂級運動鞋": 800000,
    "高階運動鞋": 800000,
    "中階運動鞋": 750000,
    "入門運動鞋": 650000,
    "休閒運動鞋": 600000,
    "休閒短靴": 550000,
    "休閒車靴": 500000,
}


def build_download_url(url: str) -> tuple[str, str]:
    """Convert Google Drive / Google Sheets share links to direct download URLs."""
    clean = url.strip()
    if not clean:
        raise ValueError("Google Drive 連結不可為空")

    m_sheets = _SHEETS_RE.search(clean)
    if m_sheets:
        sheet_id = m_sheets.group(1)
        return f"https://docs.google.com/spreadsheets/d/{sheet_id}/export?format=xlsx", "xlsx"

    m_drive = _DRIVE_FILE_RE.search(clean) or _DRIVE_ID_RE.search(clean)
    if m_drive:
        file_id = m_drive.group(1)
        return f"https://drive.google.com/uc?export=download&id={file_id}", "xlsx"

    fmt = "csv" if clean.lower().split("?")[0].endswith(".csv") else "xlsx"
    return clean, fmt


def _parse_sheet_arg(sheet_name: str | int | None) -> str | int:
    if sheet_name is None or str(sheet_name).strip() == "":
        return 0
    s = str(sheet_name).strip()
    return int(s) if s.isdigit() else s


def _parse_daily_limit(raw_val: Any) -> tuple[int, bool]:
    """Parse values like '10,000', '7,000以上', '待測', 'X' -> (int_limit, is_rejected)."""
    text = str(raw_val or "").strip()
    if text.upper() == "X":
        return 0, True
    if not text or text == "待測":
        return 0, False
    digits = re.sub(r"[^\d]", "", text)
    return (int(digits), False) if digits else (0, False)


def parse_multitab_shoe_workbook(sheets_dict: dict[str, pd.DataFrame]) -> pd.DataFrame:
    """Parse 3-tab workbook ('Type list', 'Group list', optional 'Test list')."""
    lower_sheets = {k.strip().lower(): v for k, v in sheets_dict.items()}
    type_df = lower_sheets.get("type list")
    group_df = lower_sheets.get("group list")
    if type_df is None or group_df is None:
        return pd.DataFrame(columns=SHOES_COLUMNS)

    type_df = type_df.copy()
    type_df.columns = [str(c).strip() for c in type_df.columns]
    if "品牌" in type_df.columns:
        type_df["品牌"] = type_df["品牌"].replace("", pd.NA).ffill().fillna("")

    # Build lookup keyed by (Type No., occurrence_idx) to handle duplicate F1 cleanly
    type_records: list[dict[str, str]] = []
    type_by_code: dict[str, list[dict[str, str]]] = {}
    for _, row in type_df.iterrows():
        tno = str(row.get("Type No.") or "").strip()
        if not tno:
            continue
        rec = {
            "type_no": tno,
            "brand": str(row.get("品牌") or "").strip(),
            "model": str(row.get("型號") or "").strip(),
            "tier": str(row.get("鞋款定位") or "").strip(),
            "waterproof": str(row.get("防水功能") or "").strip(),
        }
        type_records.append(rec)
        type_by_code.setdefault(tno, []).append(rec)

    test_scenario_by_group: dict[str, str] = {}
    test_df = lower_sheets.get("test list")
    if test_df is not None and not test_df.empty:
        test_df = test_df.copy()
        test_df.columns = [str(c).strip() for c in test_df.columns]
        for _, row in test_df.iterrows():
            gno = str(row.get("Group No.") or "").strip()
            if gno:
                scenario = str(row.get("適合情境") or "").strip()
                if gno not in test_scenario_by_group:
                    test_scenario_by_group[gno] = scenario

    group_df = group_df.copy()
    group_df.columns = [str(c).strip() for c in group_df.columns]
    if "Type No." in group_df.columns:
        group_df["Type No."] = group_df["Type No."].replace("", pd.NA).ffill().fillna("")

    seen_ids: set[str] = set()
    used_type_keys: set[tuple[str, str]] = set()
    today_str = date.today().isoformat()
    out_rows: list[dict[str, Any]] = []

    for _, row in group_df.iterrows():
        raw_gno = str(row.get("Group No.") or "").strip()
        tno = str(row.get("Type No.") or "").strip()
        if not raw_gno or not tno:
            continue

        candidates = type_by_code.get(tno, [{}])
        # If duplicate Type No. (e.g. second F1 = gaerne) & Group No. already seen, pick next candidate & rename ID
        shoe_id = raw_gno
        type_meta = candidates[0]
        if raw_gno in seen_ids and len(candidates) > 1:
            type_meta = candidates[1]
            brand_prefix = (type_meta.get("brand", "X")[:1] or "X").upper()
            shoe_id = f"{brand_prefix}{raw_gno[1:]}" if len(raw_gno) > 1 else f"{brand_prefix}{raw_gno}"

        seen_ids.add(shoe_id)
        used_type_keys.add((tno, type_meta.get("model", "")))

        insole = str(row.get("搭配鞋墊") or "").strip() or "Original"
        daily_limit, is_rejected = _parse_daily_limit(row.get("自覺上限步數(步)"))
        scenario = test_scenario_by_group.get(raw_gno, "")
        if scenario.upper() == "X":
            is_rejected = True
            scenario = "不推薦"

        tier = type_meta.get("tier", "")
        slot = f"{tier} / {scenario}" if (tier and scenario) else (tier or scenario or "Daily")
        lifetime_limit = _LIFETIME_BY_TIER.get(tier, 750000)

        out_rows.append(
            {
                "shoe_id": shoe_id,
                "brand": type_meta.get("brand", ""),
                "model": type_meta.get("model", ""),
                "slot": slot,
                "insole": insole,
                "max_steps_limit": lifetime_limit,
                "start_date": today_str,
                "total_steps": 0,
                "status": "retired" if is_rejected else "active",
                "daily_steps_limit": daily_limit,
                "waterproof": type_meta.get("waterproof", ""),
            }
        )

    # Also include Type list models that have no Group list row yet (e.g. A7, A8)
    for rec in type_records:
        key = (rec["type_no"], rec["model"])
        if key in used_type_keys:
            continue
        candidate_id = f"{rec['type_no']}0"
        if candidate_id in seen_ids:
            continue
        seen_ids.add(candidate_id)
        tier = rec["tier"]
        out_rows.append(
            {
                "shoe_id": candidate_id,
                "brand": rec["brand"],
                "model": rec["model"],
                "slot": f"{tier} / 待測" if tier else "待測",
                "insole": "原廠鞋墊",
                "max_steps_limit": _LIFETIME_BY_TIER.get(tier, 750000),
                "start_date": today_str,
                "total_steps": 0,
                "status": "active",
                "daily_steps_limit": 0,
                "waterproof": rec["waterproof"],
            }
        )

    return pd.DataFrame(out_rows, columns=SHOES_COLUMNS)


def normalize_shoes_dataframe(raw_df: pd.DataFrame) -> pd.DataFrame:
    """Map single-sheet English/Chinese Excel headers to canonical shoes_master schema."""
    if raw_df is None or raw_df.empty:
        return pd.DataFrame(columns=SHOES_COLUMNS)

    df = raw_df.copy()
    df.columns = [str(c).strip() for c in df.columns]
    lower_to_orig = {c.lower(): c for c in df.columns}

    mapped = pd.DataFrame(index=df.index)
    for target_col, aliases in COLUMN_ALIASES.items():
        found_col = None
        for alias in aliases:
            if alias.lower() in lower_to_orig:
                found_col = lower_to_orig[alias.lower()]
                break
        mapped[target_col] = df[found_col] if found_col is not None else ""

    mapped = mapped.dropna(how="all").copy()
    for col in ("shoe_id", "brand", "model", "slot", "insole", "start_date", "status", "waterproof"):
        mapped[col] = mapped[col].fillna("").astype(str).str.strip()

    non_empty_mask = (mapped["shoe_id"] != "") | (mapped["brand"] != "") | (mapped["model"] != "")
    mapped = mapped[non_empty_mask].reset_index(drop=True)

    for idx in mapped.index:
        if not mapped.at[idx, "shoe_id"]:
            mapped.at[idx, "shoe_id"] = f"SHOE-{idx + 1:03d}"
        if not mapped.at[idx, "insole"]:
            mapped.at[idx, "insole"] = "Original"
        if not mapped.at[idx, "start_date"]:
            mapped.at[idx, "start_date"] = date.today().isoformat()
        if not mapped.at[idx, "status"]:
            mapped.at[idx, "status"] = "active"
        else:
            val = mapped.at[idx, "status"].lower()
            mapped.at[idx, "status"] = "retired" if val in ("retired", "退役", "停用", "inactive") else "active"

    mapped["max_steps_limit"] = (
        pd.to_numeric(mapped["max_steps_limit"], errors="coerce")
        .fillna(750000)
        .astype(int)
        .clip(lower=1)
    )
    mapped["total_steps"] = (
        pd.to_numeric(mapped["total_steps"], errors="coerce")
        .fillna(0)
        .astype(int)
        .clip(lower=0)
    )
    mapped["daily_steps_limit"] = (
        pd.to_numeric(mapped["daily_steps_limit"], errors="coerce")
        .fillna(0)
        .astype(int)
        .clip(lower=0)
    )

    return mapped[SHOES_COLUMNS].copy()


def merge_with_existing_shoes(
    imported_df: pd.DataFrame,
    existing_df: pd.DataFrame,
) -> pd.DataFrame:
    """Preserve accumulated total_steps from existing shoes_master.csv when re-syncing."""
    if existing_df is None or existing_df.empty:
        return imported_df[SHOES_COLUMNS].copy()

    existing_steps = {
        str(row["shoe_id"]): int(row["total_steps"])
        for _, row in existing_df.iterrows()
    }
    merged = imported_df[SHOES_COLUMNS].copy()
    for idx in merged.index:
        sid = str(merged.at[idx, "shoe_id"])
        if sid in existing_steps:
            merged.at[idx, "total_steps"] = max(int(merged.at[idx, "total_steps"]), existing_steps[sid])
    return merged


def _read_bytes_to_shoes(
    file_bytes: bytes,
    fmt_hint: str = "xlsx",
    sheet_name: str | int = 0,
) -> pd.DataFrame:
    head = file_bytes[:512].lstrip().lower()
    if head.startswith(b"<!doctype html") or head.startswith(b"<html"):
        raise ValueError(
            "下載內容為 Google 登入/權限頁面而非 Excel 檔案。"
            "請確認 Google Drive 檔案共用權限已設為「知道連結的任何人皆可檢視」。"
        )

    buf = io.BytesIO(file_bytes)
    if fmt_hint == "csv":
        return normalize_shoes_dataframe(pd.read_csv(buf))

    try:
        all_sheets = pd.read_excel(buf, sheet_name=None)
        lower_names = {k.strip().lower() for k in all_sheets.keys()}
        if "type list" in lower_names and "group list" in lower_names:
            return parse_multitab_shoe_workbook(all_sheets)
        if isinstance(sheet_name, int):
            target_df = list(all_sheets.values())[sheet_name]
        else:
            target_df = all_sheets[sheet_name]
        return normalize_shoes_dataframe(target_df)
    except Exception:
        buf.seek(0)
        return normalize_shoes_dataframe(pd.read_csv(buf))


def sync_shoes_from_drive_url(
    url: str,
    sheet_name: str | int | None = 0,
    shoes_path: Path = SHOES_CSV,
) -> pd.DataFrame:
    """Download Excel/CSV from Google Drive or Google Sheets, merge, and save shoes_master.csv."""
    download_url, fmt_hint = build_download_url(url)
    resp = requests.get(download_url, timeout=20, allow_redirects=True)
    resp.raise_for_status()

    normalized = _read_bytes_to_shoes(
        resp.content,
        fmt_hint=fmt_hint,
        sheet_name=_parse_sheet_arg(sheet_name),
    )
    if normalized.empty:
        raise ValueError("下載的試算表中找不到有效的鞋款資料。")

    existing = load_shoes(shoes_path)
    merged = merge_with_existing_shoes(normalized, existing)
    save_shoes(merged, shoes_path)
    return merged


def sync_shoes_from_uploaded_bytes(
    file_bytes: bytes,
    filename: str,
    sheet_name: str | int | None = 0,
    shoes_path: Path = SHOES_CSV,
) -> pd.DataFrame:
    """Parse uploaded .xlsx/.xls/.csv bytes, merge with existing shoes, and save."""
    fmt_hint = "csv" if filename.lower().endswith(".csv") else "xlsx"
    normalized = _read_bytes_to_shoes(
        file_bytes,
        fmt_hint=fmt_hint,
        sheet_name=_parse_sheet_arg(sheet_name),
    )
    if normalized.empty:
        raise ValueError("上傳檔案中找不到有效的鞋款資料。")

    existing = load_shoes(shoes_path)
    merged = merge_with_existing_shoes(normalized, existing)
    save_shoes(merged, shoes_path)
    return merged


def main() -> None:
    parser = argparse.ArgumentParser(
        description="從 Google Drive Excel / Google Sheets 或本機檔案同步鞋款清單至 shoes_master.csv"
    )
    parser.add_argument(
        "--url",
        default=os.getenv("GOOGLE_DRIVE_SHOES_URL", ""),
        help="Google Drive Excel 或 Google Sheets 分享連結",
    )
    parser.add_argument("--file", default="", help="本機 Excel (.xlsx) 或 CSV 檔案路徑")
    parser.add_argument("--sheet", default=os.getenv("GOOGLE_DRIVE_SHOES_SHEET", "0"))
    args = parser.parse_args()

    if args.file:
        path = Path(args.file)
        df = sync_shoes_from_uploaded_bytes(path.read_bytes(), path.name, sheet_name=args.sheet)
    elif args.url:
        df = sync_shoes_from_drive_url(args.url, sheet_name=args.sheet)
    else:
        raise SystemExit("請提供 --url <Google Drive 連結> 或 --file <本機檔案路徑>")

    print(f"已成功同步 {len(df)} 筆鞋款至 {SHOES_CSV}")


if __name__ == "__main__":
    main()
