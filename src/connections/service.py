"""Connection management operations."""

import sqlite3

from src.database import Database
from src.connections.models import Connection


class ConnectionService:
    def __init__(self, database: Database):
        self.database = database

    def add(self, connection: Connection) -> dict:
        try:
            self.database.execute(
                """INSERT INTO connections VALUES(?,?,?,?,?,?,?,?,?,?,?)""",
                self._values(connection),
            )
        except sqlite3.IntegrityError as exc:
            if "UNIQUE constraint failed" in str(exc):
                raise ValueError("Connection ID or meter ID already exists") from exc
            raise
        return self.get(connection.connection_id)

    def get(self, connection_id: str) -> dict:
        row = self.database.one(
            "SELECT * FROM connections WHERE connection_id = ?", (connection_id,)
        )
        if row is None:
            raise ValueError(f"Connection not found: {connection_id}")
        return row

    def list(self, search: str = "", category: str = "") -> list[dict]:
        query = "SELECT * FROM connections WHERE 1=1"
        params: list[str] = []
        if search:
            pattern = f"%{search}%"
            query += " AND (connection_id LIKE ? OR consumer_name LIKE ? OR meter_id LIKE ?)"
            params.extend((pattern, pattern, pattern))
        if category:
            query += " AND category = ?"
            params.append(category.upper())
        return self.database.rows(query + " ORDER BY connection_id", tuple(params))

    def update(self, connection_id: str, changes: dict) -> dict:
        current = self.get(connection_id)
        current.update(changes)
        current["connection_id"] = connection_id
        connection = Connection.from_mapping(current)
        try:
            self.database.execute(
                """UPDATE connections SET consumer_name=?,address=?,category=?,meter_id=?,
                   pipe_size_mm=?,sewerage_connected=?,borewell=?,rwh_installed=?,flat_count=?,
                   bulk_contract_quantity=? WHERE connection_id=?""",
                self._values(connection)[1:] + (connection_id,),
            )
        except sqlite3.IntegrityError as exc:
            if "UNIQUE constraint failed" in str(exc):
                raise ValueError("Meter ID already belongs to another connection") from exc
            raise
        return self.get(connection_id)

    @staticmethod
    def _values(connection: Connection) -> tuple:
        return (
            connection.connection_id,
            connection.consumer_name,
            connection.address,
            connection.category.value,
            connection.meter_id,
            connection.pipe_size_mm,
            int(connection.sewerage_connected),
            int(connection.borewell),
            int(connection.rwh_installed),
            connection.flat_count,
            str(connection.bulk_contract_quantity),
        )
