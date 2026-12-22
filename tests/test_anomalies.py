import json
from decimal import Decimal

from src.anomalies.service import AnomalyService
from src.billing.engine import BillingService
from src.commands import CommandProcessor
from src.connections.models import Connection
from src.connections.service import ConnectionService
from src.database import Database
from src.readings import ReadingService


def services(tmp_path):
    database = Database(tmp_path / "anomalies.sqlite3")
    ConnectionService(database).add(
        Connection("C1", "Test", "Address", "DOMESTIC", "M1", 15, flat_count=1)
    )
    return database, ReadingService(database), BillingService(database), AnomalyService(database)


def test_door_locked_estimate_and_third_month_notice(tmp_path):
    database, readings, billing, anomalies = services(tmp_path)
    for month, value in (("2026-01", "10"), ("2026-02", "20"), ("2026-03", "30")):
        readings.record("C1", month, value)
    readings.record("C1", "2026-04", "30", "DOOR_LOCKED")
    readings.record("C1", "2026-05", "30", "DOOR_LOCKED")
    readings.record("C1", "2026-06", "30", "DOOR_LOCKED")
    for month in ("2026-04", "2026-05", "2026-06"):
        billing.generate("C1", month)
    june = database.one(
        "SELECT details FROM bills WHERE connection_id='C1' AND billing_month='2026-06'"
    )
    assert json.loads(june["details"])["billable_consumption"] == "15.0"
    assert any(row["anomaly_type"] == "DOOR_LOCKED_NOTICE" for row in anomalies.register("2026-06"))


def test_normal_reading_reconciles_prior_door_locked_bills(tmp_path):
    database, readings, billing, anomalies = services(tmp_path)
    readings.record("C1", "2026-01", "10")
    readings.record("C1", "2026-02", "10", "DOOR_LOCKED")
    readings.record("C1", "2026-03", "10", "DOOR_LOCKED")
    readings.record("C1", "2026-04", "35", "NORMAL")
    billing.generate("C1", "2026-02")
    billing.generate("C1", "2026-03")
    billing.generate("C1", "2026-04")
    february = database.one(
        "SELECT consumption,details FROM bills WHERE connection_id='C1' AND billing_month='2026-02'"
    )
    march = database.one(
        "SELECT consumption FROM bills WHERE connection_id='C1' AND billing_month='2026-03'"
    )
    april = database.one(
        "SELECT consumption FROM bills WHERE connection_id='C1' AND billing_month='2026-04'"
    )
    assert [february["consumption"], march["consumption"], april["consumption"]] == ["10", "9", "6"]
    assert json.loads(february["details"])["door_locked_reconciled"] is True
    assert any(row["anomaly_type"] == "DOOR_LOCKED_RECONCILIATION" for row in anomalies.register("2026-04"))


def test_stuck_detection_bills_prior_normal_average(tmp_path):
    _, readings, billing, anomalies = services(tmp_path)
    readings.record("C1", "2026-01", "6")
    readings.record("C1", "2026-02", "6")
    readings.record("C1", "2026-03", "6")
    bill = billing.generate("C1", "2026-03")
    assert Decimal(json.loads(bill["details"])["billable_consumption"]) == Decimal("6")
    assert anomalies.register("2026-03")[0]["anomaly_type"] == "STUCK"


def test_door_locked_uses_default_when_fewer_than_three_normal_months(tmp_path):
    _, readings, billing, _ = services(tmp_path)
    readings.record("C1", "2026-01", "0", "DOOR_LOCKED")
    bill = billing.generate("C1", "2026-01")
    assert Decimal(json.loads(bill["details"])["billable_consumption"]) == Decimal("15")


def test_exact_five_average_does_not_trigger_stuck_detection(tmp_path):
    _, readings, billing, anomalies = services(tmp_path)
    readings.record("C1", "2026-01", "5")
    readings.record("C1", "2026-02", "5")
    readings.record("C1", "2026-03", "5")
    billing.generate("C1", "2026-03")
    assert not any(row["anomaly_type"] == "STUCK" for row in anomalies.register("2026-03"))


def test_tamper_penalty_and_no_tamper_waiver(tmp_path):
    database, readings, billing, anomalies = services(tmp_path)
    readings.record("C1", "2026-01", "10")
    readings.record("C1", "2026-02", "20", "TAMPER_SEAL_BROKEN")
    bill = billing.generate("C1", "2026-02")
    assert bill["anomaly_penalty"] == "5000.00"
    before = Decimal(bill["total"])
    anomalies.process_result("TAMPER_INSPECTION_RESULT", {
        "connection_id": "C1", "billing_month": "2026-02", "result": "NO_TAMPER",
    })
    after = database.one(
        "SELECT total,anomaly_penalty FROM bills WHERE connection_id='C1' AND billing_month='2026-02'"
    )
    assert after["anomaly_penalty"] == "0.00"
    assert Decimal(after["total"]) == before - Decimal("5000")


