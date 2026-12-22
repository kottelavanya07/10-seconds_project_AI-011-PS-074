from decimal import Decimal

import pytest

from src.billing.engine import calculate_bill, water_charge
from src.connections.models import Connection


@pytest.mark.parametrize(
    ("category", "consumption", "expected"),
    [
        ("DOMESTIC", "8", "56.00"),
        ("DOMESTIC", "9", "67.00"),
        ("DOMESTIC", "26", "269.00"),
        ("DOMESTIC", "51", "938.00"),
        ("NON_DOMESTIC", "10", "500.00"),
        ("NON_DOMESTIC", "11", "570.00"),
        ("INDUSTRIAL", "2", "180.00"),
        ("BULK", "12", "840.00"),
    ],
)
def test_progressive_tariffs(category, consumption, expected):
    contract = Decimal("10") if category == "BULK" else Decimal("0")
    assert water_charge(category, Decimal(consumption), contract) == Decimal(expected)


def connection(**changes):
    base = {
        "connection_id": "C1", "consumer_name": "Test", "address": "Street",
        "category": "DOMESTIC", "meter_id": "M1", "pipe_size_mm": 15,
        "sewerage_connected": False, "borewell": False, "rwh_installed": False,
        "flat_count": 1, "bulk_contract_quantity": "0",
    }
    base.update(changes)
    return base


def test_minimum_and_door_locked_exemption():
    assert calculate_bill(connection(), Decimal("3"))["water_charge"] == Decimal("100.00")
    assert calculate_bill(connection(), Decimal("3"), door_locked=True)["water_charge"] == Decimal("21.00")


@pytest.mark.parametrize(
    ("category", "pipe_size", "expected"),
    [
        ("DOMESTIC", 15, "100"), ("DOMESTIC", 20, "200"),
        ("DOMESTIC", 25, "450"), ("DOMESTIC", 40, "900"),
        ("NON_DOMESTIC", 15, "200"), ("NON_DOMESTIC", 20, "400"),
        ("NON_DOMESTIC", 25, "900"), ("NON_DOMESTIC", 40, "1800"),
        ("INDUSTRIAL", 15, "200"), ("INDUSTRIAL", 20, "400"),
        ("INDUSTRIAL", 25, "900"), ("INDUSTRIAL", 40, "1800"),
    ],
)
def test_minimum_by_category_and_pipe_size(category, pipe_size, expected):
    result = calculate_bill(connection(category=category, pipe_size_mm=pipe_size), Decimal("0"))
    assert result["water_charge"] == Decimal(expected)


def test_apartment_tariff_is_calculated_per_flat_and_cess_is_per_flat():
    result = calculate_bill(connection(flat_count=2), Decimal("18"))
    assert result["water_charge"] == Decimal("134.00")
    assert result["sanitary_cess"] == Decimal("24")


def test_one_flat_apartment():
    result = calculate_bill(connection(flat_count=1), Decimal("8"))
    assert result["water_charge"] == Decimal("100.00")


def test_domestic_connection_without_apartment_flats_uses_non_domestic():
    result = calculate_bill(connection(flat_count=0), Decimal("3"))
    assert result["effective_category"] == "NON_DOMESTIC"
    assert result["water_charge"] == Decimal("200.00")


def test_additional_charges_use_confirmed_bases():
    result = calculate_bill(connection(sewerage_connected=True, borewell=True, rwh_installed=True), Decimal("3"))
    assert result["water_charge"] == Decimal("100.00")
    assert result["sewerage_charge"] == Decimal("25.00")
    assert result["borewell_charge"] == Decimal("300")
    assert result["rwh_rebate"] == Decimal("5.00")
    assert result["total"] == Decimal("432.00")


def test_non_domestic_borewell_charge_and_one_flat_minimum_cess():
    result = calculate_bill(
        connection(category="NON_DOMESTIC", flat_count=0, sewerage_connected=True, borewell=True),
        Decimal("0"),
    )
    assert result["borewell_charge"] == Decimal("1000")
    assert result["sanitary_cess"] == Decimal("12")


def test_bulk_contract_and_minimum_not_applied():
    result = calculate_bill(connection(category="BULK", bulk_contract_quantity="10", flat_count=0), Decimal("12"))
    assert result["water_charge"] == Decimal("840.00")



def test_connection_validates_category_and_values():
    with pytest.raises(ValueError, match="Invalid connection category"):
        Connection.from_mapping({**connection(), "category": "UNKNOWN"})
    with pytest.raises(ValueError, match="Pipe size"):
        Connection.from_mapping({**connection(), "pipe_size_mm": 32})
