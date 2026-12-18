"""Persistence operations for user-approved plans."""
import json
import sqlite3
from datetime import datetime, timezone
from uuid import uuid4

from database.database import get_connection


class PlanRepository:
    """Store and retrieve serialized FinalPlan payloads in SQLite."""

    def __init__(self, connection_factory=get_connection):
        self.connection_factory = connection_factory
        self._ensure_table()

    def _ensure_table(self) -> None:
        with self.connection_factory() as connection:
            connection.execute("""
                CREATE TABLE IF NOT EXISTS plans (
                    plan_id TEXT PRIMARY KEY,
                    session_id TEXT NOT NULL,
                    summary TEXT NOT NULL,
                    status TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    plan_json TEXT NOT NULL
                )
            """)
            connection.execute(
                "CREATE INDEX IF NOT EXISTS idx_plans_session_created "
                "ON plans(session_id, created_at DESC)"
            )

    def save(self, plan: dict, session_id: str) -> str:
        if not plan:
            raise ValueError("没有可保存的计划")
        plan_id = str(uuid4())
        created_at = datetime.now(timezone.utc).isoformat()
        payload = json.dumps(plan, ensure_ascii=False, separators=(",", ":"))
        with self.connection_factory() as connection:
            connection.execute(
                "INSERT INTO plans(plan_id, session_id, summary, status, created_at, plan_json) "
                "VALUES (?, ?, ?, ?, ?, ?)",
                (plan_id, session_id, plan.get("summary", "生活计划"),
                 "confirmed", created_at, payload),
            )
        return plan_id

    def list_for_session(self, session_id: str, limit: int = 20) -> list[dict]:
        with self.connection_factory() as connection:
            rows = connection.execute(
                "SELECT plan_id, summary, status, created_at, plan_json "
                "FROM plans WHERE session_id = ? "
                "ORDER BY created_at DESC LIMIT ?",
                (session_id, max(1, min(limit, 100))),
            ).fetchall()
        return [
            {"plan_id": row["plan_id"], "summary": row["summary"],
             "status": row["status"], "created_at": row["created_at"],
             "plan": json.loads(row["plan_json"])}
            for row in rows
        ]
