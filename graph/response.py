
from typing import Any
from utils.token_tracker import log_token_usage

from langchain_core.language_models import BaseChatModel
from langchain_core.messages import SystemMessage, HumanMessage, AIMessage


def create_response_node(llm: BaseChatModel):
    """创建最终计划回复节点。"""

    def build_response_payload(final_plan: dict) -> dict:
        """
        提取最终回复需要的数据。

        不修改原始 final_plan，只构造供 LLM 使用的精简数据。
        """

        # 1. 提取任务信息
        tasks = []

        for task in final_plan.get("tasks", []):
            tasks.append({
                "title": task.get("title"),
                "category": task.get("category"),
                "estimated_dur": task.get("estimated_dur"),
                "deadline": task.get("deadline"),
                "estimated_cost": task.get("estimated_cost"),
            })

        # 2. 提取地点信息
        places = []

        for place in final_plan.get("place_candidates", []):
            places.append({
                "name": place.get("name"),
                "address": place.get("address"),
                "distance": place.get("distance"),
                "category": place.get("category"),
                "task_index": place.get("task_index"),
            })

        # 3. 提取路线信息
        routes = []

        for route in final_plan.get("route_segments", []):
            selected_option = route.get("selected_option") or {}

            routes.append({
                "task_title": route.get("task_title"),
                "place_name": route.get("place_name"),
                "distance": route.get("distance"),
                "duration_minutes": route.get("duration_minutes"),
                "selected_option": {
                "cost": selected_option.get("cost"),
                 } if selected_option else None,
            })

        # 4. 提取时间安排
        schedule = []

        for item in final_plan.get("schedule", []):
            schedule.append({
                "title": item.get("title"),
                "travel_start_time": item.get("travel_start_time"),
                "travel_end_time": item.get("travel_end_time"),
                "travel_duration_before": item.get(
                    "travel_duration_before", 0
                ),
                "start_time": item.get("start_time"),
                "end_time": item.get("end_time"),
                "duration": item.get("duration"),
                "duration_is_estimated": item.get(
                    "duration_is_estimated", False
                ),
            })

        # 5. 提取预算
        budget = final_plan.get("budget_summary") or {}

        budget_payload = {
            "total_budget": budget.get("total_budget"),
            "task_cost": budget.get("task_cost"),
            "transport_cost": budget.get("transport_cost"),
            "known_cost": budget.get("known_cost"),
            "remaining_budget": budget.get("remaining_budget"),
            "within_budget": budget.get("within_budget"),
            "unknown_task_cost_count": budget.get(
                "unknown_task_cost_count", 0
            ),
            "unknown_transport_cost_count": budget.get(
                "unknown_transport_cost_count", 0
            ),
            "has_unknown_cost": budget.get("has_unknown_cost", False),
        }

        # 6. 提取校验结果
        validation = final_plan.get("validation") or {}

        validation_payload = {
            "is_valid": validation.get("is_valid"),
            "blocking_issues": validation.get("blocking_issues", []),
            "warnings": validation.get("warnings", []),
        }

        return {
            "summary": final_plan.get("summary"),
            "start_location": final_plan.get("start_location"),
            "start_time": final_plan.get("start_time"),
            "tasks": tasks,
            "places": places,
            "routes": routes,
            "schedule": schedule,
            "total_duration": final_plan.get("total_duration"),
            "budget": budget_payload,
            "validation": validation_payload,
        }

    async def response_node(state: dict[str, Any]) -> dict[str, Any]:
        final_plan = state.get("final_plan", {})

        if not final_plan:
            return {
                "messages": [
                    AIMessage(
                        content="当前暂时没有生成有效计划，请检查任务信息后重试。"
                    )
                ]
            }

        response_payload = build_response_payload(final_plan)

        content = f"""
        你是一个严谨的本地生活事务规划助手。

        请根据下面的结构化计划，为用户生成清晰、简洁的中文回复。

        要求：
        1. 按照任务执行顺序展示计划。
        2. 展示任务对应的地点、时间和路线信息。
        3. 说明预算情况。
        4. 明确指出计划中的问题和不确定信息。
        5. 不得编造地点、价格、时间或交通方式。
        6. 如果某项信息缺失，明确说明暂未获取。
        7. 不要重复输出大量原始数据。

        结构化计划：
        {response_payload}
        """

        response = await llm.ainvoke([
            SystemMessage(
                content="你是一个严谨的本地生活事务规划助手。"
            ),
            HumanMessage(content=content),
        ])

        log_token_usage(
            node_name="generate_response",
            model_name=getattr(llm, "model_name", "unknown"),
            response=response,
        )

        return {
            "messages": [response],
            "status": "response_generated",
        }

    return response_node
