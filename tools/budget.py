from decimal import Decimal

from langchain_core.tools import tool


@tool
def calculate_task_budget(
        costs:list[float],
        total_budget:float | None=None
)->dict:
    """计算生活事务的费用
      costs:
        用户提供或数据源明确返回的费用列表。
      total_budget:
        用户设定的总预算。
    """
    amounts=[Decimal(str(item))for item in costs]
    total_cost=sum(amounts,Decimal("0"))

    result ={
        "known_cost": float(total_cost),
        "budget": total_budget,
        "remaining_budget": None,
        "within_budget": None,
        "cost_source": "user_or_api"
    }
    if total_budget is not None:
        budget=Decimal(str(total_budget))
        remaining=budget-total_cost
        result["remaining_budget"]=float(remaining)
        result["within_budget"]=remaining>= 0

    return result
