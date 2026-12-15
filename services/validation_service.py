
from datetime import datetime
from typing import Any


def _parse_datetime(value: Any) -> datetime | None:
    if value is None:
        return None

    if isinstance(value, datetime):
        result = value
    elif isinstance(value, str):
        try:
            result = datetime.fromisoformat(value)
        except ValueError:
            return None
    else:
        return None

    # 统一转换为时间戳，避免 naive / aware datetime 直接比较
    if result.tzinfo is None:
        result = result.astimezone()

    return result


class PlanValidationService:
    """最终生活事务计划校验服务。"""

    def validate(
        self,
        tasks: list[dict[str, Any]],
        schedule: list[dict[str, Any]],
        route_segments: list[dict[str, Any]],
        budget_summary: dict[str, Any],
        existing_warnings: list[str] | None = None,
    ) -> dict[str, Any]:

        blocking_issues: list[str] = []
        warnings: list[str] = list(existing_warnings or [])

        # 1. 检查任务是否为空
        if not tasks:
            blocking_issues.append("当前计划没有可执行的任务")

        # 2. 检查任务是否遗漏
        scheduled_ids = {
            item.get("task_id")
            for item in schedule
            if item.get("task_id") is not None
        }

        scheduled_titles = {
            item.get("title")
            for item in schedule
            if item.get("title")
        }

        for task in tasks:
            task_id = task.get("task_id")
            title = task.get("title")

            if task_id is not None:
                matched = task_id in scheduled_ids
            else:
                matched = title in scheduled_titles

            if not matched:
                blocking_issues.append(
                    f"任务「{title or '未命名任务'}」没有生成时间安排"
                )

        # 3. 检查时间安排是否合法
        parsed_schedule = []

        for item in schedule:
            start = _parse_datetime(item.get("start_time"))
            end = _parse_datetime(item.get("end_time"))
            title = item.get("title", "未命名任务")

            if start is None or end is None:
                blocking_issues.append(
                    f"任务「{title}」的时间信息无效"
                )
                continue

            if end <= start:
                blocking_issues.append(
                    f"任务「{title}」的结束时间必须晚于开始时间"
                )
                continue

            parsed_schedule.append((start, end, title))

        # 4. 检查时间冲突
        parsed_schedule.sort(key=lambda item: item[0])

        for index in range(1, len(parsed_schedule)):
            previous_end = parsed_schedule[index - 1][1]
            current_start = parsed_schedule[index][0]
            current_title = parsed_schedule[index][2]

            if current_start < previous_end:
                blocking_issues.append(
                    f"任务「{current_title}」与前一个任务存在时间重叠"
                )

        # 5. 检查截止时间
        task_by_id = {
            task.get("task_id"): task
            for task in tasks
            if task.get("task_id") is not None
        }

        task_by_title = {
            task.get("title"): task
            for task in tasks
            if task.get("title")
        }

        for item in schedule:
            task = None
            task_id = item.get("task_id")

            if task_id is not None:
                task = task_by_id.get(task_id)

            if task is None:
                task = task_by_title.get(item.get("title"))

            if task is None:
                continue

            deadline = _parse_datetime(task.get("deadline"))
            end = _parse_datetime(item.get("end_time"))

            if deadline and end and end > deadline:
                warnings.append(
                    f"任务「{item.get('title')}」预计完成时间超过截止时间"
                )

        # 6. 检查路线信息
        if tasks and not route_segments:
            warnings.append("当前没有可用的路线规划信息")

        if len(route_segments) < len(tasks):
            warnings.append(
                "部分任务没有匹配到有效路线，请检查地点或交通信息"
            )

        # 7. 检查预算
        if budget_summary.get("within_budget") is False:
            warnings.append("已知费用合计超过用户设定的预算")

        if budget_summary.get("has_unknown_cost"):
            warnings.append("部分任务或交通费用未知，预算结果仅供参考")

        return {
            "is_valid": len(blocking_issues) == 0,
            "blocking_issues": blocking_issues,
            "warnings": list(dict.fromkeys(warnings)),
        }
