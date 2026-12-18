
from decimal import Decimal, InvalidOperation
from typing import Any

def _to_decimal(value: Any) -> Decimal | None:
    """将费用转换为 Decimal；无效或未知费用返回 None。"""
    if value is None or value == "":
        return None

    try:
        amount = Decimal(str(value))
    except (InvalidOperation, TypeError, ValueError):
        return None

    if not amount.is_finite() or amount < 0:
        return None

    return amount

class BudgetService:
    """生活事务预算汇总服务。"""

    def calculate(
        self,
        tasks: list[dict[str, Any]],
        route_segments: list[dict[str, Any]],
        total_budget: Any = None,
    ) -> dict[str, Any]:

        task_cost = Decimal("0")
        transport_cost = Decimal("0")

        unknown_task_cost_count = 0
        unknown_transport_cost_count = 0

        # 1. 汇总任务费用
        for task in tasks:
            amount = _to_decimal(
                task.get("estimated_cost")
            )

            if amount is None:
                unknown_task_cost_count += 1
                continue

            task_cost += amount


        # 2. 汇总路线费用
        for segment in route_segments:
            route_status = segment.get("status", "available")

            # 不可用路线不能计入交通费用
            if route_status != "available":
                unknown_transport_cost_count += 1
                continue

            # 只统计最终选定的交通方案
            selected_option = segment.get("selected_option")

            if not selected_option:
                unknown_transport_cost_count += 1
                continue

            amount = _to_decimal(
                selected_option.get("cost")
            )

            if amount is None:
                unknown_transport_cost_count += 1
                continue

            transport_cost += amount

        # 3. 计算已知费用
        known_total = task_cost + transport_cost

        budget = _to_decimal(total_budget)

        remaining_budget = None
        within_budget = None

        if budget is not None:
            remaining_budget = budget - known_total
            within_budget = remaining_budget >= 0

        return {
            "task_cost": float(task_cost),
            "transport_cost": float(transport_cost),
            "known_cost": float(known_total),
            "total_budget": (
                float(budget) if budget is not None else None
            ),
            "remaining_budget": (
                float(remaining_budget)
                if remaining_budget is not None
                else None
            ),
            "within_budget": within_budget,
            "unknown_task_cost_count": unknown_task_cost_count,
            "unknown_transport_cost_count": unknown_transport_cost_count,
            "has_unknown_cost": (
                unknown_task_cost_count > 0
                or unknown_transport_cost_count > 0
            ),
        }
