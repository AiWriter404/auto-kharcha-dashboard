from datetime import timedelta

import pandas as pd
import streamlit as st


def load(read_tab, sheet_id):
    adv = read_tab(sheet_id, "advances").copy()
    adv["amount"] = pd.to_numeric(adv["amount"], errors="coerce").fillna(0.0)
    return adv


def advance_screen(sheet_id, factory, read_tab, save_tab, today):
    ops = list(read_tab(sheet_id, "operators")["name"])
    if not ops:
        st.info("Pehle operators add karen.")
        return
    with st.form(f"adv_{factory}_{st.session_state.get('version', 0)}"):
        day = st.date_input("Advance ki tareekh", value=today(), format="DD/MM/YYYY")
        name = st.selectbox("Operator", ops)
        amount = st.number_input("Raqam (Rs)", min_value=0, step=500)
        note = st.text_input("Note (marzi se)")
        add = st.form_submit_button("Advance add karen", type="primary")
    if add:
        if amount <= 0:
            st.error("Raqam 0 se bari likhen.")
        else:
            read_tab.clear()
            row = pd.DataFrame([{"date": day.isoformat(), "operator": name, "type": "advance",
                                 "amount": float(amount), "note": note}])
            save_tab(sheet_id, "advances", pd.concat([load(read_tab, sheet_id), row]).astype(object))

    adv = load(read_tab, sheet_id)
    given = adv[adv["type"] == "advance"]
    if given.empty:
        return
    st.write("**Diye gaye advance**")
    st.dataframe(given[["date", "operator", "amount", "note"]].sort_values("date", ascending=False),
                 hide_index=True)
    labels = {i: f"{r['date']} | {r['operator']} | Rs {r['amount']:,.0f}" for i, r in given.iterrows()}
    with st.expander("Ghalat advance delete karen"):
        pick = st.selectbox("Record", list(labels), format_func=labels.get, key=f"del_{factory}")
        if st.button("Delete karen", key=f"delbtn_{factory}"):
            rest = adv.drop(pick)
            mine = rest[rest["operator"] == adv.loc[pick, "operator"]]
            taken = mine.loc[mine["type"] == "advance", "amount"].sum()
            if mine.loc[mine["type"] == "katoti", "amount"].sum() > taken:
                st.error("Is advance ki katoti ho chuki hai. Pehle us hafte ki katoti kam karen.")
            else:
                save_tab(sheet_id, "advances", rest.astype(object))


def week_screen(sheet_id, factory, read_tab, save_tab, today, week_start):
    picked = st.date_input("Hafte ki koi bhi tareekh", value=today(), format="DD/MM/YYYY",
                           key=f"week_{factory}")
    start = week_start(picked)
    end = start + timedelta(days=6)
    st.caption(f"Hafta: {start:%d/%m/%Y} (Friday) se {end:%d/%m/%Y} (Thursday)")
    s, e = start.isoformat(), end.isoformat()

    entries = read_tab(sheet_id, "entries")
    week = entries[(entries["date"] >= s) & (entries["date"] <= e)]
    earned = pd.to_numeric(week["amount"]).groupby(week["operator"]).sum()
    adv = load(read_tab, sheet_id)
    given = adv[(adv["type"] == "advance") & (adv["date"] <= e)].groupby("operator")["amount"].sum()
    cuts = adv[adv["type"] == "katoti"]
    before = cuts[cuts["date"] < s].groupby("operator")["amount"].sum()
    now = cuts[cuts["date"] == s].groupby("operator")["amount"].sum()

    rows = []
    for name in sorted(set(earned.index) | set(given.index)):
        due = given.get(name, 0.0) - before.get(name, 0.0)
        if earned.get(name, 0.0) or due > 0:
            rows.append({"operator": name, "mazdoori": float(earned.get(name, 0.0)),
                         "advance_baqi": float(due), "katoti": float(now.get(name, 0.0))})
    if not rows:
        st.info("Is hafte ka koi record nahi.")
        return
    st.caption("Katoti wale khane mein raqam likhen. 0 rakhen to advance agle hafte chala jayega.")
    edited = st.data_editor(
        pd.DataFrame(rows),
        hide_index=True,
        disabled=["operator", "mazdoori", "advance_baqi"],
        key=f"cut_{factory}_{s}_{st.session_state.get('version', 0)}",
        column_config={
            "operator": "Operator",
            "mazdoori": "Mazdoori",
            "advance_baqi": "Advance baqi",
            "katoti": st.column_config.NumberColumn("Is hafte katoti", min_value=0.0),
        },
    )
    edited["katoti"] = edited["katoti"].fillna(0.0)
    edited["ada_karne_hain"] = edited["mazdoori"] - edited["katoti"]
    edited["baqaya"] = edited["advance_baqi"] - edited["katoti"]
    st.write("**Hafte ka hisaab**")
    st.dataframe(edited, hide_index=True)
    st.metric("Kul adaigi", f"Rs {edited['ada_karne_hain'].sum():,.0f}")

    # Katoti: mazdoori se ziada nahi, aur kul advance se ziada nahi
    other = cuts[cuts["date"] != s].groupby("operator")["amount"].sum()
    bad = [r["operator"] for r in edited.to_dict("records")
           if r["katoti"] > 0 and (r["katoti"] > r["mazdoori"]
           or r["katoti"] > given.get(r["operator"], 0.0) - other.get(r["operator"], 0.0))]
    if bad:
        st.error("Katoti mazdoori ya baqi advance se ziada hai: " + ", ".join(bad))
    if st.button("Katoti save karen", type="primary", disabled=bool(bad), key=f"cutbtn_{factory}"):
        read_tab.clear()
        latest = load(read_tab, sheet_id)
        keep = latest[~((latest["type"] == "katoti") & (latest["date"] == s))]
        new = pd.DataFrame(
            [{"date": s, "operator": r["operator"], "type": "katoti", "amount": float(r["katoti"]),
              "note": ""} for r in edited.to_dict("records") if r["katoti"] > 0],
            columns=keep.columns,
        )
        save_tab(sheet_id, "advances", pd.concat([keep, new]).astype(object))
