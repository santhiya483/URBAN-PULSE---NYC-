import os
import certifi
import pandas as pd
import pymysql
import plotly.express as px
import streamlit as st

st.set_page_config(page_title="Urban Pulse | NYC 311 Analytics", page_icon="🏙️", layout="wide")

st.title("🏙️ Urban Pulse")
st.subheader("NYC 311 Service Requests Analytics")
st.markdown("Explore NYC 311 complaint patterns, agency workload, borough distribution and resolution performance.")

# Read credentials from Streamlit Cloud Secrets or environment variables.
def get_setting(key):
    try:
        value = st.secrets.get(key)
        if value not in (None, ""):
            return value
    except Exception:
        pass
    return os.getenv(key)

@st.cache_data(ttl=300)
def load_data():
    required = ["TIDB_HOST", "TIDB_USER", "TIDB_PASSWORD", "TIDB_DATABASE"]
    missing = [key for key in required if not get_setting(key)]
    if missing:
        raise RuntimeError("Missing database settings: " + ", ".join(missing))

    conn = pymysql.connect(
        host=get_setting("TIDB_HOST"),
        user=get_setting("TIDB_USER"),
        password=get_setting("TIDB_PASSWORD"),
        port=int(get_setting("TIDB_PORT") or 4000),
        database=get_setting("TIDB_DATABASE"),
        ssl={"ca": certifi.where()},
        connect_timeout=20,
        read_timeout=120,
        write_timeout=30,
        cursorclass=pymysql.cursors.DictCursor,
    )
    try:
        with conn.cursor() as cursor:
            cursor.execute("SELECT * FROM service_requests")
            rows = cursor.fetchall()
            columns = [item[0] for item in cursor.description]
        return pd.DataFrame(rows, columns=columns)
    finally:
        conn.close()

try:
    with st.spinner("Connecting to TiDB Cloud and loading service requests..."):
        df = load_data()
except Exception as exc:
    st.error("Could not load data from TiDB Cloud.")
    st.info("Add TIDB_HOST, TIDB_USER, TIDB_PASSWORD, TIDB_DATABASE and TIDB_PORT to Streamlit Community Cloud → App settings → Secrets.")
    st.caption(f"Technical detail: {exc}")
    st.stop()

# Normalize data types used by the dashboard.
for col in ["created_date", "closed_date"]:
    if col in df.columns:
        df[col] = pd.to_datetime(df[col], errors="coerce")
if "resolution_hours" in df.columns:
    df["resolution_hours"] = pd.to_numeric(df["resolution_hours"], errors="coerce")

st.sidebar.header("Dashboard Navigation")
page = st.sidebar.radio("Select Analysis", [
    "Overview", "Complaint Analysis", "Agency & Borough Analysis",
    "Resolution Analysis", "Geographical Analysis"
])
st.sidebar.divider()
st.sidebar.header("Dashboard Filters")

if "created_date" in df.columns and df["created_date"].notna().any():
    min_date = df["created_date"].min().date()
    max_date = df["created_date"].max().date()
    start_date = st.sidebar.date_input("Start Date", value=min_date, min_value=min_date, max_value=max_date)
    end_date = st.sidebar.date_input("End Date", value=max_date, min_value=min_date, max_value=max_date)
else:
    start_date = end_date = None

borough_values = sorted(df["borough"].dropna().astype(str).unique()) if "borough" in df.columns else []
complaint_values = sorted(df["complaint_type"].dropna().astype(str).unique()) if "complaint_type" in df.columns else []
selected_boroughs = st.sidebar.multiselect("Select Borough", borough_values, default=borough_values)
selected_complaints = st.sidebar.multiselect("Select Complaint Type", complaint_values, default=complaint_values)

filtered = df.copy()
if start_date is not None and end_date is not None and "created_date" in filtered.columns:
    filtered = filtered[filtered["created_date"].dt.date.between(start_date, end_date)]
if "borough" in filtered.columns and borough_values:
    filtered = filtered[filtered["borough"].astype(str).isin(selected_boroughs)]
if "complaint_type" in filtered.columns and complaint_values:
    filtered = filtered[filtered["complaint_type"].astype(str).isin(selected_complaints)]

valid_hours = pd.Series(dtype="float64")
if "resolution_hours" in filtered.columns:
    valid_hours = filtered.loc[filtered["resolution_hours"].notna() & (filtered["resolution_hours"] >= 0), "resolution_hours"]
closed_count = int(filtered["closed_date"].notna().sum()) if "closed_date" in filtered.columns else 0
row_count = len(filtered)
closure_rate = (closed_count / row_count * 100) if row_count else 0
open_count = row_count - closed_count
median_hours = valid_hours.median() if not valid_hours.empty else float("nan")
over_72_count = int((valid_hours > 72).sum())
over_72_pct = (over_72_count / len(valid_hours) * 100) if len(valid_hours) else 0

st.caption(f"Showing {row_count:,} of {len(df):,} records after applying filters.")

