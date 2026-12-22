from src.commands import CommandProcessor
from src.database import Database


def test_commands_continue_after_error(tmp_path):
    processor = CommandProcessor(Database(tmp_path / "commands.sqlite3"))
    result = processor.process([
        {"command": "UNSUPPORTED", "data": {}},
        {"command": "ADD_CONNECTION", "data": {
            "connection_id": "C1", "consumer_name": "Name", "address": "Address",
            "category": "DOMESTIC", "meter_id": "M1",
        }},
    ])
    assert result["success_count"] == 1
    assert result["error_count"] == 1
