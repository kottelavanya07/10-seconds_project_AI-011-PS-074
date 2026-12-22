import pytest

from src.billing.engine import BillingService
from src.connections.models import Connection
from src.connections.service import ConnectionService
from src.database import Database
from src.readings import ReadingService


def setup_services(tmp_path):
    db = Database(tmp_path / "test.sqlite3")
    connections = ConnectionService(db)
    connections.add(Connection("C1", "Test Consumer", "Address", "DOMESTIC", "M1", 15, flat_count=1))
    return db, connections, ReadingService(db)


def test_fractional_consumption_carry_forward(tmp_path):
    _, _, readings = setup_services(tmp_path)
    first = readings.record("C1", "2026-01", "8.6")
    second = readings.record("C1", "2026-02", "16.1")
    assert first["consumption"] == "8.6"
    assert first["billed_kilolitres"] == 8
    assert first["fractional_carry"] == "0.6"
    assert second["consumption"] == "7.5"
    assert second["billed_kilolitres"] == 8
    assert second["fractional_carry"] == "0.1"


def test_duplicate_reading_requires_authorized_correction(tmp_path):
    _, _, readings = setup_services(tmp_path)
    readings.record("C1", "2026-01", "8")
    with pytest.raises(ValueError, match="already exists"):
        readings.record("C1", "2026-01", "9")
    corrected = readings.record("C1", "2026-01", "9", correction=True)
    assert corrected["consumption"] == "9"


def test_invalid_reading_and_month_are_rejected(tmp_path):
    _, _, readings = setup_services(tmp_path)
    with pytest.raises(ValueError, match="YYYY-MM"):
        readings.record("C1", "January", "1")
    with pytest.raises(ValueError, match="non-negative"):
        readings.record("C1", "2026-01", "-1")


def test_persistence_and_bill_generation(tmp_path):
    db, _, readings = setup_services(tmp_path)
    readings.record("C1", "2026-01", "8")
    bill = BillingService(db).generate("C1", "2026-01")
    assert bill["water_charge"] == "100.00"
    assert Database(tmp_path / "test.sqlite3").one(
        "SELECT id FROM bills WHERE connection_id='C1' AND billing_month='2026-01'"
    )
    with pytest.raises(ValueError, match="already exists"):
        BillingService(db).generate("C1", "2026-01")
