"""Streamlit Web GUI for viewing Garmin daily data & selecting daily worn shoes."""

from __future__ import annotations

import os
from datetime import date, timedelta

import pandas as pd
import streamlit as st
from dotenv import load_dotenv

from src.drive_shoes_loader import sync_shoes_from_drive_url
from src.fetch_garmin import (
    DEFAULT_OUTPUT_DIR,
    fetch_daily_data,
    load_garmin_json,
    login_garmin,
    save_as_json,
)
from src.shoe_store import (
    add_shoe,
    load_daily_log,
    load_shoes,
    log_daily_wear,
    update_shoe_status,
)

load_dotenv()

st.set_page_config(
    page_title="Garmin 用鞋分析儀表板",
    page_icon="👟",
    layout="wide",
)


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


def _format_shoe_label(row: pd.Series) -> str:
    daily_lim = int(row.get("daily_steps_limit") or 0)
    daily_txt = f"單日上限 {daily_lim:,}" if daily_lim > 0 else "單日待測"
    wp = str(row.get("waterproof") or "").strip()
    wp_txt = f" [{wp}]" if wp else ""
    return f"{row['shoe_id']} | {row['brand']} {row['model']} ({row['insole']}) · {daily_txt}{wp_txt}"


def _collect_garmin_gear_str(activities: list[dict]) -> str:
    gears: list[str] = []
    seen: set[str] = set()
    for act in activities:
        for gear in act.get("gear_names", []):
            if gear and gear not in seen:
                seen.add(gear)
                gears.append(gear)
    return "; ".join(gears)


