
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
        end_location: str | None = None,
        end_location_address: str | None = None,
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

        # 用户提出了最终目的地意图，但没有给出可定位地址
        if (
                end_location
                and not end_location_address
                and end_location.strip() in {
            "回家","回公司","去公司","回宿舍","回学校",}
        ):
            missing_fields.append("end_location_address")

            blocking_questions.append(
                f"你希望最终{end_location}，"
                "请提供具体地址，才能规划最后一段路线。"
            )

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
        execution_order: list[dict[str, Any]] | None = None,
        end_location: str | None = None,
        final_route: dict[str, Any] | None = None,
    ) -> dict[str, Any]:

        blocking_issues: list[str] = []
        warnings: list[str] = list(existing_warnings or [])

        task_indices = list(range(len(tasks)))

        # 1. 检查任务和时间表
        if not tasks:
            blocking_issues.append("当前计划没有可执行的任务")

        schedule_indices = [
            item.get("task_index")
            for item in schedule
        ]

        if any(index is None for index in schedule_indices):
            blocking_issues.append(
                "时间表存在缺少 task_index 的任务，无法可靠核对执行顺序"
            )

        normalized_schedule_indices = []

        for index in schedule_indices:
            try:
                normalized_schedule_indices.append(int(index))
            except (TypeError, ValueError):
                normalized_schedule_indices.append(None)

        if len(normalized_schedule_indices) != len(set(
            index for index in normalized_schedule_indices
            if index is not None
        )):
            blocking_issues.append("时间表存在重复任务索引")

        # 2. 确定预期执行顺序
        if execution_order:
            expected_order = []

            for item in execution_order:
                try:
                    index = int(item.get("task_index"))
                except (TypeError, ValueError):
                    blocking_issues.append(
                        "执行顺序中存在无效任务索引"
                    )
                    continue

                if index not in task_indices:
                    blocking_issues.append(
                        f"执行顺序包含不存在的任务索引：{index}"
                    )
                    continue

                expected_order.append(index)
        else:
            expected_order = task_indices

        if len(expected_order) != len(set(expected_order)):
            blocking_issues.append("执行顺序存在重复任务")

        if set(expected_order) != set(task_indices):
            blocking_issues.append(
                "执行顺序与原始任务集合不一致，存在遗漏或多余任务"
            )

        actual_order = [
            index
            for index in normalized_schedule_indices
            if index is not None
        ]

        if actual_order != expected_order:
            blocking_issues.append(
                "时间表顺序与最终执行顺序不一致"
            )

        # 3. 检查时间合法性和任务间时间冲突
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

        # 按执行顺序检查相邻任务，不能通过排序掩盖顺序错误
        for index in range(1, len(parsed_schedule)):
            previous_start, previous_end, previous_title = (
                parsed_schedule[index - 1]
            )
            current_start, current_end, current_title = (
                parsed_schedule[index]
            )

            if current_start < previous_end:
                blocking_issues.append(
                    f"任务「{current_title}」与前序任务"
                    f"「{previous_title}」存在时间重叠"
                )

        # 4. 检查任务截止时间
        task_by_index = {
            index: task
            for index, task in enumerate(tasks)
        }

        for item in schedule:
            try:
                index = int(item.get("task_index"))
            except (TypeError, ValueError):
                continue

            task = task_by_index.get(index)

            if task is None:
                continue

            deadline = _parse_datetime(task.get("deadline"))
            end = _parse_datetime(item.get("end_time"))

            if deadline and end and end > deadline:
                warnings.append(
                    f"任务「{item.get('title')}」预计完成时间超过截止时间"
                )

        # 5. 检查任务路线连续性
        task_routes = {
            route.get("task_index"): route
            for route in route_segments
            if (
                route.get("task_index") is not None
                and route.get("segment_type") != "final_destination"
            )
        }

        previous_task_index = None
        route_chain_available = True

        for index in expected_order:
            task = task_by_index.get(index, {})
            title = task.get("title", f"任务{index + 1}")
            route = task_routes.get(index)

            if route is None:
                warnings.append(
                    f"任务「{title}」没有匹配到路线信息"
                )
                route_chain_available = False
                continue

            if route.get("status", "available") != "available":
                warnings.append(
                    f"任务「{title}」的路线不可用"
                )
                route_chain_available = False
                continue

            if not route_chain_available:
                warnings.append(
                    f"任务「{title}」之前的路线链已中断，"
                    "无法确认当前路线的真实出发位置"
                )
                continue

            if route.get("from_task_index") != previous_task_index:
                blocking_issues.append(
                    f"任务「{title}」的路线起点与执行顺序不一致"
                )
                route_chain_available = False
                continue

            if route.get("duration_minutes") is None:
                warnings.append(
                    f"任务「{title}」的路线缺少有效交通耗时"
                )
                route_chain_available = False
                continue

            previous_task_index = index

        # 6. 检查最终目的地
        # 6. 检查最终目的地
        if end_location:

            if not route_chain_available:
                blocking_issues.append(
                    "任务路线链已经中断，"
                    "无法确认最终目的地路线的真实出发位置"
                )

            if not final_route:
                blocking_issues.append(
                    "用户指定了最终目的地，但没有生成终点路线"
                )

            elif final_route.get("status") != "available":
                blocking_issues.append(
                    "用户指定的最终目的地路线不可用"
                )

            elif not expected_order:
                blocking_issues.append(
                    "没有任务执行顺序，无法确定最终目的地路线起点"
                )

            elif (
                    final_route.get("from_task_index")
                    != expected_order[-1]
            ):
                blocking_issues.append(
                    "最终目的地路线没有从最后一个任务地点出发"
                )

            elif final_route.get("duration_minutes") is None:
                blocking_issues.append(
                    "最终目的地路线缺少有效交通耗时"
                )

            else:
                try:
                    final_minutes = float(
                        final_route["duration_minutes"]
                    )

                    if final_minutes < 0:
                        raise ValueError

                except (TypeError, ValueError):
                    blocking_issues.append(
                        "最终目的地路线交通耗时无效"
                    )

        # 7. 检查预算
        if budget_summary.get("within_budget") is False:
            warnings.append("已知费用合计超过用户设定的预算")

        if budget_summary.get("has_unknown_cost"):
            warnings.append(
                "部分任务或交通费用未知，预算结果仅供参考"
            )

        return {
            "is_valid": len(blocking_issues) == 0,
            "blocking_issues": list(dict.fromkeys(blocking_issues)),
            "warnings": list(dict.fromkeys(warnings)),
            "route_chain_available": route_chain_available,
        }

