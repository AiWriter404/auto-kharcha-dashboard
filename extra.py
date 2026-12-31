from datetime import timedelta

import pandas as pd
import streamlit as st

NEW_TABS = {
    "staff": ["dept", "unit_no", "name", "salary", "active"],
    "staff_rates": ["unit", "rate"],
    "staff_work": ["date", "dept", "unit_no", "operator", "unit", "qty", "rate", "amount"],
}
COUNT = {"Warping": 10, "Winder": 6}


@st.cache_resource
def ensure_tabs(sheet_id, _book):
    have = {ws.title for ws in _book.worksheets()}
    for title, headers in NEW_TABS.items():
        if title not in have:
            _book.add_worksheet(title, rows=1000, cols=len(headers)).update([headers], "A1")


def combined(read_tab):
    """Advance aur Hafta Hisaab mein loom + warping + winder sab nazar aayen."""
    def read(sheet_id, tab):
        df = read_tab(sheet_id, tab)
        if tab == "operators":
            return pd.concat([df[["name"]], read_tab(sheet_id, "staff")[["name"]]], ignore_index=True)
        if tab == "entries":
            cols = ["date", "operator", "amount"]
            return pd.concat([df[cols], read_tab(sheet_id, "staff_work")[cols]], ignore_index=True)
        return df
    read.clear = read_tab.clear
    return read


def add_person(sheet_id, factory, dept, read_tab, save_tab):
    staff = read_tab(sheet_id, "staff")
    with st.form(f"staff_{dept}_{factory}_{st.session_state.get('version', 0)}"):
        unit_no = st.selectbox(f"{dept} number", [str(n) for n in range(1, COUNT[dept] + 1)])
        name = st.text_input("Operator ka naam").strip()
        salary = st.number_input("Hafta tankhwah (Rs)", min_value=0, step=500) if dept == "Winder" else 0
        add = st.form_submit_button("Operator add karen", type="primary")
    if add:
        used = pd.concat([staff["name"], read_tab(sheet_id, "operators")["name"]]).str.lower()
        if not name or (dept == "Winder" and salary <= 0):
            st.error("Naam aur tankhwah lazmi hai.")
        elif name.lower() in set(used):
            st.error("Ye naam pehle se mojood hai.")
        else:
            row = pd.DataFrame([[dept, unit_no, name, str(salary), "TRUE"]], columns=staff.columns)
            save_tab(sheet_id, "staff", pd.concat([staff, row], ignore_index=True))

    mine = staff[staff["dept"] == dept]
    if mine.empty:
        return
    view = mine[["unit_no", "name", "salary"]].copy()
    view["salary"] = pd.to_numeric(view["salary"])
    view["active"] = mine["active"].str.upper() != "FALSE"
    edited = st.data_editor(
        view, hide_index=True, key=f"list_{dept}_{factory}_{st.session_state.get('version', 0)}",
        disabled=["name"] + (["salary"] if dept == "Warping" else []),
        column_config={"unit_no": "Number", "name": "Naam", "salary": "Hafta tankhwah", "active": "Active"},
    )
    if st.button("Tabdeeli save karen", key=f"chg_{dept}_{factory}"):
        out = staff.copy()
        out.loc[mine.index, "unit_no"] = edited["unit_no"].astype(str)
        out.loc[mine.index, "salary"] = edited["salary"].fillna(0).astype(str)
        out.loc[mine.index, "active"] = ["TRUE" if a else "FALSE" for a in edited["active"]]
        save_tab(sheet_id, "staff", out)


def active_staff(read_tab, sheet_id, dept):
    staff = read_tab(sheet_id, "staff")
    return staff[(staff["dept"] == dept) & (staff["active"].str.upper() != "FALSE")]


def fresh_work(read_tab, sheet_id):
    read_tab.clear()
    work = read_tab(sheet_id, "staff_work").copy()
    for col in ["qty", "rate", "amount"]:
        work[col] = pd.to_numeric(work[col])
    return work


