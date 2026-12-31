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


def settings_screen(sheet_id, factory):
    looms = st.number_input(
        "Total looms", min_value=2, step=2, value=total_looms(sheet_id), key=f"looms_{factory}"
    )
    if st.button("Setting save karen", type="primary"):
        if looms % 2:
            st.error("Looms jore mein hain, is liye juft (even) number likhen.")
        else:
            save_tab(sheet_id, "settings", pd.DataFrame([["total_looms", int(looms)]], columns=TABS["settings"]))


def looms_screen(sheet_id, factory):
    saved = dict(read_tab(sheet_id, "looms").values.tolist())
    items = list(read_tab(sheet_id, "rates")["item"])
    if not items:
        st.info("Pehle Rates save karen.")
        return
    looms = [str(n) for n in range(1, total_looms(sheet_id) + 1)]
    view = pd.DataFrame({"loom": looms, "item": [saved.get(n, "") for n in looms]})
    st.caption("Sirf naya tana lagne par item badlen.")
    edited = st.data_editor(
        view,
        hide_index=True,
        disabled=["loom"],
        key=f"setup_{factory}_{st.session_state.get('version', 0)}",
        column_config={
            "loom": "Loom",
            "item": st.column_config.SelectboxColumn("Item", options=items),
        },
    )
    if st.button("Loom setup save karen", type="primary"):
        save_tab(sheet_id, "looms", edited.fillna(""))


def entry_screen(sheet_id, factory):
    now = datetime.now(ZoneInfo("Asia/Karachi"))
    morning = now.hour < 15  # subah ki entry pichhli raat ki hoti hai
    col_date, col_shift = st.columns(2)
    day = col_date.date_input(
        "Tareekh (shift shuru hone ki)",
        value=today() - timedelta(days=1) if morning else today(),
        format="DD/MM/YYYY",
        key=f"day_{factory}",
    )
    shift = col_shift.radio(
        "Shift", ["A", "B"], index=1 if morning else 0, horizontal=True,
        format_func={"A": "A (din)", "B": "B (raat)"}.get, key=f"shift_{factory}",
    )

    ops = read_tab(sheet_id, "operators")
    rates = read_tab(sheet_id, "rates").set_index("item")
    setup = dict(read_tab(sheet_id, "looms").values.tolist())
    entries = read_tab(sheet_id, "entries")
    mine = (entries["date"] == day.isoformat()) & (entries["shift"] == shift)
    saved = {r["loom"]: r for r in entries[mine].to_dict("records")}

    on_duty = {}
    for op in ops.to_dict("records"):
        if op["active"].upper() != "FALSE" and shift_on(day, op["shift"], op["shift_week"]) == shift:
            on_duty[op["loom_left"]] = on_duty[op["loom_right"]] = op["name"]

    rows = []
    for loom in sorted(set(on_duty) | set(saved), key=int):
        old = saved.get(loom)
        rows.append({
            "loom": loom,
            "operator": old["operator"] if old else on_duty[loom],
            "shift": shift,
            "item": old["item"] if old else setup.get(loom, ""),
            "qty": float(old["qty"]) if old else None,
        })
    if not rows:
        st.info("Is shift mein koi operator nahi. Operators tab check karen.")
        return
    view = pd.DataFrame(rows)
    view["qty"] = view["qty"].astype(float)
    if saved:
        st.info("Is shift ka record pehle se save hai. Tabdeeli karke dobara save kar sakte hain.")

    names = sorted(set(ops["name"]) | set(view["operator"]))
    items = sorted((set(rates.index) | set(view["item"])) - {""})
    edited = st.data_editor(
        view,
        hide_index=True,
        disabled=["loom", "shift"],
        key=f"entry_{factory}_{day}_{shift}_{st.session_state.get('version', 0)}",
        column_config={
            "loom": "Loom",
            "operator": st.column_config.SelectboxColumn("Operator", options=names, required=True),
            "shift": "Shift",
            "item": st.column_config.SelectboxColumn("Item", options=items),
            "qty": st.column_config.NumberColumn("Miqdaar", min_value=0.0),
        },
    )

    out, problems = [], []
    for row in edited.to_dict("records"):
        qty = row["qty"]
        if pd.isna(qty) or qty <= 0:
            continue
        old = saved.get(row["loom"])
        if old and old["item"] == row["item"]:
            unit, rate = old["unit"], float(old["rate"])  # purana rate barqarar
        elif row["item"] in rates.index:
            unit, rate = rates.loc[row["item"], "unit"], float(rates.loc[row["item"], "rate"])
        else:
            problems.append(row["loom"])
            continue
        out.append([day.isoformat(), shift, row["operator"], row["loom"], row["item"],
                    unit, float(qty), rate, round(float(qty) * rate, 2)])

    result = pd.DataFrame(out, columns=TABS["entries"])
    if problems:
        st.error("In looms ka item chunen: " + ", ".join(problems))
    if out:
        st.write("**Hisaab**")
        st.dataframe(result[["loom", "operator", "item", "qty", "unit", "rate", "amount"]], hide_index=True)
        st.dataframe(result.groupby("operator", as_index=False)["amount"].sum(), hide_index=True)
        st.metric(f"Shift {shift} ka total", f"Rs {result['amount'].sum():,.0f}")

    if st.button("Shift save karen", type="primary", disabled=bool(problems) or not (out or saved)):
        read_tab.clear()
        latest = read_tab(sheet_id, "entries")
        keep = latest[~((latest["date"] == day.isoformat()) & (latest["shift"] == shift))].copy()
        for col in ["qty", "rate", "amount"]:
            keep[col] = pd.to_numeric(keep[col])
        all_rows = keep.values.tolist() + out
        save_tab(sheet_id, "entries", pd.DataFrame(all_rows, columns=TABS["entries"], dtype=object))


