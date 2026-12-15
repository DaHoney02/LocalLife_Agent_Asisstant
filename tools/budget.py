
from langchain_core.tools import tool

from services.budget_service import BudgetService


budget_service = BudgetService()


@tool
def calculate_task_budget(
    costs: list[float],
    total_budget: float | None = None,
) -> dict:
    """计算任务费用和预算余额。

    costs: 已知的任务费用列表。
    total_budget: 用户设定的总预算。
    """

    return budget_service.calculate(
        tasks=[
            {"estimated_cost": cost}
            for cost in costs
        ],
        route_segments=[],
        total_budget=total_budget,
    )
