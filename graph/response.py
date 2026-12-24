
from datetime import datetime

from langchain_core.messages import AIMessage


def format_display_datetime(value) -> str:
    """
    将 ISO 8601 时间统一转换为前端展示格式。

    示例：
    2026-12-26T14:00:00+08:00
    -> 2026-12-26 14:00

    """
    if value is None:
        return ""

    if isinstance(value, datetime):
        dt = value
    elif isinstance(value, str):
        try:
            dt = datetime.fromisoformat(value.strip())
        except ValueError:
            return value
    else:
        return str(value)

    return dt.strftime("%Y-%m-%d %H:%M")


def create_response_node(llm):

    """从已计算的计划生成回复，避免模型改写路线、时间和费用。"""

    async def response_node(state):
        plan = state.get("final_plan") or {}

        if not plan:
            return {
                "messages": [
                    AIMessage(content="当前没有生成有效计划。")
                ]
            }

        lines = [
            f"### {plan.get('summary') or '生活计划'}"
        ]

        if plan.get("start_location"):
            lines.append(
                f"出发地：{plan['start_location']}"
            )

        if plan.get("start_time"):
            start_time = format_display_datetime(
                plan["start_time"]
            )
            lines.append(f"开始时间：{start_time}")

        places = {
            item.get("task_index"): (
                item.get("place") or {}
            )
            for item in plan.get("execution_order", [])
        }

        for item in plan.get("schedule", []):
            place = places.get(
                item.get("task_index"), {}
            )

            line = f"- {item.get('title') or '任务'}"

            if item.get("start_time"):
                start_time = format_display_datetime(
                    item["start_time"]
                )
                line += f" · {start_time}"

            if item.get("end_time"):
                end_time = format_display_datetime(
                    item["end_time"]
                )
                line += f" 至 {end_time}"

            if place.get("name"):
                line += f" · {place['name']}"

            if place.get("address"):
                line += f"（{place['address']}）"

            lines.append(line)

        # 使用地点名称展示路线，避免暴露经纬度
        lines.extend(
            build_route_display(plan)
        )

        if plan.get("end_location"):
            lines.append(
                f"最终目的地：{plan['end_location']}"
            )

        budget = plan.get("budget_summary") or {}

        if budget.get("known_cost") is not None:
            lines.append(
                f"已知费用：{budget['known_cost']} 元"
            )

        if budget.get("has_unknown_cost"):
            lines.append("部分费用尚未获取。")

        validation = plan.get("validation") or {}
        issues = validation.get("blocking_issues") or []

        if not validation.get("is_valid"):
            lines.append("计划尚未通过校验。")

        lines.extend(
            f"- {issue}" for issue in issues
        )

        return {
            "messages": [
                AIMessage(
                    content="\n\n".join(lines)
                )
            ]
        }

    return response_node

def build_route_display(
    plan: dict,
) -> list[str]:
    """
    将路线坐标转换为用户可理解的地点名称。

    路线计算继续使用坐标；
    这里只负责展示层的名称映射。
    """

    start_location = (
        plan.get("start_location") or "出发地"
    )

    execution_order = plan.get(
        "execution_order", []
    )

    # task_index -> 地点信息
    places_by_index = {}

    for item in execution_order:
        task_index = item.get("task_index")
        place = item.get("place") or {}

        if task_index is not None and place:
            places_by_index[task_index] = place

    def get_place_name(task_index):
        place = places_by_index.get(task_index, {})

        return (
            place.get("name")
            or place.get("address")
            or "任务地点"
        )

    route_lines = []

    routes = list(plan.get("route_segments") or [])
    final_route = plan.get("final_route")
    if final_route and not any(
        route.get("segment_type") == "final_destination" for route in routes
    ):
        routes.append(final_route)

    for route in routes:

        from_index = route.get("from_task_index")
        to_index = route.get("task_index")

        # 路线起点
        if from_index is None:
            origin_name = start_location
        else:
            origin_name = get_place_name(from_index)

        # 路线终点
        if route.get("segment_type") == "final_destination":
            destination_name = (
                route.get("destination_name")
                or "最终目的地"
            )
        elif to_index is not None:
            destination_name = (
                route.get("place_name")
                or get_place_name(to_index)
            )
        else:
            destination_name = "目标地点"

        line = (
            f"- 路线：{origin_name}"
            f" → {destination_name}"
        )

        duration = route.get("duration_minutes")

        if duration is not None:
            line += f" · {duration} 分钟"

        if route.get("status") == "unavailable":
            line += "（路线暂不可用）"

        route_lines.append(line)

    return route_lines