def require_admin():
    """Sirf allowed_emails wale Google accounts aage ja sakte hain."""
    try:
        ready = "auth" in st.secrets and "allowed_emails" in st.secrets
    except FileNotFoundError:
        ready = False
    if not ready:
        st.warning("Login ki secrets set nahi hain: allowed_emails aur [auth].")
        st.stop()

    if not st.user.is_logged_in:
        st.info("Ye dashboard sirf Admin ke liye hai.")
        st.button("Login with Google", type="primary", on_click=st.login)
        st.stop()

    email = str(st.user.get("email", "")).lower()
    allowed = [e.strip().lower() for e in st.secrets["allowed_emails"]]
    if email not in allowed or not st.user.get("email_verified", False):
        st.error(f"{email} ko ijazat nahi hai.")
        st.button("Logout", on_click=st.logout)
        st.stop()

    st.sidebar.write(f"Login: {email}")
    st.sidebar.button("Logout", on_click=st.logout)


st.title("🧵 Auto Kharcha Dashboard")
st.caption("Power loom operators ki mazdoori ka hisaab")

require_admin()
try:
    from advance import advance_screen, week_screen
    from extra import NEW_TABS, combined, ensure_tabs, warping_screen, winder_screen
    from reports import report_screen

    TABS.update(NEW_TABS)

    factories = dict(st.secrets["factories"]) if "factories" in st.secrets else {"F1": st.secrets["sheet_id"]}
    factory = st.sidebar.selectbox("Factory", list(factories))
    sheet_id = factories[factory]
    ensure_tabs(sheet_id, open_sheet(sheet_id))
    everyone = combined(read_tab)
    if "saved" in st.session_state:
        st.toast(st.session_state.pop("saved"), icon="✅")

    st.subheader(f"Factory {factory}")
    tab_entry, tab_warp, tab_wind, tab_adv, tab_week, tab_rep, tab_ops, tab_rates, tab_looms, tab_set = st.tabs(
        ["Loom Entry", "Warping", "Winder", "Advance", "Hafta Hisaab", "Reports",
         "Loom Operators", "Loom Rates", "Loom Setup", "Settings"]
    )
    with tab_warp:
        warping_screen(sheet_id, factory, read_tab, save_tab, today)
    with tab_wind:
        winder_screen(sheet_id, factory, read_tab, save_tab, today, week_start)
    with tab_rep:
        report_screen(sheet_id, factory, read_tab, today, week_start)
    with tab_entry:
        entry_screen(sheet_id, factory)
    with tab_adv:
        advance_screen(sheet_id, factory, everyone, save_tab, today)
    with tab_week:
        week_screen(sheet_id, factory, everyone, save_tab, today, week_start)
    with tab_looms:
        looms_screen(sheet_id, factory)
    with tab_ops:
        operators_screen(sheet_id, factory)
    with tab_rates:
        rates_screen(sheet_id, factory)
    with tab_set:
        settings_screen(sheet_id, factory)
except KeyError as e:
    st.error(f"Secrets mein ye cheez nahi mili: {e}")
except json.JSONDecodeError:
    st.error("service_account_json theek paste nahi hua.")
except PermissionError:
    st.error("Sheet ki ijazat nahi. Sheet service account se share honi chahiye.")
except gspread.SpreadsheetNotFound:
    st.error("Sheet nahi mili. Sheet ID check karen.")
except gspread.exceptions.APIError:
    st.error("Google Sheets ne jawab nahi diya. 1 minute baad page refresh karen.")
