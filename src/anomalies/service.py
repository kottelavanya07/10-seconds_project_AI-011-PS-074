"""Meter anomaly events, confirmation workflows, and monthly register."""

import json
from decimal import Decimal

from src.database import Database
from src.readings import month_key


class AnomalyService:
    def __init__(self, database: Database):
        self.database = database

    def register(self, month: str = "") -> list[dict]:
        if month:
            return self.database.rows(
                "SELECT * FROM anomalies WHERE billing_month=? ORDER BY id DESC", (month,)
            )
        return self.database.rows("SELECT * FROM anomalies ORDER BY billing_month DESC,id DESC")

    def resolve(self, connection_id: str, month: str, anomaly_type: str, status: str, details: dict) -> dict:
        month = month_key(month)
        if not self.database.one(
            "SELECT connection_id FROM connections WHERE connection_id=?", (connection_id,)
        ):
            raise ValueError(f"Connection not found: {connection_id}")
        self.database.add_anomaly(connection_id, month, anomaly_type, status, details)
        return self.database.rows(
            """SELECT * FROM anomalies WHERE connection_id=? AND billing_month=?
               ORDER BY id DESC LIMIT 1""", (connection_id, month)
        )[0]

    def process_result(self, command: str, payload: dict) -> dict:
        connection_id = payload["connection_id"]
        month = month_key(payload["billing_month"])
        if command == "METER_TEST_RESULT":
            result = str(payload["result"]).upper()
            if result not in ("STUCK", "OK"):
                raise ValueError("METER_TEST_RESULT result must be STUCK or OK")
            event = "STUCK_CONFIRMED" if result == "STUCK" else "METER_TEST_OK"
            status = "RE-BILLED" if result == "STUCK" else "CLOSED"
            details = {"result": result, "affected_months": payload.get("affected_months", [])}
            if not isinstance(details["affected_months"], list):
                raise ValueError("affected_months must be an array")
            details["affected_months"] = [month_key(value) for value in details["affected_months"]]
            record = self.resolve(connection_id, month, event, status, details)
            if result == "STUCK":
                from src.billing.engine import calculate_bill

                for affected in details["affected_months"]:
                    month_reading = self.database.one(
                        "SELECT * FROM readings WHERE connection_id=? AND billing_month=?",
                        (connection_id, affected),
                    )
                    bill = self.database.one(
                        "SELECT * FROM bills WHERE connection_id=? AND billing_month=?",
                        (connection_id, affected),
                    )
                    if month_reading and bill:
                        year, period = (int(part) for part in affected.split("-"))
                        start_month = f"{year - 1:04d}-{period:02d}"
                        normal = self.database.rows(
                            """SELECT consumption FROM readings WHERE connection_id=?
                               AND billing_month < ? AND billing_month >= ?
                               AND remark='NORMAL' ORDER BY billing_month DESC""",
                            (connection_id, affected, start_month),
                        )
                        average = (
                            sum((Decimal(row["consumption"]) for row in normal), Decimal("0"))
                            / len(normal) if normal else Decimal("0")
                        )
                        connection = self.database.one(
                            "SELECT * FROM connections WHERE connection_id=?", (connection_id,)
                        )
                        rebilled = calculate_bill(connection, average)
                        snapshot = {
                            **{key: str(value) if isinstance(value, Decimal) else value
                               for key, value in rebilled.items()},
                            "remark": month_reading["remark"],
                            "actual_consumption": month_reading["consumption"],
                            "billable_consumption": str(average),
                            "flags": json.loads(month_reading["flags"]),
                            "rebilled_after_stuck_confirmation": True,
                        }
                        penalty = Decimal(bill["anomaly_penalty"])
                        total = rebilled["total"] + penalty
                        self.database.execute(
                            """UPDATE bills SET consumption=?,billed_kilolitres=?,water_charge=?,
                               sewerage_charge=?,borewell_charge=?,sanitary_cess=?,rwh_rebate=?,
                               total=?,details=? WHERE connection_id=? AND billing_month=?""",
                            (str(average), int(average), str(rebilled["water_charge"]),
                             str(rebilled["sewerage_charge"]), str(rebilled["borewell_charge"]),
                             str(rebilled["sanitary_cess"]), str(rebilled["rwh_rebate"]),
                             str(total), json.dumps(snapshot, sort_keys=True), connection_id, affected),
                        )
            return record
        if command == "TAMPER_INSPECTION_RESULT":
            result = str(payload["result"]).upper()
            if result not in ("TAMPER_CONFIRMED", "NO_TAMPER"):
                raise ValueError("TAMPER_INSPECTION_RESULT result must be TAMPER_CONFIRMED or NO_TAMPER")
            status = "CONFIRMED" if result == "TAMPER_CONFIRMED" else "WAIVED"
            if result == "NO_TAMPER":
                bill = self.database.one(
                    "SELECT * FROM bills WHERE connection_id=? AND billing_month=?", (connection_id, month)
                )
                if bill:
                    old_penalty = Decimal(bill["anomaly_penalty"])
                    total = max(Decimal("0"), Decimal(bill["total"]) - old_penalty)
                    snapshot = json.loads(bill["details"])
                    snapshot["anomaly_penalty"] = "0.00"
                    snapshot["tamper_penalty_waived"] = True
                    self.database.execute(
                        "UPDATE bills SET anomaly_penalty='0.00',total=?,details=? WHERE id=?",
                        (f"{total:.2f}", json.dumps(snapshot, sort_keys=True), bill["id"]),
                    )
                self.database.execute(
                    """UPDATE anomalies SET status='WAIVED' WHERE connection_id=?
                       AND billing_month=? AND anomaly_type='TAMPER_PENALTY'""",
                    (connection_id, month),
                )
            return self.resolve(connection_id, month, "TAMPER_INSPECTION", status, {"result": result})
        if command == "BURST_REPAIR_CONFIRMATION":
            repaired = str(payload["repair_date"])
            from datetime import date
            repair_date = date.fromisoformat(repaired)
            reading_month = date(int(month[:4]), int(month[5:]), 1)
            if (repair_date - reading_month).days > 15 or repair_date < reading_month:
                raise ValueError("Burst repair must be confirmed within 15 days of the billing month")
            return self.resolve(
                connection_id, month, "BURST_REPAIR", "CONFIRMED", {"repair_date": repaired}
            )
        raise ValueError(f"Unsupported anomaly result command: {command}")
