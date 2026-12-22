"""Decimal-based water billing calculations and bill generation."""

import json
from decimal import Decimal, ROUND_HALF_UP

from src.database import Database
from src.readings import month_key, previous_month


CENT = Decimal("0.01")
DOMESTIC_MINIMUMS = {15: Decimal("100"), 20: Decimal("200"), 25: Decimal("450"), 40: Decimal("900")}


def money(value: Decimal) -> Decimal:
    return value.quantize(CENT, rounding=ROUND_HALF_UP)


def water_charge(category: str, consumption: Decimal, contract_quantity: Decimal = Decimal("0")) -> Decimal:
    """Apply the confirmed progressive tariff to whole-kL consumption."""
    amount = max(Decimal("0"), Decimal(consumption))
    if category == "DOMESTIC":
        first = min(amount, Decimal("8")) * 7
        second = min(max(amount - 8, 0), Decimal("17")) * 11
        third = min(max(amount - 25, 0), Decimal("25")) * 26
        fourth = max(amount - 50, 0) * 45
        return money(first + second + third + fourth)
    if category == "NON_DOMESTIC":
        return money(min(amount, Decimal("10")) * 50 + max(amount - 10, 0) * 70)
    if category == "INDUSTRIAL":
        return money(amount * 90)
    if category == "BULK":
        return money(min(amount, contract_quantity) * 60 + max(amount - contract_quantity, 0) * 120)
    raise ValueError(f"Unsupported connection category: {category}")


def calculate_bill(
    connection: dict,
    consumption: Decimal,
    door_locked: bool = False,
    anomaly_penalty: Decimal = Decimal("0"),
    burst_threshold: Decimal | None = None,
) -> dict:
    consumption = Decimal(consumption).to_integral_value(rounding="ROUND_DOWN")
    category = connection["category"]
    flats = int(connection.get("flat_count") or 0)
    effective_category = "NON_DOMESTIC" if category == "DOMESTIC" and flats <= 0 else category
    apartment = flats > 0
    if flats > 0:
        units_per_flat = Decimal(consumption) / flats
        per_flat = water_charge(        effective_category, units_per_flat, Decimal(connection["bulk_contract_quantity"]))
        slab_water = money(per_flat * flats)
    else:
        units_per_flat = Decimal(consumption)
        slab_water = water_charge(
            effective_category, units_per_flat, Decimal(connection.get("bulk_contract_quantity") or "0")
        )

    if burst_threshold is not None and consumption > burst_threshold:
        lowest = _lowest_rate(effective_category, connection)
        base_consumption = burst_threshold
        if flats > 0:
            base_water = water_charge(effective_category, base_consumption / flats, Decimal(connection.get("bulk_contract_quantity") or "0")) * flats
        else:
            base_water = water_charge(effective_category, base_consumption, Decimal(connection.get("bulk_contract_quantity") or "0"))
        slab_water = money(base_water + (consumption - burst_threshold) * lowest)

    water = slab_water
    if not door_locked and effective_category in ("DOMESTIC", "NON_DOMESTIC", "INDUSTRIAL"):
        minimum = DOMESTIC_MINIMUMS[int(connection["pipe_size_mm"])]
        if effective_category != "DOMESTIC":
            minimum *= 2
        water = max(water, minimum)
    water = money(water)

    sewerage = money(water * Decimal("0.25")) if connection["sewerage_connected"] else Decimal("0.00")
    borewell = Decimal("0.00")
    if connection["borewell"] and connection["sewerage_connected"]:
        borewell = Decimal("300") if effective_category == "DOMESTIC" else Decimal("1000")
    cess_flats = max(flats, 1)
    cess = Decimal("12") * cess_flats
    rebate = money(water * Decimal("0.05")) if connection["rwh_installed"] else Decimal("0.00")
    penalty = money(Decimal(anomaly_penalty))
    total = money(water + sewerage + borewell + cess - rebate + penalty)
    return {
        "water_charge": water,
        "slab_water_charge": slab_water,
        "sewerage_charge": sewerage,
        "borewell_charge": borewell,
        "sanitary_cess": cess,
        "rwh_rebate": rebate,
        "anomaly_penalty": penalty,
        "total": total,
        "apartment": apartment,
        "effective_category": effective_category,
        "consumption_per_flat": units_per_flat,
    }


