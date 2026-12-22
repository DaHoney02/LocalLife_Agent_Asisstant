
from typing import Any

from schemas.plan import FinalPlan

from services.planning_service import calculate_schedule
from services.budget_service import BudgetService
from services.validation_service import PlanValidationService


def create_finalize_plan_node():

    budget_service = BudgetService()
    validation_service = PlanValidationService()

    def finalize_plan_node(state: dict[str, Any]) -> dict[str, Any]:
        """整合时间、预算和校验结果，生成最终计划。"""

        tasks = state.get("tasks", [])
        route_segments = state.get("route_segments", [])
        place_candidates = state.get("place_candidates", [])
        execution_order = state.get("execution_order", [])
        end_location = state.get("end_location")
        final_route = state.get("final_route")

        start_time = state.get("start_time")
        total_budget = state.get("total_budget")

        # 保留上游节点的错误和状态信息
        upstream_errors = list(state.get("errors", []))
        upstream_warnings = list(
            state.get("non_blocking_warnings", [])
        )

        upstream_status = state.get("status", "")

        # 1. 生成时间安排
        schedule_result = {
            "schedule": [],
            "total_duration": 0,
            "task_duration_total": 0,
            "travel_duration_total": 0,
            "final_travel": None,
            "route_chain_available": True,
            "validation_issues": [],
            "warnings": [],
        }

        errors = []

        if tasks and start_time:
            try:
                schedule_result = calculate_schedule(
                    tasks=tasks,
                    start_time=start_time,
                    preserve_order=state.get("preserve_task_order", True),
                    route_segments=route_segments,
                    execution_order=execution_order
                )
            except (TypeError, ValueError, OverflowError) as exc:
                errors.append(f"时间安排生成失败：{exc}")

        elif tasks:
            errors.append("缺少开始时间，无法生成时间安排")

        schedule = schedule_result["schedule"]

        # 2. 计算预算
        budget_summary = budget_service.calculate(
            tasks=tasks,
            route_segments=route_segments,
            total_budget=total_budget,
        )

        # 3. 合并前序节点的提示
        # 合并所有阶段产生的问题
        warnings = list(upstream_warnings)

        warnings.extend(upstream_errors)
        warnings.extend(schedule_result.get("warnings", []))
        warnings.extend(schedule_result.get("validation_issues", []))
        warnings.extend(errors)

        warnings = list(dict.fromkeys(warnings))


        # 4. 执行计划校验
        validation_result = validation_service.validate(
            tasks=tasks,
            schedule=schedule,
            route_segments=route_segments,
            budget_summary=budget_summary,
            existing_warnings=warnings,
            execution_order=execution_order,
            end_location=end_location,
            final_route=final_route,
        )

        # 检查是否存在没有匹配地点的任务
        matched_task_indexes = {
            item.get("task_index")
            for item in place_candidates
            if item.get("task_index") is not None
        }

        missing_place_tasks = [
            task.get("title", "未命名任务")
            for index, task in enumerate(tasks)
            if index not in matched_task_indexes
        ]

        for task_title in missing_place_tasks:
            warnings.append(
                f"任务「{task_title}」尚未匹配到具体地点"
            )

        # 检查上游业务是否发生失败
        upstream_failed = (
            upstream_status in {
                "failed",
                "places_not_found",
                "route_unavailable",
            }
            or bool(upstream_errors)
            or bool(errors)
            or bool(missing_place_tasks)
            or not schedule_result.get("route_chain_available",True)
        )

        warnings = list(dict.fromkeys(warnings))

        # 5. 组装最终数据
        previous_plan = state.get("previous_plan") or {}
        plan_version = int(state.get("plan_version", 0) or 0) + 1
        plan_diff = _build_plan_diff(previous_plan, {
            "tasks": tasks,
            "start_location": state.get("start_location"),
            "start_time": start_time,
            "end_location": end_location,
            "total_budget": (budget_summary or {}).get("total_budget"),
            "place_candidates": place_candidates,
            "route_segments": route_segments,
        }) if previous_plan else {}
        final_plan_data = {
            "summary": "本地生活事务计划",
            "start_location": state.get("start_location"),
            "start_time": start_time,

            "tasks": tasks,
            "execution_order": state.get("execution_order", []),

            "place_candidates": state.get("place_candidates", []),
            "route_segments": route_segments,

            "schedule": schedule,
            "total_duration": schedule_result.get(
                "total_duration", 0
            ),

            # 兼容旧字段，同时统一预算数据
            "budget": budget_summary,
            "budget_summary": budget_summary,

            # 保留完整校验信息
            "validation_issues": validation_result["blocking_issues"],
            "warnings": validation_result["warnings"],
            "validation": validation_result,
            "end_location": end_location,
            "final_route": final_route,
            "final_travel": schedule_result.get("final_travel"),
            "plan_version": plan_version,
            "plan_diff": plan_diff,
        }

        # 6. Pydantic 统一校验
        final_plan = FinalPlan.model_validate(
            final_plan_data
        ).model_dump(mode="json")

        # 7. 返回 LangGraph State 更新
        # 只有业务流程和最终校验均正常，才能标记为可用计划
        plan_ready = (
                validation_result["is_valid"]
                and schedule_result.get("route_chain_available", True)
                and validation_result.get("route_chain_available", True)
                and not upstream_failed
        )

        # A failed edit returns the previous valid version to the conversation.
        if previous_plan and not plan_ready:
            return {
                "final_plan": previous_plan,
                "awaiting_confirmation": True,
                "status": "awaiting_confirmation",
                "errors": upstream_errors + errors,
                "messages": [{
                    "role": "assistant",
                    "content": "本次修改未能通过校验，原计划已保留。请调整修改要求后重试，或确认原计划。",
                }],
            }

        return {
            "schedule": schedule,
            "budget_summary": budget_summary,
            "validation_issues": validation_result["blocking_issues"],
            "non_blocking_warnings": list(
                dict.fromkeys(
                    validation_result["warnings"] + warnings
                )
            ),
            "final_plan": final_plan,
            # 保留上游错误，避免后续节点丢失错误信息
            "errors": upstream_errors + errors,
            "status": (
                "plan_ready"
                if plan_ready
                else "plan_needs_review"
            ),
            "plan_version": plan_version,
            "plan_diff": plan_diff,
        }

    return finalize_plan_node


def _build_plan_diff(previous: dict, current: dict) -> dict[str, list[dict]]:
    """Create a compact field diff for the user's second confirmation."""
    diff = {"added": [], "removed": [], "modified": [], "unchanged": []}
    fields = (
        "start_location", "start_time", "end_location", "total_budget",
        "tasks", "place_candidates", "route_segments",
    )
    for field in fields:
        old = (
            (previous.get("budget_summary") or {}).get("total_budget")
            if field == "total_budget" else previous.get(field)
        )
        new = current.get(field)
        if old == new:
            diff["unchanged"].append({"field": field, "value": new})
        elif old is None:
            diff["added"].append({"field": field, "value": new})
        elif new is None:
            diff["removed"].append({"field": field, "value": old})
        else:
            diff["modified"].append({"field": field, "before": old, "after": new})
    return diff
