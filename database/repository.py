"""Persistence operations for user-approved plans."""
import json
import hashlib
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
                    plan_json TEXT NOT NULL,
                    content_hash TEXT,
                    root_plan_id TEXT,
                    parent_plan_id TEXT,
                    version INTEGER NOT NULL DEFAULT 1,
                    is_current INTEGER NOT NULL DEFAULT 1,
                    edit_reason TEXT
                )
            """)
            connection.execute(
                "CREATE INDEX IF NOT EXISTS idx_plans_session_created "
                "ON plans(session_id, created_at DESC)"
            )
            # Migrate databases created by the first repository version.
            columns = {row[1] for row in connection.execute("PRAGMA table_info(plans)")}
            if "content_hash" not in columns:
                connection.execute("ALTER TABLE plans ADD COLUMN content_hash TEXT")
            for name, definition in (
                ("root_plan_id", "TEXT"), ("parent_plan_id", "TEXT"),
                ("version", "INTEGER NOT NULL DEFAULT 1"),
                ("is_current", "INTEGER NOT NULL DEFAULT 1"), ("edit_reason", "TEXT"),
            ):
                if name not in columns:
                    connection.execute(f"ALTER TABLE plans ADD COLUMN {name} {definition}")

    def save(self, plan: dict, session_id: str, *, confirmed: bool = False,
             parent_plan_id: str | None = None, edit_reason: str | None = None) -> str:
        if not confirmed:
            raise PermissionError("必须经过用户确认后才能保存计划")
        if not plan:
            raise ValueError("没有可保存的计划")
        validation = plan.get("validation") or {}
        if not validation.get("is_valid"):
            raise ValueError("计划未通过校验，不能保存")
        if not session_id or session_id == "unknown":
            raise ValueError("缺少有效会话标识，不能保存计划")
        plan_id = str(uuid4())
        created_at = datetime.now(timezone.utc).isoformat()
        payload = json.dumps(plan, ensure_ascii=False, separators=(",", ":"))
        content_hash = hashlib.sha256(payload.encode("utf-8")).hexdigest()
        with self.connection_factory() as connection:
            existing = connection.execute(
                "SELECT plan_id FROM plans WHERE session_id = ? AND content_hash = ?",
                (session_id, content_hash),
            ).fetchone()
            if existing:
                return existing["plan_id"]
            parent = None
            root_plan_id = plan_id
            version = 1
            if parent_plan_id:
                parent = connection.execute(
                    "SELECT plan_id, session_id, root_plan_id, version FROM plans WHERE plan_id = ?",
                    (parent_plan_id,),
                ).fetchone()
                if not parent or parent["session_id"] != session_id:
                    raise PermissionError("父版本不存在或不属于当前会话")
                root_plan_id = parent["root_plan_id"] or parent["plan_id"]
                version = parent["version"] + 1
                connection.execute(
                    "UPDATE plans SET is_current = 0 WHERE session_id = ? AND root_plan_id = ?",
                    (session_id, root_plan_id),
                )
            connection.execute(
                "INSERT INTO plans(plan_id, session_id, summary, status, created_at, plan_json, content_hash, root_plan_id, parent_plan_id, version, is_current, edit_reason) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 1, ?)",
                (plan_id, session_id, plan.get("summary", "生活计划"),
                 "confirmed", created_at, payload, content_hash, root_plan_id,
                 parent_plan_id, version, edit_reason),
            )
        return plan_id

    def list_for_session(self, session_id: str, limit: int = 20) -> list[dict]:
        with self.connection_factory() as connection:
            rows = connection.execute(
                "SELECT plan_id, summary, status, created_at, plan_json, version, is_current, parent_plan_id "
                "FROM plans WHERE session_id = ? "
                "ORDER BY created_at DESC LIMIT ?",
                (session_id, max(1, min(limit, 100))),
            ).fetchall()
        return [
            {"plan_id": row["plan_id"], "summary": row["summary"],
             "status": row["status"], "created_at": row["created_at"],
             "version": row["version"], "is_current": bool(row["is_current"]),
             "parent_plan_id": row["parent_plan_id"], "plan": json.loads(row["plan_json"])}
            for row in rows
        ]
