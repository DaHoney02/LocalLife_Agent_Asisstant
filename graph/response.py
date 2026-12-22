
from typing import Any
from utils.token_tracker import log_token_usage

from langchain_core.language_models import BaseChatModel
from langchain_core.messages import SystemMessage, HumanMessage, AIMessage


def create_response_node(llm: BaseChatModel):
    """创建最终计划回复节点。"""

    def build_response_payload(final_plan: dict) -> dict:
        """提取最终回复需要的数据。"""

        tasks = final_plan.get("tasks", [])

        # 原始任务索引 -> 任务
        tasks_by_index = {
            index: task
            for index, task in enumerate(tasks)
        }

        # 1. 最终执行顺序和实际选中的地点
        selected_places = []

        for item in final_plan.get("execution_order", []):
            task_index = item.get("task_index")
            task = tasks_by_index.get(task_index, {})
            place = item.get("place") or {}

            selected_places.append({
                "task_index": task_index,
                "task_title": task.get("title"),
                "place_name": place.get("name"),
                "address": place.get("address"),
                "location": place.get("location"),
            })

        # 2. 备选地点
        alternative_places = []

        selected_names = {
            item.get("place_name")
            for item in selected_places
            if item.get("place_name")
        }

        for place in final_plan.get("place_candidates", []):
            if place.get("name") in selected_names:
                continue

            alternative_places.append({
                "task_index": place.get("task_index"),
                "name": place.get("name"),
                "address": place.get("address"),
                "distance": place.get("distance"),
                "category": place.get("category"),
            })

        # 3. 交通路线
        routes = []

        for route in final_plan.get("route_segments", []):
            selected_option = route.get("selected_option") or {}

            routes.append({
                "segment_type": route.get(
                    "segment_type",
                    "task",
                ),
                "task_index": route.get("task_index"),
                "from_task_index": route.get("from_task_index"),
                "task_title": route.get("task_title"),
                "place_name": route.get("place_name"),
                "from_location": route.get("from_location"),
                "to_location": route.get("to_location"),
                "destination_name": route.get("destination_name"),
                "distance": route.get("distance"),
                "duration_minutes": route.get("duration_minutes"),
                "status": route.get("status"),
                "selected_option": {
                    "cost": selected_option.get("cost"),
                    "duration": selected_option.get("duration"),
                    "walking_distance": selected_option.get(
                        "walking_distance"
                    ),
                } if selected_option else None,
            })

        # 4. 时间安排
        schedule = []

        for item in final_plan.get("schedule", []):
            schedule.append({
                "task_index": item.get("task_index"),
                "title": item.get("title"),
                "travel_start_time": item.get("travel_start_time"),
                "travel_end_time": item.get("travel_end_time"),
                "travel_duration_before": item.get(
                    "travel_duration_before"
                ),
                "start_time": item.get("start_time"),
                "end_time": item.get("end_time"),
                "duration": item.get("duration"),
                "duration_is_estimated": item.get(
                    "duration_is_estimated",
                    False,
                ),
            })

        # 5. 预算
        budget = final_plan.get("budget_summary") or {}

        budget_payload = {
            "total_budget": budget.get("total_budget"),
            "task_cost": budget.get("task_cost"),
            "transport_cost": budget.get("transport_cost"),
            "known_cost": budget.get("known_cost"),
            "remaining_budget": budget.get("remaining_budget"),
            "within_budget": budget.get("within_budget"),
            "unknown_task_cost_count": budget.get(
                "unknown_task_cost_count",
                0,
            ),
            "unknown_transport_cost_count": budget.get(
                "unknown_transport_cost_count",
                0,
            ),
            "has_unknown_cost": budget.get(
                "has_unknown_cost",
                False,
            ),
        }

        # 6. 最终校验
        validation = final_plan.get("validation") or {}

        validation_payload = {
            "is_valid": validation.get("is_valid"),
            "route_chain_available": validation.get(
                "route_chain_available"
            ),
            "blocking_issues": validation.get(
                "blocking_issues",
                [],
            ),
            "warnings": validation.get("warnings", []),
        }

        return {
            "summary": final_plan.get("summary"),
            "start_location": final_plan.get("start_location"),
            "start_time": final_plan.get("start_time"),
            "end_location": final_plan.get("end_location"),

            "tasks": tasks,
            "execution_order": final_plan.get(
                "execution_order",
                [],
            ),

            "selected_places": selected_places,
            "alternative_places": alternative_places,

            "routes": routes,
            "final_route": final_plan.get("final_route"),
            "final_travel": final_plan.get("final_travel"),

            "schedule": schedule,
            "total_duration": final_plan.get("total_duration"),

            "budget": budget_payload,
            "validation": validation_payload,
            "plan_version": final_plan.get("plan_version", 1),
            "plan_diff": final_plan.get("plan_diff", {}),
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
        8. 必须明确展示用户指定的最终目的地。
        9. 如果存在 final_route，必须说明最后一段交通路线和耗时。
        10. 如果存在 final_travel，必须展示预计到达最终目的地的时间。
        11. selected_places 是最终选中的地点，alternative_places 是备选地点，
            不得将备选地点描述成已经确定的行程。
        12. 如果 validation.is_valid 为 false，
            必须明确说明当前计划尚未通过校验，不能描述为已确认计划。
        13. 如果 route_chain_available 为 false，
            必须指出路线链不完整。
        14. 不得把未知费用描述为零费用。
        15. 如果 plan_diff 非空，必须先总结本次计划修改内容。
        16. plan_diff.added、removed、modified、unchanged 表示计划基本字段变化。
        17. plan_diff.task_changes 表示任务级变化：
            - added：新增任务
            - removed：删除任务
            - modified：修改任务及具体字段变化
            - unchanged：未发生变化的任务
        18. 修改任务时，必须说明修改了哪个字段，以及修改前后的内容。
        19. 不得将 unchanged 中的任务描述为本次新增或修改。
        20. 如果没有任务级变化，不必重复罗列全部原有任务。
        21. 不得直接输出原始 JSON 或 task_id。
        22. 说明当前计划版本，并区分用户提出的修改和重新规划产生的路线变化。
        结构化计划：
        {response_payload}
        """

        response = await llm.ainvoke([
            SystemMessage(
                content="你是一个注重细节而可爱有趣的本地生活事务规划助手。"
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
            # 保留最终计划校验节点产生的业务状态
            "status": state.get(
                "status",
                "plan_needs_review",
            ),
        }
    return response_node
