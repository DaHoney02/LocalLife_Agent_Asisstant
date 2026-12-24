"""Small SQLite connection helper; SQLite creates the database on first use."""
import os
import sqlite3
from pathlib import Path


def get_connection() -> sqlite3.Connection:
    db_path = Path(os.getenv("LOCALLIFE_DB_PATH", str(Path(__file__).resolve().with_name("locallife.db"))))
    db_path.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(db_path, timeout=10)
    connection.row_factory = sqlite3.Row
    return connection
