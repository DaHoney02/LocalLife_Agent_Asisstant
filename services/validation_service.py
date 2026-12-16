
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


class InformationCheckService:
    """
    任务信息完整性检查服务。

    职责：
    1. 检查是否成功提取生活任务。
    2. 检查是否提供起点地址。
    3. 检查是否提供计划开始时间。
    4. 返回需要用户补充的信息及提示。

    注意：
    预算不是必填项，任务地点也可以通过起点和关键词进行搜索。
    """

    def check(
        self,
        tasks: list[dict[str, Any]],
        start_location: str | None,
        start_time: Any,
        total_budget: Any = None,
    ) -> dict[str, Any]:

        missing_fields: list[str] = []
        blocking_questions: list[str] = []
        non_blocking_warnings: list[str] = []

        # 1. 检查任务是否为空
        if not tasks:
            missing_fields.append("tasks")
            blocking_questions.append("请告诉我需要办理哪些生活事务。")

        # 2. 检查起点地址
        if not start_location or not str(start_location).strip():
            missing_fields.append("start_location")
            blocking_questions.append("请提供你的出发地点或当前位置附近的地址。")

        # 3. 检查计划开始时间
        if not start_time:
            missing_fields.append("start_time")
            blocking_questions.append("请提供计划开始执行任务的时间。")

        # 4. 预算不是必填项，仅提醒用户
        if total_budget is None:
            non_blocking_warnings.append(
                "尚未提供总预算，暂时无法判断计划是否符合预算限制。"
            )

        # 5. 统一返回结构，供 check_information_node 使用
        return {
            "is_complete": len(missing_fields) == 0,
            "missing_fields": missing_fields,
            "blocking_questions": blocking_questions,
            "non_blocking_warnings": non_blocking_warnings,
        }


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

        # 记录当前所有任务中结束时间最晚的任务。
        # 这样可以避免较长任务与后续任务发生重叠时漏检。
        latest_end = None
        latest_title = None

        for start, end, title in parsed_schedule:

            if latest_end is not None and start < latest_end:
                blocking_issues.append(
                    f"任务「{title}」与任务「{latest_title}」"
                    "存在时间重叠"
                )

            if latest_end is None or end > latest_end:
                latest_end = end
                latest_title = title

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

        # 6. 按任务索引检查路线完整性
        route_by_task_index = {
            route.get("task_index"): route
            for route in route_segments
            if route.get("task_index") is not None
        }

        if tasks and not route_segments:
            warnings.append("当前没有可用的路线规划信息")

        for index, task in enumerate(tasks):
            title = task.get("title", f"任务{index + 1}")
            route = route_by_task_index.get(index)

            if route is None:
                warnings.append(
                    f"任务「{title}」没有匹配到路线信息"
                )
                continue

            if route.get("duration_minutes") is None:
                warnings.append(
                    f"任务「{title}」已匹配地点，"
                    "但没有获取到有效交通耗时"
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
