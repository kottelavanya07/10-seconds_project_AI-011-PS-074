"""Monthly meter reading validation, storage, and fractional carry-forward."""

import json
from datetime import datetime
from decimal import Decimal, InvalidOperation, ROUND_DOWN

from src.database import Database


SUPPORTED_REMARKS = {
    "NORMAL", "STUCK", "DOOR_LOCKED", "REVERSED", "BURST",
    "TAMPER_SEAL_BROKEN", "METER_REPLACED",
}


def month_key(value: str) -> str:
    try:
        parsed = datetime.strptime(value, "%Y-%m")
    except (TypeError, ValueError) as exc:
        raise ValueError("billing_month must use YYYY-MM format") from exc
    return parsed.strftime("%Y-%m")


def previous_month(value: str) -> str:
    year, month = (int(part) for part in month_key(value).split("-"))
    if month == 1:
        return f"{year - 1:04d}-12"
    return f"{year:04d}-{month - 1:02d}"


class ReadingService:
    def __init__(self, database: Database):
        self.database = database

    def record(
        self,
        connection_id: str,
        billing_month: str,
        meter_reading: Decimal | str | int,
        remark: str = "NORMAL",
        correction: bool = False,
        replacement_consumption: Decimal | None = None,
        flags: list[str] | None = None,
    ) -> dict:
        month = month_key(billing_month)
        if not isinstance(remark, str):
            raise ValueError("Meter remark must be a supported string value")
        remark = remark.upper()
        if remark not in SUPPORTED_REMARKS:
            raise ValueError(f"Unsupported meter remark: {remark}")
        if not self.database.one(
            "SELECT connection_id FROM connections WHERE connection_id = ?", (connection_id,)
        ):
            raise ValueError(f"Connection not found: {connection_id}")
        try:
            reading = Decimal(str(meter_reading))
        except InvalidOperation as exc:
            raise ValueError("Meter reading must be a valid number") from exc
        if not reading.is_finite() or reading < 0:
            raise ValueError("Meter reading must be a non-negative finite number")
        existing = self.database.one(
            "SELECT id FROM readings WHERE connection_id=? AND billing_month=?",
            (connection_id, month),
        )
        if existing and not correction:
            raise ValueError("A reading already exists for this connection and month")
        previous = self.database.one(
            """SELECT meter_reading FROM readings WHERE connection_id=? AND billing_month < ?
               ORDER BY billing_month DESC LIMIT 1""",
            (connection_id, month),
        )
        prior_reading = Decimal(previous["meter_reading"]) if previous else Decimal("0")
        if replacement_consumption is not None:
            try:
                consumption = Decimal(str(replacement_consumption))
            except InvalidOperation as exc:
                raise ValueError("Replacement consumption must be a valid number") from exc
        elif remark == "METER_REPLACED":
            consumption = Decimal("0")
        else:
            consumption = reading - prior_reading
        if consumption < 0 and remark not in ("REVERSED", "TAMPER_SEAL_BROKEN"):
            raise ValueError("Meter reading cannot decrease without a replacement or anomaly remark")
        if not consumption.is_finite() or consumption < 0:
            if remark not in ("REVERSED", "TAMPER_SEAL_BROKEN"):
                raise ValueError("Consumption must be a non-negative finite number")
            consumption = Decimal("0")

        carry_row = self.database.one(
            """SELECT fractional_carry FROM readings WHERE connection_id=? AND billing_month < ?
               ORDER BY billing_month DESC LIMIT 1""",
            (connection_id, month),
        )
        carry = Decimal(carry_row["fractional_carry"]) if carry_row else Decimal("0")
        eligible = consumption + carry
        billed = int(eligible.to_integral_value(rounding=ROUND_DOWN))
        next_carry = eligible - Decimal(billed)

        params = (
            connection_id, month, str(reading), str(consumption), billed, str(next_carry),
            remark, json.dumps(flags or []),
        )
        if existing:
            self.database.execute(
                """UPDATE readings SET meter_reading=?,consumption=?,billed_kilolitres=?,
                   fractional_carry=?,remark=?,flags=? WHERE id=?""",
                params[2:] + (existing["id"],),
            )
        else:
            self.database.execute(
                """INSERT INTO readings(connection_id,billing_month,meter_reading,consumption,
                   billed_kilolitres,fractional_carry,remark,flags) VALUES(?,?,?,?,?,?,?,?)""",
                params,
            )
        return self.database.one(
            "SELECT * FROM readings WHERE connection_id=? AND billing_month=?",
            (connection_id, month),
        )

    def history(self, connection_id: str) -> list[dict]:
        return self.database.rows(
            "SELECT * FROM readings WHERE connection_id=? ORDER BY billing_month DESC",
            (connection_id,),
        )
