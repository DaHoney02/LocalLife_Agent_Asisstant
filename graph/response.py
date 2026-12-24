from langchain_core.messages import AIMessage


def create_response_node(llm):
    """从已计算的计划生成回复，避免模型改写路线、时间和费用。"""

    async def response_node(state):
        plan = state.get("final_plan") or {}
        if not plan:
            return {"messages": [AIMessage(content="当前没有生成有效计划。")]}

        lines = [f"### {plan.get('summary') or '生活计划'}"]
        if plan.get("start_location"):
            lines.append(f"出发地：{plan['start_location']}")
        if plan.get("start_time"):
            lines.append(f"开始时间：{plan['start_time']}")

        places = {
            item.get("task_index"): (item.get("place") or {})
            for item in plan.get("execution_order", [])
        }
        for item in plan.get("schedule", []):
            place = places.get(item.get("task_index"), {})
            line = f"- {item.get('title') or '任务'}"
            if item.get("start_time"):
                line += f" · {item['start_time']}"
            if item.get("end_time"):
                line += f" 至 {item['end_time']}"
            if place.get("name"):
                line += f" · {place['name']}"
            if place.get("address"):
                line += f"（{place['address']}）"
            lines.append(line)

        for route in plan.get("route_segments", []):
            origin = route.get("from_location")
            destination = route.get("to_location") or route.get("destination_name") or route.get("place_name")
            if origin and destination:
                line = f"- 路线：{origin} → {destination}"
                if route.get("duration_minutes") is not None:
                    line += f" · {route['duration_minutes']} 分钟"
                lines.append(line)

        if plan.get("end_location"):
            lines.append(f"最终目的地：{plan['end_location']}")
        if plan.get("final_route"):
            lines.append("最后一段路线已列入下方结构化计划。")

        budget = plan.get("budget_summary") or {}
        if budget.get("known_cost") is not None:
            lines.append(f"已知费用：{budget['known_cost']} 元")
        if budget.get("has_unknown_cost"):
            lines.append("部分费用尚未获取。")
        validation = plan.get("validation") or {}
        issues = validation.get("blocking_issues") or []
        if not validation.get("is_valid"):
            lines.append("计划尚未通过校验。")
        lines.extend(f"- {issue}" for issue in issues)
        return {"messages": [AIMessage(content="\n\n".join(lines))]}

    return response_node