def test_no_tamper_result_before_bill_prevents_penalty(tmp_path):
    _, readings, billing, anomalies = services(tmp_path)
    readings.record("C1", "2026-01", "10")
    readings.record("C1", "2026-02", "20", "TAMPER_SEAL_BROKEN")
    anomalies.process_result("TAMPER_INSPECTION_RESULT", {
        "connection_id": "C1", "billing_month": "2026-02", "result": "NO_TAMPER",
    })
    bill = billing.generate("C1", "2026-02")
    assert bill["anomaly_penalty"] == "0.00"


def test_reversed_reading_uses_double_highest_until_replacement(tmp_path):
    database, readings, billing, _ = services(tmp_path)
    readings.record("C1", "2026-01", "10")
    readings.record("C1", "2026-02", "20", "REVERSED")
    february = billing.generate("C1", "2026-02")
    assert february["consumption"] == "20"
    readings.record(
        "C1", "2026-03", "30", "NORMAL",
        replacement_consumption=Decimal("10"),
    )
    march = billing.generate("C1", "2026-03")
    assert march["consumption"] == "20"
    readings.record(
        "C1", "2026-04", "5", "METER_REPLACED",
        replacement_consumption=Decimal("0"),
    )
    billing.generate("C1", "2026-04")
    readings.record("C1", "2026-05", "10")
    may = billing.generate("C1", "2026-05")
    assert may["consumption"] == "5"


def test_confirmed_stuck_meter_rebills_affected_month(tmp_path):
    database, readings, billing, anomalies = services(tmp_path)
    readings.record("C1", "2026-01", "6")
    readings.record("C1", "2026-02", "6")
    readings.record("C1", "2026-03", "6", "STUCK")
    billing.generate("C1", "2026-02")
    billing.generate("C1", "2026-03")
    anomalies.process_result("METER_TEST_RESULT", {
        "connection_id": "C1",
        "billing_month": "2026-03",
        "result": "STUCK",
        "affected_months": ["2026-02"],
    })
    february = database.one(
        "SELECT consumption,details FROM bills WHERE connection_id='C1' AND billing_month='2026-02'"
    )
    assert february["consumption"] == "6"
    assert json.loads(february["details"])["rebilled_after_stuck_confirmation"] is True


def test_meter_replacement_flags_negative_components(tmp_path):
    database, _, _, _ = services(tmp_path)
    processor = CommandProcessor(database)
    result = processor.process([{
        "command": "METER_REPLACEMENT",
        "data": {
            "connection_id": "C1", "billing_month": "2026-01",
            "old_final_reading": "90", "previous_reading": "100",
            "new_initial_reading": "20", "current_reading": "10",
        },
    }])
    assert result["success_count"] == 1
    reading = database.one("SELECT * FROM readings WHERE connection_id='C1'")
    assert json.loads(reading["flags"]) == [
        "NEGATIVE_OLD_METER_COMPONENT_CLAMPED",
        "NEGATIVE_NEW_METER_COMPONENT_CLAMPED",
    ]
    assert reading["consumption"] == "0"


def test_burst_excess_uses_lowest_rate_after_confirmed_repair(tmp_path):
    database, readings, billing, anomalies = services(tmp_path)
    readings.record("C1", "2026-01", "10")
    readings.record("C1", "2026-02", "20")
    readings.record("C1", "2026-03", "30")
    readings.record("C1", "2026-04", "70", "BURST")
    anomalies.process_result("BURST_REPAIR_CONFIRMATION", {
        "connection_id": "C1", "billing_month": "2026-04", "repair_date": "2026-04-10",
    })
    bill = billing.generate("C1", "2026-04")
    details = json.loads(bill["details"])
    assert bill["water_charge"] == "443.00"
    assert details["billable_consumption"] == "40"
    assert any(row["anomaly_type"] == "BURST_REBATE" for row in anomalies.register("2026-04"))


def test_burst_exactly_three_times_average_gets_no_adjustment(tmp_path):
    _, readings, billing, anomalies = services(tmp_path)
    readings.record("C1", "2026-01", "10")
    readings.record("C1", "2026-02", "20")
    readings.record("C1", "2026-03", "30")
    readings.record("C1", "2026-04", "60", "BURST")
    anomalies.process_result("BURST_REPAIR_CONFIRMATION", {
        "connection_id": "C1", "billing_month": "2026-04", "repair_date": "2026-04-10",
    })
    bill = billing.generate("C1", "2026-04")
    assert not any(row["anomaly_type"] == "BURST_REBATE" for row in anomalies.register("2026-04"))
    assert bill["water_charge"] == "373.00"
