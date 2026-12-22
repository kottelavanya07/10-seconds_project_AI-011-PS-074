"""Streamlit utility-management dashboard backed by the SQLite services."""

from datetime import date
from decimal import Decimal

import pandas as pd
import streamlit as st

from src.anomalies.service import AnomalyService
from src.billing.engine import BillingService
from src.commands import CommandProcessor
from src.connections.models import Connection, ConnectionCategory
from src.connections.service import ConnectionService
from src.database import Database
from src.readings import ReadingService


def run_dashboard() -> None:
    st.set_page_config(page_title="Water Utility Billing", page_icon="💧", layout="wide")
    st.markdown(
        """<style>
        .stApp {background:#f4f8fc}
        [data-testid="stSidebar"] {background:#102a43}
        [data-testid="stSidebar"] * {color:white}
        .block-container {padding-top:1.6rem}
        div[data-testid="stMetric"] {background:white;padding:18px;border-radius:12px;
          box-shadow:0 2px 12px rgba(16,42,67,.08)}
        </style>""", unsafe_allow_html=True,
    )
    db = Database()
    connections = ConnectionService(db)
    readings = ReadingService(db)
    billing = BillingService(db)
    anomalies = AnomalyService(db)
    st.sidebar.title("WATER UTILITY")
    page = st.sidebar.radio("Navigation", [
        "Dashboard", "Connections", "Meter Readings", "Billing",
        "Anomaly Management", "Generated Bills", "Anomaly Register",
    ])
    st.title(page)
    if page == "Dashboard":
        conn = connections.list()
        bills = billing.list()
        anomaly_rows = anomalies.register()
        c1, c2, c3, c4 = st.columns(4)
        c1.metric("Active connections", len(conn))
        c2.metric("Bills generated", len(bills))
        c3.metric("Recorded anomalies", len(anomaly_rows))
        c4.metric("Current month billed", sum((Decimal(b["total"]) for b in bills if b["billing_month"] == date.today().strftime("%Y-%m")), Decimal("0")))
        st.subheader("Recent bills")
        _table(st, bills[:10])
    elif page == "Connections":
        st.subheader("Add a connection")
        with st.form("add_connection"):
            c1, c2 = st.columns(2)
            connection_id = c1.text_input("Connection ID")
            consumer_name = c2.text_input("Consumer name")
            address = st.text_area("Address")
            category = st.selectbox("Category", [c.value for c in ConnectionCategory])
            meter_id = st.text_input("Meter ID")
            c1, c2, c3 = st.columns(3)
            pipe = c1.selectbox("Pipe size (mm)", [15, 20, 25, 40])
            flats = c2.number_input("Apartment flat count (use 1 for a single property)", 0, 100000, 1)
            contract = c3.number_input("Bulk contract quantity (kL)", 0.0, 1000000.0, 0.0)
            sewerage = st.checkbox("Sewerage connected")
            borewell = st.checkbox("Borewell")
            rwh = st.checkbox("Rainwater harvesting installed")
            if st.form_submit_button("Add connection"):
                try:
                    result = connections.add(Connection(connection_id, consumer_name, address, category, meter_id, pipe, sewerage, borewell, rwh, flats, Decimal(str(contract))))
                    st.success(f"Connection {result['connection_id']} added")
                except (ValueError, TypeError) as exc:
                    st.error(str(exc))
        search = st.text_input("Search connections")
        _table(st, connections.list(search))
        st.subheader("Update connection")
        choices = [r["connection_id"] for r in connections.list()]
        if choices:
            selected = st.selectbox("Connection to update", choices)
            existing = connections.get(selected)
            with st.form("update_connection"):
                name = st.text_input("Consumer name", existing["consumer_name"])
                addr = st.text_area("Address", existing["address"])
                category = st.selectbox(
                    "Category", [c.value for c in ConnectionCategory],
                    index=[c.value for c in ConnectionCategory].index(existing["category"]),
                )
                meter = st.text_input("Meter ID", existing["meter_id"])
                pipe = st.selectbox("Pipe size (mm)", [15, 20, 25, 40], index=[15, 20, 25, 40].index(existing["pipe_size_mm"]))
                flats = st.number_input("Apartment flat count", 0, 100000, int(existing["flat_count"]))
                contract = st.number_input(
                    "Bulk contract quantity (kL)", 0.0, 1000000.0,
                    float(existing["bulk_contract_quantity"]),
                )
                sewerage = st.checkbox("Sewerage connected", value=bool(existing["sewerage_connected"]))
                borewell = st.checkbox("Borewell", value=bool(existing["borewell"]))
                rwh = st.checkbox("Rainwater harvesting installed", value=bool(existing["rwh_installed"]))
                if st.form_submit_button("Save updates"):
                    try:
                        connections.update(selected, {
                            "consumer_name": name, "address": addr, "category": category,
                            "meter_id": meter, "pipe_size_mm": pipe, "flat_count": flats,
                            "bulk_contract_quantity": contract, "sewerage_connected": sewerage,
                            "borewell": borewell, "rwh_installed": rwh,
                        })
                        st.success("Connection updated")
                    except ValueError as exc:
                        st.error(str(exc))
    elif page == "Meter Readings":
        choices = [r["connection_id"] for r in connections.list()]
        if choices:
            with st.form("reading"):
                connection_id = st.selectbox("Connection", choices)
                month = st.text_input("Billing month (YYYY-MM)", date.today().strftime("%Y-%m"))
                value = st.number_input("Cumulative meter reading (kL)", min_value=0.0, format="%.3f")
                remark = st.selectbox("Remark", ["NORMAL", "STUCK", "DOOR_LOCKED", "REVERSED", "BURST", "TAMPER_SEAL_BROKEN"])
                correction = st.checkbox("Authorized correction")
                if st.form_submit_button("Record reading"):
                    try:
                        result = readings.record(connection_id, month, Decimal(str(value)), remark, correction)
                        st.success(f"Reading stored; {result['billed_kilolitres']} kL billed, {result['fractional_carry']} kL carried forward")
                    except ValueError as exc:
                        st.error(str(exc))
            selected = st.selectbox("Reading history for", choices)
            _table(st, readings.history(selected))
        else:
            st.info("Add a connection first.")
    elif page == "Billing":
        choices = [r["connection_id"] for r in connections.list()]
        if choices:
            with st.form("generate_bill"):
                cid = st.selectbox("Connection", choices)
                month = st.text_input("Billing month (YYYY-MM)", date.today().strftime("%Y-%m"))
                if st.form_submit_button("Generate bill"):
                    try:
                        result = billing.generate(cid, month)
                        st.success(f"Bill generated. Total: Rs {result['total']}")
                        st.session_state["print_bill"] = result
                    except ValueError as exc:
                        st.error(str(exc))
        bill = st.session_state.get("print_bill")
        if bill:
            st.subheader("Printable bill")
            st.markdown(f"**Connection:** {bill['connection_id']} &nbsp;&nbsp; **Month:** {bill['billing_month']}")
            st.table({"Charge": ["Water", "Sewerage", "Borewell", "Sanitary cess", "RWH rebate", "Anomaly penalty", "Total"],
                      "Amount (Rs)": [bill["water_charge"], bill["sewerage_charge"], bill["borewell_charge"], bill["sanitary_cess"], bill["rwh_rebate"], bill["anomaly_penalty"], bill["total"]]})
            st.caption("Use your browser's print command to print this bill.")
    elif page == "Anomaly Management":
        choices = [r["connection_id"] for r in connections.list()]
        if choices:
            cid = st.selectbox("Connection", choices)
            month = st.text_input("Billing month", date.today().strftime("%Y-%m"))
            tab1, tab2, tab3, tab4 = st.tabs([
                "Meter test", "Tamper inspection", "Burst repair", "Meter replacement",
            ])
            with tab1:
                result = st.selectbox("Meter test result", ["OK", "STUCK"])
                affected = st.text_input("Affected months, comma-separated (for confirmed STUCK)")
                if st.button("Save meter test"):
                    try:
                        anomalies.process_result("METER_TEST_RESULT", {"connection_id": cid, "billing_month": month, "result": result, "affected_months": [m.strip() for m in affected.split(",") if m.strip()]})
                        st.success("Meter test result recorded")
                    except ValueError as exc:
                        st.error(str(exc))
            with tab2:
                inspection = st.selectbox("Inspection result", ["NO_TAMPER", "TAMPER_CONFIRMED"])
                if st.button("Save inspection"):
                    try:
                        anomalies.process_result("TAMPER_INSPECTION_RESULT", {"connection_id": cid, "billing_month": month, "result": inspection})
                        st.success("Inspection result recorded")
                    except ValueError as exc:
                        st.error(str(exc))
            with tab3:
                repair_date = st.date_input("Repair date")
                if st.button("Confirm repair"):
                    try:
                        anomalies.process_result("BURST_REPAIR_CONFIRMATION", {"connection_id": cid, "billing_month": month, "repair_date": repair_date.isoformat()})
                        st.success("Burst repair recorded")
                    except ValueError as exc:
                        st.error(str(exc))
            with tab4:
                old_final = st.number_input("Old meter final reading", min_value=0.0, key="old_final")
                previous = st.number_input("Previous meter reading", min_value=0.0, key="previous")
                new_initial = st.number_input("New meter initial reading", min_value=0.0, key="new_initial")
                current = st.number_input("Current meter reading", min_value=0.0, key="new_current")
                if st.button("Record meter replacement"):
                    try:
                        result = CommandProcessor(db).process([{
                            "command": "METER_REPLACEMENT",
                            "data": {
                                "connection_id": cid,
                                "billing_month": month,
                                "old_final_reading": str(old_final),
                                "previous_reading": str(previous),
                                "new_initial_reading": str(new_initial),
                                "current_reading": str(current),
                            },
                        }])
                        outcome = result["results"][0]
                        if outcome["status"] == "success":
                            st.success("Meter replacement reading recorded")
                            if outcome["result"]["flags"] != "[]":
                                st.warning(f"Check clamped meter values: {outcome['result']['flags']}")
                        else:
                            st.error(outcome["error"])
                    except (ValueError, KeyError) as exc:
                        st.error(str(exc))
        else:
            st.info("Add a connection first.")
    elif page == "Generated Bills":
        _table(st, billing.list(st.text_input("Search by connection or consumer")))
    elif page == "Anomaly Register":
        month = st.text_input("Filter by billing month (optional)")
        _table(st, anomalies.register(month))


def _table(st, rows: list[dict]) -> None:
    if rows:
        st.dataframe(pd.DataFrame(rows), use_container_width=True, hide_index=True)
    else:
        st.info("No records to display.")
