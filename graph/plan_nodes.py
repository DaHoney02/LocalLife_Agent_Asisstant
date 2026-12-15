
from typing import Any

from services.planning_service import calculate_schedule
from services.budget_service import BudgetService
from services.validation_service import PlanValidationService


def create_finalize_plan_node():

    budget_service = BudgetService()
    validation_service = PlanValidationService()

    def finalize_plan_node(state: dict[str, Any]) -> dict[str, Any]:

        tasks = state.get("tasks", [])
        route_segments = state.get("route_segments", [])
        start_time = state.get("start_time")
        total_budget = state.get("total_budget")

        # 1. 生成时间安排
        schedule_result = {
            "schedule": [],
            "total_duration": 0,
            "validation_issues": [],
        }

        errors = []

        if tasks and start_time:
            try:
                schedule_result = calculate_schedule(
                    tasks=tasks,
                    start_time=start_time,
                )
            except (TypeError, ValueError, OverflowError) as exc:
                errors.append(f"时间安排生成失败：{exc}")
        elif tasks:
            errors.append("缺少开始时间，无法生成时间安排")

        schedule = schedule_result["schedule"]

        # 2. 预算计算
        budget_summary = budget_service.calculate(
            tasks=tasks,
            route_segments=route_segments,
            total_budget=total_budget,
        )

        # 3. 汇总前面节点产生的问题
        existing_warnings = list(
            state.get("non_blocking_warnings", [])
        )

        existing_warnings.extend(
            schedule_result.get("validation_issues", [])
        )

        existing_warnings.extend(errors)

        # 4. 计划校验
        validation_result = validation_service.validate(
            tasks=tasks,
            schedule=schedule,
            route_segments=route_segments,
            budget_summary=budget_summary,
            existing_warnings=existing_warnings,
        )

        # 5. 组装统一计划
        final_plan = {
            "tasks": tasks,
            "execution_order": state.get("execution_order", []),
            "schedule": schedule,
            "total_duration": schedule_result.get("total_duration", 0),
            "route_segments": route_segments,
            "budget_summary": budget_summary,
            "validation": validation_result,
        }

        return {
            "schedule": schedule,
            "budget_summary": budget_summary,
            "validation_issues": (
                validation_result["blocking_issues"]
            ),
            "non_blocking_warnings": (
                validation_result["warnings"]
            ),
            "final_plan": final_plan,
            "status": (
                "plan_ready"
                if validation_result["is_valid"]
                else "plan_needs_review"
            ),
        }

    return finalize_plan_node
