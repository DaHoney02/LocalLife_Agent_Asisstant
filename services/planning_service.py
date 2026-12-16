
from datetime import datetime, timedelta
from typing import Any


DEFAULT_TASK_DURATION = 30

def normalize_datetime(value: Any) -> datetime | None:
    """
    统一处理 datetime 和 ISO 格式时间字符串。

    无时区时间按运行环境的本地时区解释。
    有时区时间保留原有时区信息。
    """
    if value is None:
        return None

    if isinstance(value, str):
        try:
            value = datetime.fromisoformat(value)
        except ValueError as exc:
            raise ValueError(f"无效的时间格式：{value}") from exc

    if not isinstance(value, datetime):
        raise TypeError("时间必须是 datetime 或 ISO 格式字符串")

    if value.tzinfo is None:
        value = value.astimezone()

    return value


def _get_priority(task: dict[str, Any]) -> int:
    """读取任务优先级，数值越小优先级越高。"""
    try:
        priority = int(task.get("priority", 3))
    except (TypeError, ValueError):
        return 3

    return priority if 1 <= priority <= 5 else 3


def _get_deadline(task: dict[str, Any]) -> datetime | None:
    """读取并标准化任务截止时间。"""
    return normalize_datetime(task.get("deadline"))


def sort_tasks(
    tasks: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    """
    根据优先级、截止时间稳定排序。

    排序规则：
    1. priority 越小，优先级越高。
    2. 优先级相同时，有截止时间的任务优先。
    3. 截止时间越早，越优先。
    4. 条件相同时保留原始顺序。

    注意：
    当前不擅自推断任务依赖关系。
    """
    indexed_tasks = list(enumerate(tasks))

    def sort_key(item):
        original_index, task = item
        deadline = _get_deadline(task)

        return (
            _get_priority(task),
            deadline is None,
            deadline.timestamp() if deadline else float("inf"),
            original_index,
        )

    return [
        task
        for _, task in sorted(indexed_tasks, key=sort_key)
    ]


def _get_task_duration(
    task: dict[str, Any],
) -> tuple[int, bool]:
    """
    获取任务预计耗时。

    返回：
        duration: 耗时分钟
        is_estimated: 是否使用默认估算值
    """
    raw_duration = task.get("estimated_dur")

    if raw_duration is None:
        return DEFAULT_TASK_DURATION, True

    try:
        duration = int(raw_duration)
    except (TypeError, ValueError) as exc:
        raise ValueError(
            f"任务「{task.get('title', '未命名任务')}」"
            "的预计耗时必须是整数"
        ) from exc

    if duration <= 0:
        raise ValueError(
            f"任务「{task.get('title', '未命名任务')}」"
            "的预计耗时必须大于 0"
        )

    return duration, False



def calculate_schedule(
    tasks: list[dict[str, Any]],
    start_time: datetime | str,
    preserve_order: bool = False,
    route_segments: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """
    根据任务耗时和路线信息生成时间安排。

    route_segments 中：
    - task_index：路线到达的任务索引
    - from_task_index：路线出发的任务索引
    - from_task_index=None：从用户初始位置出发
    """

    normalized_start_time = normalize_datetime(start_time)

    if normalized_start_time is None:
        raise ValueError("开始时间不能为空")

    # 保留原始索引，避免排序后任务与路线错位
    indexed_tasks = list(enumerate(tasks))

    if preserve_order:
        ordered_tasks = indexed_tasks
    else:
        ordered_tasks = [
            (original_index, task)
            for original_index, task in sorted(
                indexed_tasks,
                key=lambda item: (
                    _get_priority(item[1]),
                    _get_deadline(item[1]) is None,
                    (
                        _get_deadline(item[1]).timestamp()
                        if _get_deadline(item[1])
                        else float("inf")
                    ),
                    item[0],
                ),
            )
        ]

    routes_by_task_index = {}

    for route in route_segments or []:
        task_index = route.get("task_index")

        if task_index is not None:
            routes_by_task_index[task_index] = route

    current_time = normalized_start_time

    schedule = []
    warnings = []
    validation_issues = []

    task_duration_total = 0
    travel_duration_total = 0.0
    estimated_duration_count = 0

    previous_task_index = None

    for position, (original_index, task) in enumerate(ordered_tasks):
        title = task.get("title", f"任务{position + 1}")

        route = routes_by_task_index.get(original_index)

        travel_minutes = 0.0
        travel_start_time = None
        travel_end_time = None

        if route is None:
            warnings.append(
                f"任务「{title}」没有可用路线，"
                "未计入交通耗时"
            )
        else:
            route_from_index = route.get("from_task_index")

            # 检查路线起点是否与上一项执行任务一致
            if route_from_index != previous_task_index:
                warnings.append(
                    f"任务「{title}」的路线起点与执行顺序不一致，"
                    "未计入该段交通耗时"
                )
            else:
                raw_minutes = route.get("duration_minutes")

                try:
                    if raw_minutes is None:
                        raise ValueError("交通耗时为空")

                    travel_minutes = float(raw_minutes)

                    if travel_minutes < 0:
                        raise ValueError("交通耗时不能为负数")

                except (TypeError, ValueError):
                    warnings.append(
                        f"任务「{title}」的交通耗时无效，"
                        "未计入该段交通耗时"
                    )
                    travel_minutes = 0.0

        if travel_minutes > 0:
            travel_start_time = current_time
            travel_end_time = current_time + timedelta(
                minutes=travel_minutes
            )

            current_time = travel_end_time
            travel_duration_total += travel_minutes

        duration, is_estimated = _get_task_duration(task)

        if is_estimated:
            estimated_duration_count += 1
            warnings.append(
                f"任务「{title}」未提供预计耗时，"
                f"暂按 {DEFAULT_TASK_DURATION} 分钟估算"
            )

        task_start_time = current_time
        task_end_time = task_start_time + timedelta(
            minutes=duration
        )

        deadline = _get_deadline(task)

        if deadline and task_end_time > deadline:
            validation_issues.append(
                f"任务「{title}」预计完成时间 "
                f"{task_end_time.isoformat()}，"
                f"超过截止时间 {deadline.isoformat()}"
            )

        schedule.append({
            "task_id": task.get("task_id"),
            "task_index": original_index,
            "title": title,
            "category": task.get("category", "other"),

            "travel_start_time": (
                travel_start_time.isoformat()
                if travel_start_time else None
            ),
            "travel_end_time": (
                travel_end_time.isoformat()
                if travel_end_time else None
            ),
            "travel_duration_before": round(
                travel_minutes, 1
            ),

            "start_time": task_start_time.isoformat(),
            "end_time": task_end_time.isoformat(),
            "duration": duration,
            "duration_is_estimated": is_estimated,
            "status": task.get("status", "planned"),
        })

        current_time = task_end_time
        task_duration_total += duration

        previous_task_index = original_index

    total_duration = (
        current_time - normalized_start_time
    ).total_seconds() / 60

    return {
        "schedule": schedule,
        "total_duration": round(total_duration, 1),
        "task_duration_total": task_duration_total,
        "travel_duration_total": round(
            travel_duration_total, 1
        ),
        "estimated_duration_count": estimated_duration_count,
        "validation_issues": validation_issues,
        "warnings": warnings,
    }



# 兼容原有函数调用
def calculate_sche(
    tasks: list[dict[str, Any]],
    start_time: datetime | str,
) -> dict[str, Any]:
    return calculate_schedule(tasks, start_time)