def warping_screen(sheet_id, factory, read_tab, save_tab, today):
    entry, people, rate_tab = st.tabs(["Kaam", "Operators", "Rates"])
    rates = {r["unit"]: float(r["rate"]) for r in read_tab(sheet_id, "staff_rates").to_dict("records")}
    with people:
        add_person(sheet_id, factory, "Warping", read_tab, save_tab)
    with rate_tab:
        meter = st.number_input("Rate per meter (Rs)", min_value=0.0, value=rates.get("meter", 0.0), key=f"rm_{factory}")
        beam = st.number_input("Rate per beam (Rs)", min_value=0.0, value=rates.get("beam", 0.0), key=f"rb_{factory}")
        if st.button("Warping rates save karen", type="primary", key=f"rs_{factory}"):
            save_tab(sheet_id, "staff_rates",
                     pd.DataFrame([["meter", meter], ["beam", beam]], columns=["unit", "rate"], dtype=object))
    with entry:
        ops = active_staff(read_tab, sheet_id, "Warping")
        if ops.empty:
            st.info("Pehle Operators aur Rates add karen.")
            return
        people_map = {r["name"]: r["unit_no"] for r in ops.to_dict("records")}
        with st.form(f"warp_{factory}_{st.session_state.get('version', 0)}"):
            day = st.date_input("Tareekh", value=today(), format="DD/MM/YYYY")
            name = st.selectbox("Operator", list(people_map),
                                format_func=lambda n: f"Warping {people_map[n]}: {n}")
            unit = st.radio("Hisaab", ["meter", "beam"], horizontal=True)
            qty = st.number_input("Miqdaar", min_value=0.0)
            add = st.form_submit_button("Kaam save karen", type="primary")
        if add:
            rate = rates.get(unit, 0.0)
            if qty <= 0 or rate <= 0:
                st.error("Miqdaar likhen aur Rates tab mein is unit ka rate save karen.")
            else:
                row = [day.isoformat(), "Warping", people_map[name], name, unit, qty, rate, round(qty * rate, 2)]
                work = fresh_work(read_tab, sheet_id)
                save_tab(sheet_id, "staff_work", pd.concat(
                    [work, pd.DataFrame([row], columns=work.columns)]).astype(object))

        work = read_tab(sheet_id, "staff_work")
        mine = work[work["dept"] == "Warping"].sort_values("date", ascending=False)
        if mine.empty:
            return
        st.dataframe(mine[["date", "unit_no", "operator", "unit", "qty", "rate", "amount"]].head(50), hide_index=True)
        labels = {i: f"{r['date']} | {r['operator']} | {r['qty']} {r['unit']}" for i, r in mine.head(50).iterrows()}
        with st.expander("Ghalat entry delete karen"):
            pick = st.selectbox("Entry", list(labels), format_func=labels.get, key=f"wdel_{factory}")
            if st.button("Delete karen", key=f"wdelbtn_{factory}"):
                save_tab(sheet_id, "staff_work", fresh_work(read_tab, sheet_id).drop(pick).astype(object))


def winder_screen(sheet_id, factory, read_tab, save_tab, today, week_start):
    pay, people = st.tabs(["Hafta tankhwah", "Operators"])
    with people:
        add_person(sheet_id, factory, "Winder", read_tab, save_tab)
    with pay:
        ops = active_staff(read_tab, sheet_id, "Winder")
        picked = st.date_input("Hafte ki koi bhi tareekh", value=today(), format="DD/MM/YYYY", key=f"wd_{factory}")
        end = (week_start(picked) + timedelta(days=6)).isoformat()
        st.caption(f"Ye tankhwah {end} (Thursday) wale hafte mein darj hogi.")
        work = read_tab(sheet_id, "staff_work")
        old = work[(work["dept"] == "Winder") & (work["date"] == end)]
        paid = dict(zip(old["operator"], pd.to_numeric(old["amount"])))
        rows = [{"unit_no": r["unit_no"], "operator": r["name"],
                 "amount": float(paid.get(r["name"], float(r["salary"])))} for r in ops.to_dict("records")]
        rows += [{"unit_no": r["unit_no"], "operator": r["operator"], "amount": float(r["amount"])}
                 for r in old.to_dict("records") if r["operator"] not in set(ops["name"])]
        if not rows:
            st.info("Pehle Winder operators add karen.")
            return
        if paid:
            st.success("Is hafte ki tankhwah darj hai.")
        else:
            st.warning("Is hafte ki tankhwah abhi darj NAHI hui.")
        edited = st.data_editor(
            pd.DataFrame(rows), hide_index=True, disabled=["unit_no", "operator"],
            key=f"pay_{factory}_{end}_{st.session_state.get('version', 0)}",
            column_config={"unit_no": "Winder", "operator": "Naam",
                           "amount": st.column_config.NumberColumn("Raqam (Rs)", min_value=0.0)},
        )
        st.caption("Chhutti ya katoti ho to raqam badal den.")
        if st.button("Hafte ki tankhwah darj karen", type="primary", key=f"paybtn_{factory}"):
            work = fresh_work(read_tab, sheet_id)
            keep = work[~((work["dept"] == "Winder") & (work["date"] == end))]
            new = pd.DataFrame(
                [[end, "Winder", r["unit_no"], r["operator"], "hafta", 1.0, float(r["amount"]), float(r["amount"])]
                 for r in edited.fillna(0).to_dict("records") if r["amount"] > 0], columns=work.columns)
            save_tab(sheet_id, "staff_work", pd.concat([keep, new]).astype(object))
