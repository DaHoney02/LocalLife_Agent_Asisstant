from datetime import datetime, timezone, timedelta
import csv
import os
from uuid import uuid4


def get_thread_id() -> str:
    """生成独立的会话 ID。"""
    return uuid4().hex

def get_current_local_datetime():
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S %Z")

def get_thread_id():
    print('step1')
    return get_current_local_datetime().replace("-", "_").replace(":", "")

def save_chat_history(app, config):
    """保存当前Graph对话消息"""
    state=app.get_state(config)
    messages = state.values.get("messages",[])
    thread_id = config['configurable']['thread_id']
    folder_path = os.path.join(os.getcwd(), 'history')
    os.makedirs(folder_path, exist_ok=True)
    file_path = os.path.join(folder_path, f'{thread_id}.csv')

    with open(file_path, 'w', newline='',encoding="utf-8-sig") as csvfile:
        writer = csv.writer(csvfile)
        writer.writerows(["role","content"])
        for message in messages:
            writer.writerows([
                message.type,
                message.content
            ])

    return file_path









