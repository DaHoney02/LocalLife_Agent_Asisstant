"""Persistence operations for user-approved plans."""
import json
import hashlib
from datetime import datetime, timezone
from uuid import uuid4

from database.database import get_connection


class PlanRepository:
    """Store and retrieve serialized FinalPlan payloads in SQLite."""

    def __init__(self, connection_factory=get_connection):
        self.connection_factory = connection_factory
        self._ensure_table()

    @staticmethod
    def _validate_session_id(session_id: str) -> str:
        """校验会话标识，避免无效会话进入数据库操作。"""

        if not isinstance(session_id, str):
            raise ValueError("会话标识必须为字符串")

        session_id = session_id.strip()

        if not session_id or session_id == "unknown":
            raise ValueError("缺少有效会话标识")

        if len(session_id) > 128:
            raise ValueError("会话标识长度超出限制")

        return session_id

    def _ensure_table(self) -> None:
        """创建计划表，并兼容旧版本数据库结构。"""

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

            # 第一步：先读取当前表结构。
            columns = {
                row["name"]
                for row in connection.execute(
                    "PRAGMA table_info(plans)"
                ).fetchall()
            }

            # 第二步：先补齐旧表缺失字段。
            migrations = {
                "content_hash": "TEXT",
                "root_plan_id": "TEXT",
                "parent_plan_id": "TEXT",
                "version": "INTEGER NOT NULL DEFAULT 1",
                "is_current": "INTEGER NOT NULL DEFAULT 1",
                "edit_reason": "TEXT",
            }

            for name, definition in migrations.items():
                if name not in columns:
                    connection.execute(
                        f"ALTER TABLE plans ADD COLUMN {name} {definition}"
                    )

            # 第三步：字段存在后，再回填根计划 ID。
            connection.execute("""
                UPDATE plans
                SET root_plan_id = plan_id
                WHERE root_plan_id IS NULL
            """)

            # 第四步：检查版本数据是否满足唯一性要求。
            duplicate_versions = connection.execute("""
                SELECT session_id, root_plan_id, version, COUNT(*) AS total
                FROM plans
                GROUP BY session_id, root_plan_id, version
                HAVING COUNT(*) > 1
                LIMIT 1
            """).fetchone()

            if duplicate_versions:
                raise RuntimeError(
                    "计划数据库存在重复版本记录，请先修复历史数据"
                )

            duplicate_current = connection.execute("""
                SELECT session_id, root_plan_id, COUNT(*) AS total
                FROM plans
                WHERE is_current = 1
                GROUP BY session_id, root_plan_id
                HAVING COUNT(*) > 1
                LIMIT 1
            """).fetchone()

            if duplicate_current:
                raise RuntimeError(
                    "计划数据库存在多个当前版本，请先修复历史数据"
                )

            # 第五步：建立数据库层面的唯一性约束。
            connection.execute("""
                CREATE UNIQUE INDEX IF NOT EXISTS
                idx_plans_root_version
                ON plans(session_id, root_plan_id, version)
            """)

            connection.execute("""
                CREATE UNIQUE INDEX IF NOT EXISTS
                idx_plans_single_current
                ON plans(session_id, root_plan_id)
                WHERE is_current = 1
            """)

            # 第六步：建立历史查询索引。
            connection.execute("""
                CREATE INDEX IF NOT EXISTS
                idx_plans_session_created
                ON plans(session_id, created_at DESC)
            """)

    def save(
            self,
            plan: dict,
            session_id: str,
            *,
            confirmed: bool = False,
            parent_plan_id: str | None = None,
            edit_reason: str | None = None,
    ) -> str:
        """保存用户确认的计划，保证版本一致和重复请求幂等。"""

        if not confirmed:
            raise PermissionError("必须经过用户确认后才能保存计划")

        if not plan:
            raise ValueError("没有可保存的计划")

        validation = plan.get("validation") or {}
        if not validation.get("is_valid"):
            raise ValueError("计划未通过校验，不能保存")

        session_id = self._validate_session_id(session_id)
        plan_id = str(uuid4())
        created_at = datetime.now(timezone.utc).isoformat()

        with self.connection_factory() as connection:
            # 先取得 SQLite 写锁，避免并发确认造成版本竞争。
            connection.execute("BEGIN IMMEDIATE")

            parent = None
            root_plan_id = plan_id
            version = 1

            # 1. 读取父版本，先计算本次请求对应的版本号。
            if parent_plan_id:
                parent = connection.execute(
                    """
                    SELECT plan_id, session_id, root_plan_id,
                           version, is_current
                    FROM plans
                    WHERE plan_id = ?
                    """,
                    (parent_plan_id,),
                ).fetchone()

                if not parent or parent["session_id"] != session_id:
                    raise PermissionError("父版本不存在或不属于当前会话")

                root_plan_id = parent["root_plan_id"] or parent["plan_id"]
                version = parent["version"] + 1

            # 2. 生成包含数据库版本号的最终持久化内容。
            payload_data = {
                **plan,
                "plan_version": version,
            }

            payload = json.dumps(
                payload_data,
                ensure_ascii=False,
                separators=(",", ":"),
                sort_keys=True,
            )

            content_hash = hashlib.sha256(
                payload.encode("utf-8")
            ).hexdigest()

            # 3. 幂等检查必须在父版本 is_current 检查之前。
            #    已经成功保存的相同子版本，重试时直接返回原 plan_id。
            existing = connection.execute(
                """
                SELECT plan_id
                FROM plans
                WHERE session_id = ?
                  AND content_hash = ?
                  AND parent_plan_id IS ?
                """,
                (session_id, content_hash, parent_plan_id),
            ).fetchone()

            if existing:
                return existing["plan_id"]

            # 4. 幂等检查未命中，说明这是一个新保存请求。
            #    此时才检查父版本是否仍然是当前版本。
            if parent and not parent["is_current"]:
                raise ValueError(
                    "父版本已过期，请基于最新计划重新编辑"
                )

            # 5. 将旧版本设为非当前版本。
            if parent:
                cursor = connection.execute(
                    """
                    UPDATE plans
                    SET is_current = 0
                    WHERE session_id = ?
                      AND root_plan_id = ?
                      AND is_current = 1
                    """,
                    (session_id, root_plan_id),
                )

                if cursor.rowcount != 1:
                    raise ValueError(
                        "计划版本已发生变化，请重新加载最新版本"
                    )

            # 6. 插入新版本。
            connection.execute(
                """
                INSERT INTO plans (
                    plan_id,
                    session_id,
                    summary,
                    status,
                    created_at,
                    plan_json,
                    content_hash,
                    root_plan_id,
                    parent_plan_id,
                    version,
                    is_current,
                    edit_reason
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 1, ?)
                """,
                (
                    plan_id,
                    session_id,
                    payload_data.get("summary", "生活计划"),
                    "confirmed",
                    created_at,
                    payload,
                    content_hash,
                    root_plan_id,
                    parent_plan_id,
                    version,
                    edit_reason,
                ),
            )

        return plan_id

    def get_version(
            self,
            plan_id: str,
            session_id: str,
    ) -> int | None:
        """获取指定会话下计划的数据库版本号。"""

        session_id = self._validate_session_id(session_id)

        if not isinstance(plan_id, str) or not plan_id.strip():
            raise ValueError("计划 ID 无效")

        with self.connection_factory() as connection:
            row = connection.execute(
                """
                SELECT version
                FROM plans
                WHERE plan_id = ?
                  AND session_id = ?
                """,
                (plan_id, session_id),
            ).fetchone()

        return row["version"] if row else None

    def list_for_session(
            self,
            session_id: str,
            limit: int = 20,
    ) -> list[dict]:
        """查询指定会话下的计划历史。"""

        session_id = self._validate_session_id(session_id)

        if not isinstance(limit, int) or isinstance(limit, bool):
            raise ValueError("查询数量必须为整数")

        limit = max(1, min(limit, 100))

        with self.connection_factory() as connection:
            rows = connection.execute(
                """
                SELECT
                    plan_id,
                    summary,
                    status,
                    created_at,
                    plan_json,
                    version,
                    is_current,
                    parent_plan_id
                FROM plans
                WHERE session_id = ?
                ORDER BY created_at DESC
                LIMIT ?
                """,
                (session_id, limit),
            ).fetchall()

        return [
            {
                "plan_id": row["plan_id"],
                "summary": row["summary"],
                "status": row["status"],
                "created_at": row["created_at"],
                "version": row["version"],
                "is_current": bool(row["is_current"]),
                "parent_plan_id": row["parent_plan_id"],
                "plan": json.loads(row["plan_json"]),
            }
            for row in rows
        ]