if page == "Overview":
    st.header("Project Overview")
    k1, k2, k3, k4, k5 = st.columns(5)
    k1.metric("Total Requests", f"{filtered['unique_key'].nunique():,}" if "unique_key" in filtered.columns else f"{row_count:,}")
    k2.metric("Recorded Closure", f"{closure_rate:.2f}%")
    k3.metric("Open Requests", f"{open_count:,}")
    k4.metric("Median Resolution", f"{median_hours:.2f} hrs" if pd.notna(median_hours) else "N/A")
    k5.metric("Over 72 Hours", f"{over_72_pct:.2f}%" if len(valid_hours) else "N/A")
    st.divider()
    left, right = st.columns(2)
    if "complaint_type" in filtered.columns:
        top_complaints = filtered["complaint_type"].value_counts().head(10).rename_axis("Complaint Type").reset_index(name="Requests")
        left.plotly_chart(px.bar(top_complaints, x="Requests", y="Complaint Type", orientation="h", title="Top 10 Complaint Categories"), use_container_width=True)
    if "borough" in filtered.columns:
        borough_counts = filtered["borough"].value_counts().rename_axis("Borough").reset_index(name="Requests")
        right.plotly_chart(px.bar(borough_counts, x="Borough", y="Requests", title="Requests by Borough"), use_container_width=True)
    st.subheader("Filtered Records Preview")
    st.dataframe(filtered.head(100), use_container_width=True)

elif page == "Complaint Analysis":
    st.header("Complaint Type Analysis")
    if "complaint_type" not in filtered.columns:
        st.warning("complaint_type column is not available.")
    else:
        summary = filtered["complaint_type"].value_counts().head(10).rename_axis("Complaint Type").reset_index(name="Total Requests")
        st.plotly_chart(px.bar(summary, x="Complaint Type", y="Total Requests", title="Top 10 Complaint Categories"), use_container_width=True)
        st.subheader("Complaint Summary")
        st.dataframe(summary, use_container_width=True)

elif page == "Agency & Borough Analysis":
    st.header("Agency & Borough Analysis")
    left, right = st.columns(2)
    if "agency" in filtered.columns:
        agency_summary = filtered["agency"].value_counts().head(10).rename_axis("Agency").reset_index(name="Requests")
        left.plotly_chart(px.bar(agency_summary, x="Agency", y="Requests", title="Top Agencies by Workload"), use_container_width=True)
        left.dataframe(agency_summary, use_container_width=True)
    if "borough" in filtered.columns:
        borough_summary = filtered["borough"].value_counts().rename_axis("Borough").reset_index(name="Requests")
        right.plotly_chart(px.bar(borough_summary, x="Borough", y="Requests", title="Requests by Borough"), use_container_width=True)
        right.dataframe(borough_summary, use_container_width=True)

elif page == "Resolution Analysis":
    st.header("Resolution Time Analysis")
    if valid_hours.empty:
        st.warning("No valid non-negative resolution_hours values in the selected data.")
    else:
        a, b, c = st.columns(3)
        a.metric("Valid Resolution Records", f"{len(valid_hours):,}")
        b.metric("Mean Resolution", f"{valid_hours.mean():.2f} hrs")
        c.metric("Requests Over 72 Hours", f"{over_72_count:,}")
        st.plotly_chart(px.histogram(valid_hours, nbins=40, title="Distribution of Resolution Hours", labels={"value": "Resolution Hours"}), use_container_width=True)
        if "agency" in filtered.columns:
            agency_resolution = filtered.loc[filtered["resolution_hours"].notna() & (filtered["resolution_hours"] >= 0)].groupby("agency", dropna=True)["resolution_hours"].median().sort_values(ascending=False).head(10).reset_index(name="Median Resolution Hours")
            st.plotly_chart(px.bar(agency_resolution, x="agency", y="Median Resolution Hours", title="Median Resolution Time by Agency"), use_container_width=True)
            st.dataframe(agency_resolution, use_container_width=True)

elif page == "Geographical Analysis":
    st.header("Geographical Analysis")
    if "incident_zip" in filtered.columns:
        zip_summary = filtered.groupby("incident_zip", dropna=True).size().sort_values(ascending=False).head(10).rename("Requests").reset_index()
        zip_summary["incident_zip"] = zip_summary["incident_zip"].astype(str)
        st.plotly_chart(px.bar(zip_summary, x="incident_zip", y="Requests", title="Top 10 ZIP Codes by Request Volume"), use_container_width=True)
        st.dataframe(zip_summary, use_container_width=True)
    if {"latitude", "longitude"}.issubset(filtered.columns):
        geo = filtered[["latitude", "longitude"]].copy()
        geo["latitude"] = pd.to_numeric(geo["latitude"], errors="coerce")
        geo["longitude"] = pd.to_numeric(geo["longitude"], errors="coerce")
        geo = geo.dropna()
        geo = geo[geo["latitude"].between(40.4, 41.0) & geo["longitude"].between(-74.3, -73.6)]
        if not geo.empty:
            st.plotly_chart(px.scatter_geo(geo.sample(min(len(geo), 5000), random_state=42), lat="latitude", lon="longitude", scope="north america", title="NYC 311 Request Locations", opacity=0.45), use_container_width=True)
        else:
            st.info("No valid coordinates are available for the selected filters.")
    else:
        st.info("Latitude and longitude columns are not available in this dataset.")

st.sidebar.caption("Urban Pulse | NYC 311 Service Requests Analytics")
