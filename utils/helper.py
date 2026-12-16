from datetime import datetime, timezone, timedelta
from uuid import uuid4
import csv
import os


def get_thread_id() -> str:
    """生成独立的会话 ID。"""
    return uuid4().hex

def get_current_local_datetime():
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S %Z")


def save_chat_history(app, config):
    """
    保存当前 Graph 对话消息。
    """

    state = app.get_state(config)
    messages = state.values.get("messages", [])

    thread_id = config["configurable"]["thread_id"]

    folder_path = os.path.join(
        os.getcwd(),
        "history"
    )

    os.makedirs(
        folder_path,
        exist_ok=True
    )

    file_path = os.path.join(
        folder_path,
        f"{thread_id}.csv"
    )

    with open(
        file_path,
        "w",
        newline="",
        encoding="utf-8-sig"
    ) as csvfile:

        writer = csv.writer(csvfile)

        writer.writerow(["role", "content"])

        for message in messages:
            writer.writerow([
                getattr(message, "type", "unknown"),
                str(getattr(message, "content", ""))
            ])

    return file_path










