"""SQLite persistence for connections, readings, bills, and anomaly history."""

import json
import os
import sqlite3
from pathlib import Path
from typing import Any


DEFAULT_DB_PATH = Path(__file__).resolve().parents[1] / "data" / "billing.sqlite3"


class Database:
    def __init__(self, path: str | Path | None = None):
        self.path = Path(path or os.environ.get("WATER_BILLING_DB", DEFAULT_DB_PATH))
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.initialize()

    def connect(self) -> sqlite3.Connection:
        connection = sqlite3.connect(str(self.path))
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA foreign_keys = ON")
        return connection

    def initialize(self) -> None:
        with self.connect() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS connections (
                    connection_id TEXT PRIMARY KEY,
                    consumer_name TEXT NOT NULL,
                    address TEXT NOT NULL,
                    category TEXT NOT NULL,
                    meter_id TEXT NOT NULL UNIQUE,
                    pipe_size_mm INTEGER NOT NULL,
                    sewerage_connected INTEGER NOT NULL,
                    borewell INTEGER NOT NULL,
                    rwh_installed INTEGER NOT NULL,
                    flat_count INTEGER NOT NULL,
                    bulk_contract_quantity TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS readings (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    connection_id TEXT NOT NULL REFERENCES connections(connection_id),
                    billing_month TEXT NOT NULL,
                    meter_reading TEXT NOT NULL,
                    consumption TEXT NOT NULL,
                    billed_kilolitres INTEGER,
                    fractional_carry TEXT,
                    remark TEXT NOT NULL,
                    flags TEXT NOT NULL DEFAULT '[]',
                    UNIQUE(connection_id, billing_month)
                );
                CREATE TABLE IF NOT EXISTS bills (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    connection_id TEXT NOT NULL REFERENCES connections(connection_id),
                    billing_month TEXT NOT NULL,
                    consumption TEXT NOT NULL,
                    billed_kilolitres INTEGER NOT NULL,
                    carry_forward TEXT NOT NULL,
                    water_charge TEXT NOT NULL,
                    sewerage_charge TEXT NOT NULL,
                    borewell_charge TEXT NOT NULL,
                    sanitary_cess TEXT NOT NULL,
                    rwh_rebate TEXT NOT NULL,
                    anomaly_penalty TEXT NOT NULL,
                    total TEXT NOT NULL,
                    details TEXT NOT NULL,
                    UNIQUE(connection_id, billing_month)
                );
                CREATE TABLE IF NOT EXISTS anomalies (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    connection_id TEXT NOT NULL REFERENCES connections(connection_id),
                    billing_month TEXT NOT NULL,
                    anomaly_type TEXT NOT NULL,
                    status TEXT NOT NULL,
                    details TEXT NOT NULL
                );
                """
            )

    def rows(self, query: str, params: tuple = ()) -> list[dict[str, Any]]:
        with self.connect() as conn:
            return [dict(row) for row in conn.execute(query, params).fetchall()]

    def one(self, query: str, params: tuple = ()) -> dict[str, Any] | None:
        with self.connect() as conn:
            row = conn.execute(query, params).fetchone()
            return dict(row) if row else None

    def execute(self, query: str, params: tuple = ()) -> int:
        with self.connect() as conn:
            cursor = conn.execute(query, params)
            return cursor.lastrowid or cursor.rowcount

    def add_anomaly(
        self, connection_id: str, month: str, anomaly_type: str, status: str, details: dict
    ) -> None:
        self.execute(
            """INSERT INTO anomalies(connection_id,billing_month,anomaly_type,status,details)
               VALUES(?,?,?,?,?)""",
            (connection_id, month, anomaly_type, status, json.dumps(details, sort_keys=True)),
        )
