import json
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

import gspread
import pandas as pd
import streamlit as st

st.set_page_config(page_title="Auto Kharcha Dashboard", page_icon="🧵", layout="wide")

# Sheet ke tabs aur un ke columns
TABS = {
    "operators": ["name", "loom_left", "loom_right", "shift", "active", "shift_week"],
    "rates": ["item", "unit", "rate"],
    "entries": ["date", "shift", "operator", "loom", "item", "unit", "qty", "rate", "amount"],
    "advances": ["date", "operator", "type", "amount", "note"],
    "settings": ["key", "value"],
    "looms": ["loom", "item"],
}
# Purane operators (jin ka shift_week khali hai) is hafte mein set hue thay
FIRST_WEEK = date(2026, 12, 25)


@st.cache_resource
def open_sheet(sheet_id):
    info = json.loads(st.secrets["service_account_json"])
    client = gspread.service_account_from_dict(
        info, scopes=["https://www.googleapis.com/auth/spreadsheets"]
    )
    book = client.open_by_key(sheet_id)
    existing = {ws.title: ws for ws in book.worksheets()}
    for title, headers in TABS.items():
        ws = existing.get(title) or book.add_worksheet(title, rows=1000, cols=len(headers))
        if ws.col_count < len(headers):
            ws.add_cols(len(headers) - ws.col_count)
        if ws.row_values(1) != headers:
            ws.update([headers], "A1")
    return book


@st.cache_data(ttl=60)
def read_tab(sheet_id, tab):
    rows = open_sheet(sheet_id).worksheet(tab).get_all_values()[1:]
    width = len(TABS[tab])
    rows = [(r + [""] * width)[:width] for r in rows if any(r)]
    return pd.DataFrame(rows, columns=TABS[tab])


def save_tab(sheet_id, tab, df):
    ws = open_sheet(sheet_id).worksheet(tab)
    values = [TABS[tab]] + df[TABS[tab]].values.tolist()
    # Purani faltu rows khali text se mit jati hain, aik hi request mein
    blank = [""] * len(TABS[tab])
    values += [blank] * max(0, len(ws.get_all_values()) - len(values))
    if len(values) > ws.row_count:
        ws.add_rows(len(values) - ws.row_count)
    ws.update(values, "A1")
    read_tab.clear()
    st.session_state["saved"] = "Data save ho gaya."
    st.session_state["version"] = st.session_state.get("version", 0) + 1
    st.rerun()


def total_looms(sheet_id):
    df = read_tab(sheet_id, "settings")
    found = df.loc[df["key"] == "total_looms", "value"]
    return int(found.iloc[0]) if len(found) else 20


def today():
    return datetime.now(ZoneInfo("Asia/Karachi")).date()


def week_start(day):
    """Hafta Friday se shuru hota hai."""
    return day - timedelta(days=(day.weekday() - 4) % 7)


def shift_on(day, base_shift, base_week):
    """Har naye hafte shift A se B aur B se A ho jati hai."""
    start = date.fromisoformat(base_week) if base_week else FIRST_WEEK
    weeks = (week_start(day) - start).days // 7
    return base_shift if weeks % 2 == 0 else {"A": "B", "B": "A"}[base_shift]


def operators_screen(sheet_id, factory):
    df = read_tab(sheet_id, "operators")
    pairs = [f"{n}-{n + 1}" for n in range(1, total_looms(sheet_id), 2)]
    view = pd.DataFrame({
        "name": df["name"],
        "pair": df["loom_left"] + "-" + df["loom_right"],
        "shift": [shift_on(today(), b, w) for b, w in zip(df["shift"], df["shift_week"])],
        "active": df["active"].str.upper() != "FALSE",
    })

    def save(table):
        working = table[table["active"].astype(bool)]
        if (table[["name", "pair", "shift"]] == "").any().any():
            st.error("Har operator ka naam, loom jora aur shift lazmi hai.")
        elif table["name"].str.lower().duplicated().any():
            st.error("Ye naam pehle se mojood hai.")
        elif working.duplicated(["pair", "shift"]).any():
            st.error("Is jore aur shift par pehle se aik operator hai.")
        else:
            out = table.copy()
            out["loom_left"] = [p.split("-")[0] for p in out["pair"]]
            out["loom_right"] = [p.split("-")[1] for p in out["pair"]]
            out["shift_week"] = week_start(today()).isoformat()
            save_tab(sheet_id, "operators", out)

    st.write("**Naya operator**")
    with st.form(f"new_op_{factory}_{st.session_state.get('version', 0)}"):
        name = st.text_input("Operator ka naam")
        pair = st.selectbox("Loom jora", pairs)
        shift = st.radio("Is hafte ki shift", ["A", "B"], horizontal=True,
                         format_func={"A": "A (din)", "B": "B (raat)"}.get)
        add = st.form_submit_button("Operator add karen", type="primary")
    if add:
        row = pd.DataFrame([{"name": name.strip(), "pair": pair, "shift": shift, "active": True}])
        save(row if view.empty else pd.concat([view, row], ignore_index=True))

    if view.empty:
        return
    st.write("**Mojooda operators**")
    st.caption("Kaam chhor dene wale operator ka Active tick hata kar save karen.")
    pairs += [p for p in view["pair"].unique() if p not in pairs]
    edited = st.data_editor(
        view,
        hide_index=True,
        key=f"ops_{factory}_{st.session_state.get('version', 0)}",
        column_config={
            "name": st.column_config.TextColumn("Operator ka naam"),
            "pair": st.column_config.SelectboxColumn("Loom jora", options=pairs),
            "shift": st.column_config.SelectboxColumn("Is hafte ki shift", options=["A", "B"]),
            "active": st.column_config.CheckboxColumn("Active"),
        },
    )
    if st.button("Tabdeeli save karen"):
        out = edited.fillna({"name": "", "pair": "", "shift": "", "active": True}).copy()
        out["name"] = out["name"].str.strip()
        save(out)


def rates_screen(sheet_id, factory):
    df = read_tab(sheet_id, "rates")
    if df.empty:
        df = pd.DataFrame(
            [["Kameez", "piece", 0], ["Shalwar", "meter", 0], ["Shawl", "piece", 0]],
            columns=TABS["rates"],
        )
        st.info("Har item ka rate likh kar save karen.")
    df["rate"] = pd.to_numeric(df["rate"], errors="coerce")

    edited = st.data_editor(
        df,
        num_rows="dynamic",
        hide_index=True,
        key=f"rates_{factory}_{st.session_state.get('version', 0)}",
        column_config={
            "item": st.column_config.TextColumn("Item"),
            "unit": st.column_config.SelectboxColumn(
                "Unit", options=["piece", "meter"]
            ),
            "rate": st.column_config.NumberColumn("Rate (Rs)", min_value=0.0),
        },
    )

    if st.button("Rates save karen", type="primary"):
        out = edited.fillna({"item": "", "unit": "", "rate": 0}).copy()
        out["item"] = out["item"].str.strip()
        if out.empty or (out[["item", "unit"]] == "").any().any() or (out["rate"] <= 0).any():
            st.error("Har item ka naam, unit aur 0 se bara rate lazmi hai.")
        elif out["item"].str.lower().duplicated().any():
            st.error("Aik item do dafa nahi ho sakta.")
        else:
            save_tab(sheet_id, "rates", out)


def settings_screen(sheet_id,
