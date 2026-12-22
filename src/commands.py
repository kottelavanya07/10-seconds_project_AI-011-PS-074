"""Validated JSON command-file processor, independent of the dashboard."""

import json
from pathlib import Path

from src.billing.engine import BillingService
from src.connections.models import Connection
from src.connections.service import ConnectionService
from src.database import Database
from src.anomalies.service import AnomalyService
from src.readings import ReadingService


SUPPORTED_COMMANDS = {
    "ADD_CONNECTION", "UPDATE_CONNECTION", "RECORD_READING", "GENERATE_BILL",
    "METER_TEST_RESULT", "TAMPER_INSPECTION_RESULT", "METER_REPLACEMENT",
    "BURST_REPAIR_CONFIRMATION",
}


class CommandProcessor:
    def __init__(self, database: Database):
        self.database = database
        self.connections = ConnectionService(database)
        self.readings = ReadingService(database)
        self.billing = BillingService(database)
        self.anomalies = AnomalyService(database)

    def process_file(self, path: str | Path) -> dict:
        try:
            document = json.loads(Path(path).read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            raise ValueError(f"Unable to read valid JSON command file: {exc}") from exc
        if not isinstance(document, dict) or not isinstance(document.get("commands"), list):
            raise ValueError("Command file must contain a top-level 'commands' array")
        return self.process(document["commands"])

    def process(self, commands: list) -> dict:
        if not isinstance(commands, list):
            raise ValueError("Commands must be an array")
        results = []
        for index, item in enumerate(commands):
            if not isinstance(item, dict):
                results.append({"index": index, "status": "error", "error": "Command must be an object"})
                continue
            name = item.get("command")
            if name not in SUPPORTED_COMMANDS:
                results.append({"index": index, "status": "error", "error": f"Unsupported command: {name}"})
                continue
            payload = item.get("data", {})
            try:
                if not isinstance(payload, dict):
                    raise ValueError("Command data must be an object")
                output = self._run(name, payload)
                results.append({"index": index, "command": name, "status": "success", "result": output})
            except (ValueError, KeyError, TypeError, ArithmeticError) as exc:
                results.append({"index": index, "command": name, "status": "error", "error": str(exc)})
        return {"results": results, "success_count": sum(r["status"] == "success" for r in results),
                "error_count": sum(r["status"] == "error" for r in results)}

    def _run(self, name: str, data: dict):
        if name == "ADD_CONNECTION":
            return self.connections.add(Connection.from_mapping(data))
        if name == "UPDATE_CONNECTION":
            return self.connections.update(data["connection_id"], data)
        if name == "RECORD_READING":
            return self.readings.record(**data)
        if name == "GENERATE_BILL":
            return self.billing.generate(data["connection_id"], data["billing_month"])
        if name in ("METER_TEST_RESULT", "TAMPER_INSPECTION_RESULT", "BURST_REPAIR_CONFIRMATION"):
            return self.anomalies.process_result(name, data)
        if name == "METER_REPLACEMENT":
            return self._replace_meter(data)
        raise ValueError(f"Unsupported command: {name}")

    def _replace_meter(self, data: dict) -> dict:
        from decimal import Decimal
        old_final = Decimal(str(data["old_final_reading"]))
        previous = Decimal(str(data["previous_reading"]))
        new_initial = Decimal(str(data["new_initial_reading"]))
        current = Decimal(str(data["current_reading"]))
        first = old_final - previous
        second = current - new_initial
        flags = []
        if first < 0:
            first = Decimal("0")
            flags.append("NEGATIVE_OLD_METER_COMPONENT_CLAMPED")
        if second < 0:
            second = Decimal("0")
            flags.append("NEGATIVE_NEW_METER_COMPONENT_CLAMPED")
        consumed = first + second
        return self.readings.record(
            connection_id=data["connection_id"],
            billing_month=data["billing_month"],
            meter_reading=current,
            remark="METER_REPLACED",
            replacement_consumption=consumed,
            flags=flags,
        )
