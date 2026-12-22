
from typing import Any

from schemas.plan import FinalPlan
from langchain_core.messages import AIMessage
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

        # 修改后的计划未通过校验时，恢复修改前的完整 State。
        if previous_plan and not plan_ready:
            edit_snapshot = state.get("edit_snapshot") or {}

            rollback_state = dict(edit_snapshot)

            # 兼容没有快照的旧状态，至少恢复原计划。
            rollback_state.setdefault("final_plan", previous_plan)

            return {
                **rollback_state,

                # 本次修改失败，清除快照，避免后续误用旧快照。
                "edit_snapshot": None,

                # 保留本次失败信息，方便定位问题。
                "errors": list(
                    dict.fromkeys(upstream_errors + errors)
                ),

                # 回到原计划的待确认状态。
                "awaiting_confirmation": True,
                "awaiting_user_input": False,
                "needs_replanning": False,
                "status": "awaiting_confirmation",

                # 不回滚本轮消息，向用户说明失败原因。
                "messages": [
                    AIMessage(
                        content=(
                            "本次修改未能通过校验，"
                            "已恢复修改前的完整计划。"
                            "你可以重新描述修改要求，或确认原计划。"
                        )
                    )
                ],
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



def _values_equal(left: Any, right: Any) -> bool:
    """比较可能包含 Decimal、datetime 和嵌套结构的数据。"""
    import json

    return json.dumps(
        left,
        ensure_ascii=False,
        sort_keys=True,
        default=str,
    ) == json.dumps(
        right,
        ensure_ascii=False,
        sort_keys=True,
        default=str,
    )


def _get_task_key(task: dict[str, Any], index: int) -> str:
    """
    优先使用稳定 task_id。
    兼容历史计划中没有 task_id 的任务。
    """
    task_id = task.get("task_id")

    if task_id:
        return f"id:{task_id}"

    # 旧计划没有 task_id 时，使用名称和类别作为兼容标识。
    # 相同名称和类别的重复任务仍需依靠 occurrence 区分。
    return f"legacy:{task.get('title', '')}:{task.get('category', '')}:{index}"


def _build_task_diff(
    previous_tasks: list[dict[str, Any]],
    current_tasks: list[dict[str, Any]],
) -> dict[str, list[dict[str, Any]]]:
    """按 task_id 对比任务新增、删除、修改和未变化情况。"""

    old_tasks = {
        _get_task_key(task, index): task
        for index, task in enumerate(previous_tasks)
    }
    new_tasks = {
        _get_task_key(task, index): task
        for index, task in enumerate(current_tasks)
    }

    added = []
    removed = []
    modified = []
    unchanged = []

    # 新增任务、修改任务和未变化任务
    for task_key, new_task in new_tasks.items():
        old_task = old_tasks.get(task_key)

        if old_task is None:
            added.append(new_task)
            continue

        changed_fields = []

        # task_id 是身份标识，不参与业务字段比较。
        fields = (
            "title",
            "category",
            "keyword",
            "location",
            "estimated_dur",
            "deadline",
            "priority",
            "estimated_cost",
            "status",
        )

        for field in fields:
            old_value = old_task.get(field)
            new_value = new_task.get(field)

            if not _values_equal(old_value, new_value):
                changed_fields.append({
                    "field": field,
                    "before": old_value,
                    "after": new_value,
                })

        if changed_fields:
            modified.append({
                "task_id": new_task.get("task_id"),
                "title": new_task.get("title"),
                "changes": changed_fields,
            })
        else:
            unchanged.append({
                "task_id": new_task.get("task_id"),
                "title": new_task.get("title"),
            })

    # 删除任务
    for task_key, old_task in old_tasks.items():
        if task_key not in new_tasks:
            removed.append(old_task)

    return {
        "added": added,
        "removed": removed,
        "modified": modified,
        "unchanged": unchanged,
    }


def _build_plan_diff(
    previous: dict[str, Any],
    current: dict[str, Any],
) -> dict[str, Any]:
    """生成计划字段级和任务级差异。"""

    diff = {
        "added": [],
        "removed": [],
        "modified": [],
        "unchanged": [],
        "task_changes": {
            "added": [],
            "removed": [],
            "modified": [],
            "unchanged": [],
        },
    }

    # 兼容旧计划预算字段。
    old_budget = (
        previous.get("budget_summary")
        or previous.get("budget")
        or {}
    )

    # 当前计划的预算限制与实际费用分别处理。
    old_values = {
        "start_location": previous.get("start_location"),
        "start_time": previous.get("start_time"),
        "end_location": previous.get("end_location"),
        "total_budget": old_budget.get("total_budget"),
    }

    new_values = {
        "start_location": current.get("start_location"),
        "start_time": current.get("start_time"),
        "end_location": current.get("end_location"),
        "total_budget": current.get("total_budget"),
    }

    # 计划基本字段差异
    for field, new_value in new_values.items():
        old_value = old_values.get(field)

        if _values_equal(old_value, new_value):
            diff["unchanged"].append({
                "field": field,
                "value": new_value,
            })
        elif old_value is None:
            diff["added"].append({
                "field": field,
                "value": new_value,
            })
        elif new_value is None:
            diff["removed"].append({
                "field": field,
                "value": old_value,
            })
        else:
            diff["modified"].append({
                "field": field,
                "before": old_value,
                "after": new_value,
            })

    # 任务级差异
    diff["task_changes"] = _build_task_diff(
        previous.get("tasks", []),
        current.get("tasks", []),
    )

    return diff
