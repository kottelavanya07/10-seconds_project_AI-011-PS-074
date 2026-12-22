"""Connection domain models and validation."""

from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from enum import Enum


class ConnectionCategory(str, Enum):
    DOMESTIC = "DOMESTIC"
    NON_DOMESTIC = "NON_DOMESTIC"
    INDUSTRIAL = "INDUSTRIAL"
    BULK = "BULK"


@dataclass(frozen=True)
class Connection:
    connection_id: str
    consumer_name: str
    address: str
    category: ConnectionCategory
    meter_id: str
    pipe_size_mm: int
    sewerage_connected: bool = False
    borewell: bool = False
    rwh_installed: bool = False
    flat_count: int = 0
    bulk_contract_quantity: Decimal = Decimal("0")

    def __post_init__(self) -> None:
        for field_name in ("connection_id", "consumer_name", "address", "meter_id"):
            value = getattr(self, field_name)
            if not isinstance(value, str) or not value.strip():
                raise ValueError(f"{field_name.replace('_', ' ').capitalize()} is required")
        try:
            category = ConnectionCategory(self.category)
        except ValueError as exc:
            raise ValueError(f"Invalid connection category: {self.category}") from exc
        object.__setattr__(self, "category", category)
        if self.pipe_size_mm not in (15, 20, 25, 40):
            raise ValueError("Pipe size must be 15, 20, 25, or 40 mm")
        if self.flat_count < 0:
            raise ValueError("Flat count cannot be negative")
        try:
            quantity = Decimal(str(self.bulk_contract_quantity))
        except (InvalidOperation, ValueError, TypeError) as exc:
            raise ValueError("Bulk contract quantity must be a non-negative number") from exc
        if not quantity.is_finite() or quantity < 0:
            raise ValueError("Bulk contract quantity must be a non-negative number")
        object.__setattr__(self, "bulk_contract_quantity", quantity)

    @classmethod
    def from_mapping(cls, values: dict) -> "Connection":
        try:
            contract_quantity = Decimal(str(values.get("bulk_contract_quantity", "0")))
        except (InvalidOperation, ValueError, TypeError) as exc:
            raise ValueError("Bulk contract quantity must be a non-negative number") from exc
        fields = {
            "connection_id": values.get("connection_id"),
            "consumer_name": values.get("consumer_name"),
            "address": values.get("address"),
            "category": values.get("category"),
            "meter_id": values.get("meter_id"),
            "pipe_size_mm": int(values.get("pipe_size_mm", 15)),
            "sewerage_connected": _as_bool(values.get("sewerage_connected", False)),
            "borewell": _as_bool(values.get("borewell", False)),
            "rwh_installed": _as_bool(values.get("rwh_installed", False)),
            "flat_count": int(values.get("flat_count", 0)),
            "bulk_contract_quantity": contract_quantity,
        }
        return cls(**fields)


def _as_bool(value: object) -> bool:
    if isinstance(value, bool):
        return value
    if isinstance(value, str):
        if value.strip().lower() in ("true", "1", "yes"):
            return True
        if value.strip().lower() in ("false", "0", "no", ""):
            return False
    if value in (0, 1):
        return bool(value)
    raise ValueError(f"Expected a boolean value, got {value!r}")
