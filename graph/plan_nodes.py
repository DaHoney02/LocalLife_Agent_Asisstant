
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
        start_time = state.get("start_time")
        total_budget = state.get("total_budget")

        # 1. 生成时间安排
        schedule_result = {
            "schedule": [],
            "total_duration": 0,
            "validation_issues": [],
            "warnings": [],
        }

        errors = []

        if tasks and start_time:
            try:
                schedule_result = calculate_schedule(
                    tasks=tasks,
                    start_time=start_time,
                    preserve_order=True,
                    route_segments=route_segments,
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
        warnings = list(state.get("non_blocking_warnings", []))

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
        )

        # 5. 组装最终数据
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
        }

        # 6. Pydantic 统一校验
        final_plan = FinalPlan.model_validate(
            final_plan_data
        ).model_dump(mode="json")

        # 7. 返回 LangGraph State 更新
        return {
            "schedule": schedule,
            "budget_summary": budget_summary,
            "validation_issues": validation_result["blocking_issues"],
            "non_blocking_warnings": validation_result["warnings"],
            "final_plan": final_plan,
            "status": (
                "plan_ready"
                if validation_result["is_valid"]
                else "plan_needs_review"
            ),
        }

    return finalize_plan_node
