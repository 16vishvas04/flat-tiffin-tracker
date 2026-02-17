import streamlit as st
import pandas as pd
from datetime import date, datetime
import gspread
from oauth2client.service_account import ServiceAccountCredentials

# --- CONFIGURATION ---
# The name of your Google Sheet file (must match exactly)
SHEET_NAME = "Tiffin Tracker"
FLATMATES = ["vishvas", "dip", "meet", "kashyap", "siddharth", "parag"]


# --- GOOGLE SHEETS CONNECTION ---
def get_google_sheet():
    # We load secrets from Streamlit's secret manager
    scope = ['https://spreadsheets.google.com/feeds', 'https://www.googleapis.com/auth/drive']
    creds_dict = st.secrets["gcp_service_account"]
    creds = ServiceAccountCredentials.from_json_keyfile_dict(creds_dict, scope)
    client = gspread.authorize(creds)
    return client.open(SHEET_NAME)


def get_data(sheet):
    # Read 'current_orders' tab
    worksheet = sheet.worksheet("current_orders")
    data = worksheet.get_all_records()
    df = pd.DataFrame(data)

    # Initialize if empty
    if df.empty:
        df = pd.DataFrame(columns=['Date', 'Menu'] + FLATMATES)
        # We don't save back immediately to avoid API spam, handled in app logic

    return df


def save_data(sheet, df):
    worksheet = sheet.worksheet("current_orders")
    # Clear and rewrite - simple but effective for small data
    worksheet.clear()
    # update with headers and data
    worksheet.update([df.columns.values.tolist()] + df.values.tolist())


def save_history(sheet, df):
    worksheet = sheet.worksheet("order_history")
    # Append creates a new row at the bottom
    current_data = worksheet.get_all_values()
    if not current_data:
        # Add headers if empty
        worksheet.append_row(df.columns.values.tolist())

    # Append all new rows
    for index, row in df.iterrows():
        worksheet.append_row(row.tolist())


# --- APP LAYOUT ---
st.set_page_config(page_title="Flat Tiffin Portal", layout="centered")

# Initialize Connection
try:
    sheet = get_google_sheet()
    df = get_data(sheet)
except Exception as e:
    st.error(f"Connection Error: {e}")
    st.stop()

today_str = str(date.today())

# Ensure today's row exists
if df.empty or today_str not in df['Date'].values:
    new_row = {name: False for name in FLATMATES}
    new_row['Date'] = today_str
    new_row['Menu'] = "TBD"
    # Convert bools to integers/strings for Sheets compatibility
    df = pd.concat([df, pd.DataFrame([new_row])], ignore_index=True)
    save_data(sheet, df)

today_idx = df.index[df['Date'] == today_str][0]

# --- SIDEBAR ---
st.sidebar.title("Tiffin Tracker")
if st.sidebar.button("Refresh Data"):
    st.rerun()

# Magic Link Logic
query_params = st.query_params
default_idx = 0
if "user" in query_params:
    user_param = query_params["user"]
    if user_param in FLATMATES:
        default_idx = FLATMATES.index(user_param)

current_user = st.sidebar.selectbox("Select Profile", FLATMATES, index=default_idx)
page = st.sidebar.radio("Navigate", ["Daily Entry", "Summary & Settle"])

with st.sidebar.expander("Get Personal Links"):
    st.write("Share these specific links:")
    for mate in FLATMATES:
        st.text(f"For {mate}: /?user={mate}")

# --- PAGE 1: DAILY ENTRY ---
if page == "Daily Entry":
    st.title(f"Hi, {current_user}")
    st.caption(f"Date: {today_str}")

    st.subheader("Today's Menu")
    current_menu = df.at[today_idx, 'Menu']
    new_menu = st.text_area("Update Menu:", value=str(current_menu), height=70)

    if new_menu != current_menu:
        df.at[today_idx, 'Menu'] = new_menu
        save_data(sheet, df)
        st.success("Menu updated!")

    st.divider()

    st.subheader("Your Status")
    # Sheets might return 'TRUE'/'FALSE' strings or 1/0
    raw_status = df.at[today_idx, current_user]
    is_eating = str(raw_status).upper() == 'TRUE'

    col1, col2 = st.columns([1, 2])
    with col1:
        if is_eating:
            st.success("EATING")
            if st.button("Change to: NOT EATING", type="primary"):
                df.at[today_idx, current_user] = False  # Save as boolean, Sheets handles it
                save_data(sheet, df)
                st.rerun()
        else:
            st.error("OUT")
            if st.button("Change to: EATING"):
                df.at[today_idx, current_user] = True
                save_data(sheet, df)
                st.rerun()
    with col2:
        if is_eating:
            st.info(f"**{current_user}** is IN.")
        else:
            st.info(f"**{current_user}** is OUT.")

# --- PAGE 2: SUMMARY ---
elif page == "Summary & Settle":
    st.title("Manager Dashboard")

    st.subheader("Current Tiffin Counts")
    if not df.empty:
        # Convert all user columns to numeric for summing (Sheets sometimes reads as text)
        for mate in FLATMATES:
            df[mate] = df[mate].apply(lambda x: 1 if str(x).upper() == 'TRUE' else 0)

        counts = df[FLATMATES].sum().sort_values(ascending=False)
        st.bar_chart(counts)
        st.write("Total Plates:")
        st.dataframe(counts.to_frame(name="Plates"), use_container_width=True)

        st.subheader("Detailed Log")
        st.dataframe(df.style.highlight_max(axis=0), use_container_width=True)
    else:
        st.info("No records found.")

    st.divider()

    st.subheader("End of Month / Settle Up")
    with st.expander("Danger Zone: Clear & Archive Logs"):
        st.warning("Moves records to history. Reset counts to 0.")
        if st.button("Confirm Settle Up"):
            # 1. Archive to history tab
            df['Settled_Date'] = str(datetime.now())
            save_history(sheet, df)

            # 2. Clear current tab (keep headers)
            worksheet = sheet.worksheet("current_orders")
            worksheet.clear()
            worksheet.append_row(['Date', 'Menu'] + FLATMATES)

            st.success("Settled up! Starting fresh.")
            st.balloons()
            st.rerun()