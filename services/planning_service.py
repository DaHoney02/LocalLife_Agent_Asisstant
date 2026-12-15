from datetime import datetime, timedelta
from typing import Any


def normalize_datetime(value: Any) -> datetime | None:
    """统一处理字符串和 datetime 时间"""

    if value is None:
        return None

    if isinstance(value, str):
        value = datetime.fromisoformat(value)

    if not isinstance(value, datetime):
        raise TypeError("时间必须是 datetime 或 ISO 格式字符串")

    # 将无时区时间统一解释为本地时间
    if value.tzinfo is None:
        value = value.astimezone()

    return value


def sort_tasks(
    tasks: list[dict[str, Any]]
) -> list[dict[str, Any]]:
    """根据优先级和截止时间排序"""

    def sort_key(task):

        deadline = normalize_datetime(
            task.get("deadline")
        )

        return (
            task.get("priority", 3),
            deadline is None,
            deadline.timestamp() if deadline else float("inf"),
        )

    return sorted(tasks, key=sort_key)


def calculate_schedule(
    tasks: list[dict[str, Any]],
    start_time: datetime | str,
) -> dict[str, Any]:
    """根据任务耗时生成初步时间安排"""

    start_time = normalize_datetime(start_time)

    if start_time is None:
        raise ValueError("开始时间不能为空")

    ordered_tasks = sort_tasks(tasks)

    current_time = start_time

    schedule = []
    validation_issues = []

    for task in ordered_tasks:

        duration = int(
            task.get("estimated_dur") or 30
        )

        if duration <= 0:
            raise ValueError(
                f"任务「{task.get('title')}」耗时必须大于 0"
            )

        end_time = current_time + timedelta(
            minutes=duration
        )

        deadline = normalize_datetime(
            task.get("deadline")
        )

        if deadline and end_time > deadline:

            validation_issues.append(
                f"任务「{task['title']}」预计完成时间"
                f"{end_time.isoformat()}，超过截止时间"
                f"{deadline.isoformat()}"
            )

        schedule.append({
            "task_id": task.get("task_id"),
            "title": task["title"],
            "category": task["category"],
            "start_time": current_time.isoformat(),
            "end_time": end_time.isoformat(),
            "duration": duration,
            "status": "planned",
        })

        current_time = end_time

    total_duration = (
        current_time - start_time
    ).total_seconds() / 60

    return {
        "schedule": schedule,
        "total_duration": total_duration,
        "validation_issues": validation_issues,
    }


# 兼容原有函数调用
def calculate_sche(
    tasks: list[dict[str, Any]],
    start_time: datetime | str,
):
    return calculate_schedule(tasks, start_time)