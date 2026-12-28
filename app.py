import json

import gspread
import pandas as pd
import streamlit as st

st.set_page_config(page_title="Auto Kharcha Dashboard", page_icon="🧵", layout="wide")

# Sheet ke tabs aur un ke columns
TABS = {
    "operators": ["name", "loom_left", "loom_right", "shift", "active"],
    "rates": ["item", "unit", "rate"],
    "entries": ["date", "shift", "operator", "loom", "item", "unit", "qty", "rate", "amount"],
    "advances": ["date", "operator", "type", "amount", "note"],
    "settings": ["key", "value"],
}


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
        if not ws.row_values(1):
            ws.append_row(headers)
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


def operators_screen(sheet_id, factory):
    df = read_tab(sheet_id, "operators")
    pairs = [f"{n}-{n + 1}" for n in range(1, total_looms(sheet_id), 2)]
    view = pd.DataFrame({
        "name": df["name"],
        "pair": df["loom_left"] + "-" + df["loom_right"],
        "shift": df["shift"],
        "active": df["active"].str.upper() != "FALSE",
    })
    pairs += [p for p in view["pair"].unique() if p not in pairs]

    st.caption("Nayi row: table ke neeche khali line. Delete: row select karke Delete key.")
    edited = st.data_editor(
        view,
        num_rows="dynamic",
        hide_index=True,
        key=f"ops_{factory}_{st.session_state.get('version', 0)}",
        column_config={
            "name": st.column_config.TextColumn("Operator ka naam", required=True),
            "pair": st.column_config.SelectboxColumn("Loom jora", options=pairs, required=True),
            "shift": st.column_config.SelectboxColumn(
                "Shift (A din, B raat)", options=["A", "B"], required=True
            ),
            "active": st.column_config.CheckboxColumn("Active", default=True),
        },
    )

    if st.button("Operators save karen", type="primary"):
        out = edited.fillna({"name": "", "pair": "", "shift": "", "active": True}).copy()
        out["name"] = out["name"].str.strip()
        working = out[out["active"].astype(bool)]
        if (out[["name", "pair", "shift"]] == "").any().any():
            st.error("Har row mein naam, loom jora aur shift lazmi hai.")
        elif out["name"].str.lower().duplicated().any():
            st.error("Do operators ka naam aik jaisa nahi ho sakta.")
        elif working.duplicated(["pair", "shift"]).any():
            st.error("Aik jora aur shift par sirf aik active operator ho sakta hai.")
        else:
            out[["loom_left", "loom_right"]] = [p.split("-") for p in out["pair"]] or None
            save_tab(sheet_id, "operators", out)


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
            "item": st.column_config.TextColumn("Item", required=True),
            "unit": st.column_config.SelectboxColumn(
                "Unit", options=["piece", "meter"], required=True
            ),
            "rate": st.column_config.NumberColumn("Rate (Rs)", min_value=0.0, required=True),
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
    factories = dict(st.secrets["factories"]) if "factories" in st.secrets else {"F1": st.secrets["sheet_id"]}
    factory = st.sidebar.selectbox("Factory", list(factories))
    sheet_id = factories[factory]
    open_sheet(sheet_id)
    if "saved" in st.session_state:
        st.success(st.session_state.pop("saved"))

    st.subheader(f"Factory {factory}")
    tab_ops, tab_rates, tab_set = st.tabs(["Operators", "Rates", "Settings"])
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
