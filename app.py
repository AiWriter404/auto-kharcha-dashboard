import json

import gspread
import streamlit as st

st.set_page_config(page_title="Auto Kharcha Dashboard", page_icon="🧵", layout="wide")

# Sheet ke tabs aur un ke columns
TABS = {
    "operators": ["name", "loom_left", "loom_right", "shift", "active"],
    "rates": ["item", "unit", "rate"],
    "entries": ["date", "shift", "operator", "loom", "item", "unit", "qty", "rate", "amount"],
    "advances": ["date", "operator", "type", "amount", "note"],
}


def open_sheet():
    info = json.loads(st.secrets["service_account_json"])
    client = gspread.service_account_from_dict(
        info, scopes=["https://www.googleapis.com/auth/spreadsheets"]
    )
    return client.open_by_key(st.secrets["sheet_id"])


def setup_tabs(book):
    existing = {ws.title: ws for ws in book.worksheets()}
    for title, headers in TABS.items():
        ws = existing.get(title) or book.add_worksheet(title, rows=1000, cols=len(headers))
        if not ws.row_values(1):
            ws.append_row(headers)


st.title("🧵 Auto Kharcha Dashboard")
st.caption("Power loom operators ki mazdoori ka hisaab")

try:
    missing = [k for k in ("sheet_id", "service_account_json") if k not in st.secrets]
except FileNotFoundError:
    missing = ["sheet_id", "service_account_json"]

if missing:
    st.warning("Secrets abhi set nahi hue: " + ", ".join(missing))
    st.stop()

try:
    setup_tabs(open_sheet())
except json.JSONDecodeError:
    st.error("service_account_json theek paste nahi hua. Poori JSON file dobara paste karen.")
except PermissionError:
    st.error("Sheet ki ijazat nahi. Sheets API enable aur sheet service account se share honi chahiye.")
except gspread.SpreadsheetNotFound:
    st.error("Sheet nahi mili. sheet_id check karen.")
except Exception as e:
    st.error(f"Connection fail: {type(e).__name__}")
else:
    st.success("Step 2 kamyab: Google Sheet connect ho gayi, tabs tayyar hain.")
