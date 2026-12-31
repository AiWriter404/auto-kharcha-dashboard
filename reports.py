from datetime import timedelta

import pandas as pd
import streamlit as st


def report_screen(sheet_id, factory, read_tab, today, week_start):
    kind = st.radio("Report", ["Rozana", "Haftawar", "Mahana"], horizontal=True, key=f"rk_{factory}")
    day = st.date_input("Tareekh", value=today(), format="DD/MM/YYYY", key=f"rd_{factory}")
    if kind == "Rozana":
        start = end = day
    elif kind == "Haftawar":
        start = week_start(day)
        end = start + timedelta(days=6)
    else:
        # Mahine mein wo poore hafte jo us mahine mein shuru hue
        first = day.replace(day=1)
        start = week_start(first)
        if start < first:
            start += timedelta(days=7)
        following = (first + timedelta(days=32)).replace(day=1)
        end = week_start(following - timedelta(days=1)) + timedelta(days=6)
    s, e = start.isoformat(), end.isoformat()
    st.caption(f"{start:%d/%m/%Y} se {end:%d/%m/%Y} tak")

    loom = read_tab(sheet_id, "entries").copy()
    loom["dept"] = "Loom"
    loom["number"] = loom["loom"]
    staff = read_tab(sheet_id, "staff_work").copy()
    staff["number"] = staff["unit_no"]
    cols = ["date", "dept", "number", "shift", "operator", "item", "unit", "qty", "rate", "amount"]
    work = pd.concat([loom, staff]).reindex(columns=cols).fillna("")
    work = work[(work["date"] >= s) & (work["date"] <= e)].copy()
    work["amount"] = pd.to_numeric(work["amount"])

    adv = read_tab(sheet_id, "advances")
    adv = adv[(adv["date"] >= s) & (adv["date"] <= e)].copy()
    adv["amount"] = pd.to_numeric(adv["amount"])

    total = work.groupby("operator")["amount"].sum().rename("mazdoori")
    parts = [total]
    for kind_name in ["advance", "katoti"]:
        if kind != "Rozana" or kind_name == "advance":
            parts.append(adv[adv["type"] == kind_name].groupby("operator")["amount"].sum().rename(kind_name))
    summary = pd.concat(parts, axis=1).fillna(0)
    if summary.empty:
        st.info("Is muddat ka koi record nahi.")
        return
    if "katoti" in summary:
        summary["ada_karne_hain"] = summary["mazdoori"] - summary["katoti"]
    summary = summary.rename_axis("operator").reset_index()

    st.metric("Kul mazdoori", f"Rs {summary['mazdoori'].sum():,.0f}")
    st.write("**Operator wise**")
    st.dataframe(summary, hide_index=True)
    st.write("**Tafseel**")
    st.dataframe(work.sort_values(["date", "dept"]), hide_index=True)
    for title, table, name in [("Summary download", summary, "summary"), ("Tafseel download", work, "tafseel")]:
        st.download_button(title, table.to_csv(index=False).encode("utf-8-sig"),
                           f"{factory}_{name}_{s}_{e}.csv", "text/csv", key=f"{name}_{factory}")