def main() -> None:
    st.title("👟 Garmin 用鞋分析儀表板")
    st.caption("收集 Garmin 每日步數與活動數據，匯入 Google Drive Excel 鞋款清單，並在 Web 選擇當天穿著的鞋子")

    default_overload = _env_int("DAILY_OVERLOAD_STEPS", 15000)
    warn_pct = _env_float("SHOE_LIMIT_WARN_PCT", 80.0)
    default_drive_url = os.getenv("GOOGLE_DRIVE_SHOES_URL", "")
    default_drive_sheet = os.getenv("GOOGLE_DRIVE_SHOES_SHEET", "0")

    with st.sidebar:
        st.header("⌚ Garmin 數據同步")
        selected_date = st.date_input("選擇日期", value=date.today())
        date_str = selected_date.isoformat()

        overload_threshold = st.number_input(
            "單日超載步數警戒值",
            min_value=1000,
            max_value=100000,
            value=default_overload,
            step=500,
        )

        if st.button("🔄 重新整理資料", use_container_width=True):
            st.rerun()

        if st.button("⌚ 同步當日 Garmin 數據", use_container_width=True):
            with st.spinner("正在連線至 Garmin Connect..."):
                try:
                    api = login_garmin(interactive=False)
                    payload = fetch_daily_data(api, date_str)
                    save_as_json(payload, DEFAULT_OUTPUT_DIR)
                    st.success(f"已成功同步 {date_str} 的 Garmin 數據！")
                except Exception as exc:
                    st.error(
                        f"同步失敗：{exc}\n\n"
                        "若尚未建立本地 Token 快取或需要 MFA 驗證，請先於終端機執行 `python fetch_garmin.py` 完成登入。"
                    )

        if st.button("📥 批次同步近 7 天 Garmin 數據", use_container_width=True):
            with st.spinner("正在批次同步近 7 天 Garmin 數據..."):
                try:
                    api = login_garmin(interactive=False)
                    synced_count = 0
                    for offset in range(7):
                        d_str = (selected_date - timedelta(days=offset)).isoformat()
                        payload = fetch_daily_data(api, d_str)
                        save_as_json(payload, DEFAULT_OUTPUT_DIR)
                        synced_count += 1
                    st.success(f"已完成近 {synced_count} 天 Garmin 數據同步！")
                except Exception as exc:
                    st.error(f"批次同步失敗：{exc}")

        garmin_data = load_garmin_json(date_str, DEFAULT_OUTPUT_DIR)
        if garmin_data is not None:
            st.success(f"已載入：`garmin_{date_str}.json`（{garmin_data.get('source', 'garmin')}）")
        else:
            st.warning(f"尚無 `garmin_{date_str}.json` 快取")

        st.divider()
        st.header("☁️ Google Drive Excel 鞋款同步")
        drive_url = st.text_input(
            "Google Drive / Google Sheets 連結",
            value=default_drive_url,
            placeholder="https://drive.google.com/file/d/... 或 Google Sheets 網址",
        )
        drive_sheet = st.text_input("工作表名稱或索引", value=default_drive_sheet)

        if st.button("☁️ 從 Google Drive 同步 Excel 鞋款", use_container_width=True):
            if not drive_url.strip():
                st.warning("請先貼上 Google Drive Excel 或 Google Sheets 分享連結。")
            else:
                with st.spinner("正在下載並解析 Excel 鞋款清單..."):
                    try:
                        synced_df = sync_shoes_from_drive_url(drive_url, sheet_name=drive_sheet)
                        st.success(f"已同步 {len(synced_df)} 筆鞋款至 shoes_master.csv（保留已累積步數）！")
                        st.rerun()
                    except Exception as exc:
                        st.error(f"匯入失敗：{exc}")

    shoes_df = load_shoes()
    log_df = load_daily_log()

    # 1. 當日 Garmin 數據總覽
    st.subheader(f"📊 {date_str} Garmin 數據總覽")
    if garmin_data is not None:
        summary = garmin_data.get("summary", {})
        total_steps = int(summary.get("total_steps", 0))
        distance_km = float(summary.get("distance_km", 0.0))
        floors_ascended = float(summary.get("floors_ascended", 0.0))
        floors_descended = float(summary.get("floors_descended", 0.0))
        activities = garmin_data.get("activities", [])

        c1, c2, c3, c4 = st.columns(4)
        c1.metric("總步數", f"{total_steps:,}")
        c2.metric("步行距離", f"{distance_km:.2f} km")
        c3.metric("上樓層數", f"{floors_ascended:.1f}")
        c4.metric("下樓層數", f"{floors_descended:.1f}")

        if total_steps > overload_threshold:
            excess = total_steps - overload_threshold
            st.error(
                f"⚠️ **單日超載警告**：當日步數 **{total_steps:,}** 步，已超出警戒值 "
                f"**{overload_threshold:,}** 步（超標 **+{excess:,}** 步）！"
            )
        else:
            st.success(
                f"✅ **負荷正常**：當日步數 {total_steps:,} 步，未超過單日警戒值 {overload_threshold:,} 步。"
            )

        if activities:
            act_rows = []
            for act in activities:
                cadence = act.get("avg_cadence_spm")
                act_rows.append(
                    {
                        "活動名稱": act.get("activity_name", ""),
                        "類型": act.get("activity_type", ""),
                        "開始時間": act.get("start_time_local", ""),
                        "時長 (分)": act.get("duration_min", 0.0),
                        "距離 (km)": act.get("distance_km", 0.0),
                        "步數": act.get("steps", 0),
                        "平均步頻 (spm)": cadence if cadence is not None else "-",
                        "Garmin 裝備 (Gear)": ", ".join(act.get("gear_names", [])) or "-",
                    }
                )
            st.markdown("**當日運動活動明細**")
            st.dataframe(pd.DataFrame(act_rows), use_container_width=True, hide_index=True)
        else:
            st.info("當日無運動活動紀錄。")
    else:
        total_steps = 0
        distance_km = 0.0
        floors_ascended = 0.0
        floors_descended = 0.0
        activities = []
        st.info("尚未載入當日 Garmin 數據；您可於左側同步，或直接在下方手動輸入步數並選擇穿著鞋款。")

    st.divider()

    # 2. 選擇當天穿的鞋子（步數直接由 Garmin 帶入，無須手動輸入）
    st.subheader("📝 選擇當天穿著鞋款")
    cached_dates = sorted(
        [p.stem.replace("garmin_", "") for p in DEFAULT_OUTPUT_DIR.glob("garmin_*.json")],
        reverse=True,
    ) if DEFAULT_OUTPUT_DIR.exists() else []
    logged_dates = set(log_df["date"].tolist()) if not log_df.empty else set()
    pending_dates = [d for d in cached_dates if d not in logged_dates]
    if pending_dates:
        st.info("⏳ **已同步 Garmin 但尚未選鞋的日期**：" + "、".join(pending_dates[:10]))

    if shoes_df.empty:
        st.warning("目前 `shoes_master.csv` 無任何鞋款，請於左側從 Google Drive 同步 Excel 或在下方新增。")
    elif garmin_data is None:
        st.warning(f"尚未同步 `{date_str}` 的 Garmin 數據。請先於左側點擊「🔄 從 Garmin 同步當日數據」或「📥 批次同步近 7 天」。")
    else:
        ordered_shoes = pd.concat(
            [
                shoes_df[shoes_df["status"] == "active"],
                shoes_df[shoes_df["status"] != "active"],
            ],
            ignore_index=True,
        )
        shoe_options = ordered_shoes["shoe_id"].tolist()
        label_map = {
            row["shoe_id"]: _format_shoe_label(row)
            for _, row in ordered_shoes.iterrows()
        }

        existing_row = log_df[log_df["date"] == date_str]
        default_idx = 0
        if not existing_row.empty:
            prev = existing_row.iloc[0]
            if prev["shoe_id"] in shoe_options:
                default_idx = shoe_options.index(prev["shoe_id"])
            st.info(
                f"ℹ️ `{date_str}` 已有紀錄（鞋款 `{prev['shoe_id']}`，{int(prev['steps']):,} 步）。"
                "重新送出將會更新該日紀錄並自動扣回舊步數，不會重複累加。"
            )

        with st.form("daily_wear_form"):
            col_shoe, col_notes = st.columns([2, 2])
            selected_shoe_id = col_shoe.selectbox(
                f"選擇 {date_str} 穿的鞋子（自動帶入 Garmin {total_steps:,} 步）",
                options=shoe_options,
                index=default_idx,
                format_func=lambda sid: label_map.get(sid, sid),
            )
            input_notes = col_notes.text_input("備註 (選填)", placeholder="例如：下雨改穿防水鞋、足感偏軟")

            submitted = st.form_submit_button("💾 儲存當日穿鞋紀錄並累加步數", type="primary")
            if submitted:
                shoe_meta = shoes_df[shoes_df["shoe_id"] == selected_shoe_id].iloc[0]
                shoe_daily_limit = int(shoe_meta.get("daily_steps_limit") or 0)
                result = log_daily_wear(
                    date_str=date_str,
                    shoe_id=selected_shoe_id,
                    steps=int(total_steps),
                    distance_km=distance_km,
                    floors_ascended=floors_ascended,
                    floors_descended=floors_descended,
                    activities_count=len(activities),
                    garmin_gear=_collect_garmin_gear_str(activities),
                    overload_threshold=int(overload_threshold),
                    notes=input_notes,
                    decision_rule="manual",
                    morning_rain_prob=None,
                    confirmed=True,
                )
                action_label = "已更新" if result["updated_existing"] else "已新增"
                st.toast(
                    f"{action_label} {date_str} 紀錄！{result['shoe_id']} 累積步數：{result['new_total_steps']:,}",
                    icon="✅",
                )
                if shoe_daily_limit > 0 and int(total_steps) > shoe_daily_limit:
                    st.warning(
                        f"⚠️ 當日步數 {int(total_steps):,} 步已超過 {selected_shoe_id} 的單日自覺上限 ({shoe_daily_limit:,} 步)！"
                    )
                if result["reached_limit"]:
                    st.warning(
                        f"⚠️ 鞋款 {result['shoe_id']} 累積步數已達總壽命上限 "
                        f"({result['new_total_steps']:,} / {result['max_steps_limit']:,})！"
                    )
                st.rerun()

    st.divider()

    # 3. 各鞋款累積里程進度條
    st.subheader("📈 各鞋款累積里程進度條")
    if not shoes_df.empty:
        status_filter = st.radio(
            "顯示狀態",
            options=["active", "retired", "全部"],
            index=0,
            horizontal=True,
        )
        filtered_shoes = (
            shoes_df
            if status_filter == "全部"
            else shoes_df[shoes_df["status"] == status_filter]
        )

        if filtered_shoes.empty:
            st.info(f"目前沒有狀態為 `{status_filter}` 的鞋款。")
        else:
            for _, row in filtered_shoes.iterrows():
                limit = max(1, int(row["max_steps_limit"]))
                curr = max(0, int(row["total_steps"]))
                ratio = curr / limit
                pct = ratio * 100.0
                remaining = max(0, limit - curr)
                est_km = curr * 0.00075

                with st.container(border=True):
                    top_left, top_right = st.columns([3, 1])
                    top_left.markdown(
                        f"**{row['shoe_id']} — {row['brand']} {row['model']}**"
                    )
                    daily_lim = int(row.get("daily_steps_limit") or 0)
                    daily_str = f"{daily_lim:,} 步" if daily_lim > 0 else "待測"
                    wp_str = str(row.get("waterproof") or "").strip() or "無"
                    top_left.caption(
                        f"定位：{row['slot']} ｜ 鞋墊：{row['insole']} ｜ "
                        f"單日自覺上限：{daily_str} ｜ 防水：{wp_str} ｜ 狀態：{row['status']}"
                    )

                    if ratio >= 1.0:
                        top_right.error(f"🔴 已達汰換上限 ({pct:.1f}%)")
                    elif ratio >= (warn_pct / 100.0):
                        top_right.warning(f"🟠 接近汰換上限 ({pct:.1f}%)")
                    else:
                        top_right.success(f"🟢 狀態良好 ({pct:.1f}%)")

                    st.progress(min(ratio, 1.0))
                    st.caption(
                        f"累積步數：**{curr:,}** / {limit:,} 步（{pct:.1f}%） ｜ "
                        f"剩餘可用：**{remaining:,}** 步 ｜ "
                        f"估算累積里程：**{est_km:.1f} km**（依每步 0.75 m 估算）"
                    )

            st.markdown("**各鞋款步數對比**")
            chart_df = filtered_shoes.set_index("shoe_id")[["total_steps", "max_steps_limit"]]
            st.bar_chart(chart_df)

    st.divider()

    # 4. 歷史紀錄、進階分析與鞋款管理
    tab_log, tab_analytics, tab_shoes = st.tabs(
        ["📅 每日用鞋紀錄 (daily_log.csv)", "📊 進階數據分析", "👟 鞋款清單管理 (shoes_master.csv)"]
    )

    with tab_log:
        if log_df.empty:
            st.info("尚無任何每日用鞋紀錄，請於上方表單送出第一筆紀錄。")
        else:
            overload_count = int(log_df["is_overload"].sum())
            m1, m2 = st.columns(2)
            m1.metric("總紀錄天數", len(log_df))
            m2.metric("單日超載天數", overload_count)

            sorted_log = log_df.sort_values("date", ascending=False)
            st.dataframe(sorted_log, use_container_width=True, hide_index=True)

            chart_log = log_df.sort_values("date").set_index("date")[["steps"]]
            st.bar_chart(chart_log)

    with tab_analytics:
        if log_df.empty:
            st.info("尚無用鞋紀錄可供分析，請先同步 Garmin 數據並儲存穿鞋紀錄。")
        else:
            merged_df = log_df.merge(
                shoes_df[["shoe_id", "brand", "model", "insole", "daily_steps_limit", "max_steps_limit", "total_steps"]],
                on="shoe_id",
                how="left",
            )
            merged_df["daily_steps_limit"] = pd.to_numeric(merged_df["daily_steps_limit"], errors="coerce").fillna(0).astype(int)
            merged_df["exceeded_daily_limit"] = (merged_df["daily_steps_limit"] > 0) & (
                merged_df["steps"] > merged_df["daily_steps_limit"]
            )

            top_shoe_id = merged_df["shoe_id"].value_counts().index[0]
            top_shoe_days = int(merged_df["shoe_id"].value_counts().iloc[0])
            peak_row = merged_df.sort_values("steps", ascending=False).iloc[0]
            exceed_count = int(merged_df["exceeded_daily_limit"].sum())
            avg_daily = int(round(merged_df["steps"].mean()))

            a1, a2, a3, a4 = st.columns(4)
            a1.metric("🏆 最常穿主力鞋款", f"{top_shoe_id}", f"{top_shoe_days} 天")
            a2.metric("🔥 最高單日負荷", f"{int(peak_row['steps']):,} 步", f"{peak_row['date']} ({peak_row['shoe_id']})")
            a3.metric("⚠️ 超出單日自覺上限", f"{exceed_count} 次")
            a4.metric("📈 平均每日步數", f"{avg_daily:,} 步")

            col_w, col_b = st.columns(2)
            with col_w:
                st.markdown("**📆 星期幾平均步數分布 (週一～週日)**")
                dt_series = pd.to_datetime(merged_df["date"], errors="coerce")
                weekday_names = ["週一", "週二", "週三", "週四", "週五", "週六", "週日"]
                merged_df["weekday_idx"] = dt_series.dt.dayofweek
                wd_df = (
                    merged_df.groupby("weekday_idx")["steps"]
                    .mean()
                    .reindex(range(7), fill_value=0)
                    .round(0)
                    .astype(int)
                )
                wd_df.index = weekday_names
                st.bar_chart(wd_df)

            with col_b:
                st.markdown("**🏷️ 各品牌實測步數分布**")
                brand_df = merged_df.groupby("brand")["steps"].sum().sort_values(ascending=False)
                st.bar_chart(brand_df)

            st.markdown("**🏆 各鞋款實測表現統計表**")
            shoe_stats = (
                merged_df.groupby(["shoe_id", "brand", "model", "insole"], dropna=False)
                .agg(
                    穿著天數=("date", "count"),
                    實測總步數=("steps", "sum"),
                    平均日步數=("steps", "mean"),
                    最高單日步數=("steps", "max"),
                    單日自覺上限=("daily_steps_limit", "first"),
                    超標次數=("exceeded_daily_limit", "sum"),
                    總壽命上限=("max_steps_limit", "first"),
                    累積步數=("total_steps", "first"),
                )
                .reset_index()
                .sort_values("實測總步數", ascending=False)
            )
            shoe_stats["平均日步數"] = shoe_stats["平均日步數"].round(0).astype(int)
            shoe_stats["預估剩餘壽命(天)"] = shoe_stats.apply(
                lambda r: max(0, round((int(r["總壽命上限"] or 0) - int(r["累積步數"] or 0)) / max(1, int(r["平均日步數"]))))
                if pd.notna(r["總壽命上限"]) and int(r["平均日步數"]) > 0
                else 0,
                axis=1,
            )
            st.dataframe(
                shoe_stats.drop(columns=["總壽命上限", "累積步數"]),
                use_container_width=True,
                hide_index=True,
            )

    with tab_shoes:
        st.dataframe(shoes_df, use_container_width=True, hide_index=True)

        col_add, col_status = st.columns([2, 1])
        with col_add:
            with st.expander("➕ 新增鞋款至 shoes_master.csv"):
                with st.form("add_shoe_form"):
                    f1, f2, f3 = st.columns(3)
                    new_id = f1.text_input("shoe_id", placeholder="SHOE-006")
                    new_brand = f2.text_input("brand", placeholder="Brooks")
                    new_model = f3.text_input("model", placeholder="Ghost 16")

                    f4, f5, f6 = st.columns(3)
                    new_slot = f4.text_input("slot", placeholder="Daily Trainer")
                    new_insole = f5.text_input("insole", value="Original")
                    new_limit = f6.number_input("max_steps_limit", min_value=10000, value=700000, step=50000)

                    f7, f8, f9 = st.columns(3)
                    new_start = f7.date_input("start_date", value=date.today())
                    new_steps = f8.number_input("total_steps", min_value=0, value=0, step=1000)
                    new_status = f9.selectbox("status", options=["active", "retired"])

                    if st.form_submit_button("新增鞋款"):
                        try:
                            add_shoe(
                                shoe_id=new_id,
                                brand=new_brand,
                                model=new_model,
                                slot=new_slot,
                                insole=new_insole,
                                max_steps_limit=int(new_limit),
                                start_date=new_start.isoformat(),
                                total_steps=int(new_steps),
                                status=new_status,
                            )
                            st.success(f"已新增鞋款 {new_id}！")
                            st.rerun()
                        except ValueError as err:
                            st.error(str(err))

        with col_status:
            if not shoes_df.empty:
                with st.expander("🔄 快速切換鞋款狀態"):
                    target_id = st.selectbox("選擇鞋款", options=shoes_df["shoe_id"].tolist(), key="status_shoe_id")
                    target_status = st.selectbox("新狀態", options=["active", "retired"], key="status_new_val")
                    if st.button("更新狀態", use_container_width=True):
                        update_shoe_status(target_id, target_status)
                        st.success(f"已將 {target_id} 更新為 {target_status}")
                        st.rerun()


if __name__ == "__main__":
    main()