def _lowest_rate(category: str, connection: dict) -> Decimal:
    if category == "DOMESTIC":
        return Decimal("7")
    if category == "NON_DOMESTIC":
        return Decimal("50")
    if category == "INDUSTRIAL":
        return Decimal("90")
    return Decimal("60") if Decimal(connection["bulk_contract_quantity"]) > 0 else Decimal("120")


class BillingService:
    def __init__(self, database: Database):
        self.database = database

    def generate(self, connection_id: str, billing_month: str) -> dict:
        month = month_key(billing_month)
        existing = self.database.one(
            "SELECT * FROM bills WHERE connection_id=? AND billing_month=?",
            (connection_id, month),
        )
        if existing:
            raise ValueError("A bill already exists for this connection and month")
        connection = self.database.one(
            "SELECT * FROM connections WHERE connection_id=?", (connection_id,)
        )
        if connection is None:
            raise ValueError(f"Connection not found: {connection_id}")
        reading = self.database.one(
            "SELECT * FROM readings WHERE connection_id=? AND billing_month=?",
            (connection_id, month),
        )
        if reading is None:
            raise ValueError(f"No meter reading exists for {connection_id} in {month}")
        actual = Decimal(reading["consumption"])
        billed_kl = int(reading["billed_kilolitres"] or 0)
        flags = json.loads(reading["flags"])
        remark = reading["remark"]
        start_month = f"{int(month[:4]) - 1:04d}-{month[5:]}"
        penalty = Decimal("0")
        burst_threshold = None
        bill_consumption = Decimal(billed_kl)

        normal_history = self.database.rows(
            """SELECT consumption FROM readings WHERE connection_id=? AND billing_month < ?
               AND billing_month >= ? AND remark='NORMAL' ORDER BY billing_month DESC""",
            (connection_id, month, start_month),
        )
        previous = self.database.rows(
            """SELECT consumption,remark,billing_month FROM readings WHERE connection_id=?
               AND billing_month < ? AND billing_month >= ?
               ORDER BY billing_month DESC""",
            (connection_id, month, start_month),
        )
        prior_issue = self.database.one(
            """SELECT billing_month,remark FROM readings WHERE connection_id=?
               AND remark IN ('REVERSED','TAMPER_SEAL_BROKEN')
               AND billing_month < ? ORDER BY billing_month DESC LIMIT 1""",
            (connection_id, month),
        )
        prior_replacement = self.database.one(
            """SELECT billing_month FROM readings WHERE connection_id=?
               AND remark='METER_REPLACED' AND billing_month < ?
               ORDER BY billing_month DESC LIMIT 1""",
            (connection_id, month),
        )
        active_tamper = bool(
            prior_issue and (not prior_replacement or prior_issue["billing_month"] > prior_replacement["billing_month"])
        )
        normal_values = [Decimal(r["consumption"]) for r in normal_history]
        avg = sum(normal_values, Decimal("0")) / len(normal_values) if normal_values else Decimal("0")
        stuck_baseline = list(normal_values)
        while stuck_baseline and stuck_baseline[0] == 0:
            stuck_baseline.pop(0)
        stuck_average = (
            sum(stuck_baseline, Decimal("0")) / len(stuck_baseline)
            if stuck_baseline else Decimal("0")
        )
        reconciliation = None
        if remark == "NORMAL":
            reconciliation = self._reconcile_door_locked(
                connection, connection_id, month, billed_kl, normal_values
            )
            if reconciliation:
                bill_consumption = Decimal(reconciliation[month])

        if active_tamper and remark != "METER_REPLACED":
            highest = max((Decimal(row["consumption"]) for row in previous), default=Decimal("0"))
            bill_consumption = highest * 2
            self.database.add_anomaly(
                connection_id, month, prior_issue["remark"], "BILLED_AT_DOUBLE_HIGHEST",
                {"highest_previous_consumption": str(highest), "estimated_consumption": str(bill_consumption)},
            )
        elif remark == "DOOR_LOCKED":
            recent_normal = normal_values[:3]
            if len(recent_normal) == 3:
                bill_consumption = sum(recent_normal, Decimal("0")) / 3
            else:
                per_flat_default = Decimal("15")
                bill_consumption = per_flat_default * max(int(connection["flat_count"]), 1)
            streak = 1
            expected_month = month
            for row in previous:
                expected_month = previous_month(expected_month)
                if row["billing_month"] != expected_month or row["remark"] != "DOOR_LOCKED":
                    break
                streak += 1
            if streak >= 3:
                bill_consumption *= Decimal("1.5")
                self.database.add_anomaly(connection_id, month, "DOOR_LOCKED_NOTICE", "NOTICE", {
                    "consecutive_months": streak, "estimated_consumption": str(bill_consumption)
                })
            self.database.add_anomaly(connection_id, month, "DOOR_LOCKED", "ESTIMATED", {
                "estimated_consumption": str(bill_consumption)
            })
        elif remark == "STUCK" or self._is_stuck(month, actual, previous, stuck_average):
            bill_consumption = stuck_average if stuck_average > 0 else Decimal("0")
            self.database.add_anomaly(connection_id, month, "STUCK", "METER_TEST_REQUIRED", {
                "estimated_consumption": str(bill_consumption)
            })
        elif remark in ("REVERSED", "TAMPER_SEAL_BROKEN"):
            highest = max((Decimal(row["consumption"]) for row in previous), default=Decimal("0"))
            bill_consumption = highest * 2
            if remark == "TAMPER_SEAL_BROKEN":
                prior_penalty = self.database.one(
                    """SELECT id FROM anomalies WHERE connection_id=? AND anomaly_type='TAMPER_PENALTY'
                       LIMIT 1""", (connection_id,)
                )
                penalty_waived = self.database.one(
                    """SELECT id FROM anomalies WHERE connection_id=? AND billing_month=?
                       AND anomaly_type='TAMPER_INSPECTION' AND status='WAIVED' LIMIT 1""",
                    (connection_id, month),
                )
                if not prior_penalty and not penalty_waived:
                    penalty = Decimal("5000") if connection["category"] == "DOMESTIC" else Decimal("25000")
                    self.database.add_anomaly(connection_id, month, "TAMPER_PENALTY", "PENDING_INSPECTION", {
                        "penalty": str(penalty)
                    })
            self.database.add_anomaly(connection_id, month, remark, "BILLED_AT_DOUBLE_HIGHEST", {
                "highest_previous_consumption": str(highest), "estimated_consumption": str(bill_consumption)
            })
        elif remark == "BURST" and len(normal_values) > 0:
            avg = sum(normal_values, Decimal("0")) / len(normal_values)
            threshold = avg * 3
            if Decimal(billed_kl) > threshold:
                recent_burst = self.database.one(
                    """SELECT id FROM anomalies WHERE connection_id=? AND anomaly_type='BURST_REBATE'
                       AND billing_month >= ? LIMIT 1""",
                    (connection_id, f"{int(month[:4]) - 1:04d}-{month[5:]}"),
                )
                confirmed = self.database.one(
                    """SELECT id FROM anomalies WHERE connection_id=? AND anomaly_type='BURST_REPAIR'
                       AND billing_month=? AND status='CONFIRMED'""", (connection_id, month)
                )
                if confirmed and not recent_burst:
                    burst_threshold = threshold
                    bill_consumption = actual
                    self.database.add_anomaly(connection_id, month, "BURST_REBATE", "APPLIED", {
                        "threshold": str(threshold), "excess": str(Decimal(billed_kl) - threshold)
                    })
        elif remark == "METER_REPLACED":
            bill_consumption = actual

        whole = int(bill_consumption.to_integral_value(rounding="ROUND_DOWN"))
        carry = Decimal(reading["fractional_carry"] or "0")
        result = calculate_bill(connection, Decimal(whole), remark == "DOOR_LOCKED", penalty, burst_threshold)
        total = result["total"]
        details = {
            **{k: str(v) if isinstance(v, Decimal) else v for k, v in result.items()},
            "remark": remark,
            "actual_consumption": str(actual),
            "billable_consumption": str(bill_consumption),
            "flags": flags,
        }
        self.database.execute(
            """INSERT INTO bills(connection_id,billing_month,consumption,billed_kilolitres,
               carry_forward,water_charge,sewerage_charge,borewell_charge,sanitary_cess,rwh_rebate,
               anomaly_penalty,total,details) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            (connection_id, month, str(bill_consumption), whole, str(carry),
             str(result["water_charge"]), str(result["sewerage_charge"]),
             str(result["borewell_charge"]), str(result["sanitary_cess"]),
             str(result["rwh_rebate"]), str(result["anomaly_penalty"]), str(total),
             json.dumps(details, sort_keys=True)),
        )
        return self.database.one(
            "SELECT * FROM bills WHERE connection_id=? AND billing_month=?", (connection_id, month)
        )

    def _reconcile_door_locked(
        self, connection: dict, connection_id: str, month: str,
        actual_total: int, normal_values: list[Decimal],
    ) -> dict[str, int] | None:
        rows = self.database.rows(
            """SELECT * FROM readings WHERE connection_id=? AND billing_month < ?
               ORDER BY billing_month DESC""",
            (connection_id, month),
        )
        locked = []
        expected_month = month
        for row in rows:
            expected_month = previous_month(expected_month)
            if row["billing_month"] != expected_month or row["remark"] != "DOOR_LOCKED":
                break
            locked.append(row)
        if not locked:
            return None

        locked.reverse()
        estimates = []
        for row in locked:
            bill = self.database.one(
                "SELECT details FROM bills WHERE connection_id=? AND billing_month=?",
                (connection_id, row["billing_month"]),
            )
            if bill:
                estimate = Decimal(json.loads(bill["details"]).get("billable_consumption", "0"))
            else:
                estimate = Decimal("15") * max(int(connection["flat_count"]), 1)
            estimates.append(max(estimate, Decimal("0")))
        current_estimate = (
            sum(normal_values[:3], Decimal("0")) / min(len(normal_values), 3)
            if normal_values else Decimal("15") * max(int(connection["flat_count"]), 1)
        )
        weights = estimates + [max(current_estimate, Decimal("0"))]
        weight_total = sum(weights, Decimal("0"))
        if weight_total == 0:
            weights = [Decimal("1")] * len(weights)
            weight_total = Decimal(len(weights))

        quotas = [Decimal(max(actual_total, 0)) * weight / weight_total for weight in weights]
        allocations = [int(value) for value in quotas]
        remaining = max(actual_total, 0) - sum(allocations)
        order = sorted(
            range(len(quotas)),
            key=lambda index: (-(quotas[index] - allocations[index]), index),
        )
        for index in order[:remaining]:
            allocations[index] += 1
        by_month = {
            row["billing_month"]: allocations[index]
            for index, row in enumerate(locked)
        }
        by_month[month] = allocations[-1]

        for row in locked:
            old_bill = self.database.one(
                "SELECT * FROM bills WHERE connection_id=? AND billing_month=?",
                (connection_id, row["billing_month"]),
            )
            if not old_bill:
                continue
            allocated = Decimal(by_month[row["billing_month"]])
            revised = calculate_bill(connection, allocated, door_locked=True)
            revised_details = {
                **{key: str(value) if isinstance(value, Decimal) else value
                   for key, value in revised.items()},
                "remark": "DOOR_LOCKED",
                "actual_consumption": row["consumption"],
                "billable_consumption": str(allocated),
                "flags": json.loads(row["flags"]),
                "door_locked_reconciled": True,
            }
            penalty = Decimal(old_bill["anomaly_penalty"])
            self.database.execute(
                """UPDATE bills SET consumption=?,billed_kilolitres=?,water_charge=?,
                   sewerage_charge=?,borewell_charge=?,sanitary_cess=?,rwh_rebate=?,total=?,
                   details=? WHERE id=?""",
                (str(allocated), int(allocated), str(revised["water_charge"]),
                 str(revised["sewerage_charge"]), str(revised["borewell_charge"]),
                 str(revised["sanitary_cess"]), str(revised["rwh_rebate"]),
                 str(revised["total"] + penalty), json.dumps(revised_details, sort_keys=True),
                 old_bill["id"]),
            )
        self.database.add_anomaly(
            connection_id, month, "DOOR_LOCKED_RECONCILIATION", "RECONCILED",
            {
                "estimated_months": [row["billing_month"] for row in locked],
                "estimated_total": str(sum(estimates, Decimal("0"))),
                "actual_period_total_kilolitres": actual_total,
                "allocated_by_month": by_month,
            },
        )
        return by_month

    def list(self, search: str = "") -> list[dict]:
        if search:
            return self.database.rows(
                """SELECT bills.*,connections.consumer_name FROM bills JOIN connections USING(connection_id)
                   WHERE bills.connection_id LIKE ? OR connections.consumer_name LIKE ?
                   ORDER BY billing_month DESC""", (f"%{search}%", f"%{search}%")
            )
        return self.database.rows(
            """SELECT bills.*,connections.consumer_name FROM bills JOIN connections USING(connection_id)
               ORDER BY billing_month DESC"""
        )

    def _is_stuck(self, month: str, current: Decimal, previous: list, average: Decimal) -> bool:
        return (
            current == 0 and len(previous) >= 1
            and previous[0]["billing_month"] == previous_month(month)
            and Decimal(previous[0]["consumption"]) == 0 and average > 5
        )
