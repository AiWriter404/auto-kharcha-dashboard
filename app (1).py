import streamlit as st

st.set_page_config(page_title="Auto Kharcha Dashboard", page_icon="🧵", layout="wide")

st.title("🧵 Auto Kharcha Dashboard")
st.caption("Power loom operators ki mazdoori ka hisaab")

st.success("Step 1 kamyab: app live chal rahi hai.")

st.subheader("Aage ye sections banenge")
st.markdown(
    """
1. Google Sheets connection
2. Admin ka Google login, operators aur rates
3. Rozana kaam ki entry
4. Advance aur katoti
5. Daily, weekly aur monthly reports
6. Excel download aur design
"""
)
