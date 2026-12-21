
from datetime import datetime
from decimal import Decimal
from typing import Any

from pydantic import BaseModel, ConfigDict, Field


class ScheduleItem(BaseModel):
    """单个任务的时间安排。"""

    model_config = ConfigDict(extra="forbid")

    task_id: str | None = None
    title: str
    category: str = "other"

    # 到达任务地点前的交通安排
    travel_start_time: datetime | None = None
    travel_end_time: datetime | None = None
    travel_duration_before: float = Field(
        default=0,
        ge=0,
        description="当前任务前的交通耗时，单位分钟",
    )
    task_index: int | None = None

    start_time: datetime
    end_time: datetime

    duration: int = Field(
        gt=0,
        description="任务预计耗时，单位分钟",
    )

    duration_is_estimated: bool = False
    status: str = "planned"


class BudgetSummary(BaseModel):
    """计划预算汇总。"""

    model_config = ConfigDict(extra="forbid")

    total_budget: Decimal | None = Field(default=None, ge=0)
    task_cost: Decimal = Field(default=Decimal("0"), ge=0)
    transport_cost: Decimal = Field(default=Decimal("0"), ge=0)
    known_cost: Decimal = Field(default=Decimal("0"), ge=0)

    remaining_budget: Decimal | None = None
    within_budget: bool | None = None

    unknown_task_cost_count: int = 0
    unknown_transport_cost_count: int = 0
    has_unknown_cost: bool = False

class PlanValidation(BaseModel):
    """最终计划校验结果。"""

    model_config = ConfigDict(extra="forbid")

    is_valid: bool
    blocking_issues: list[str] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    route_chain_available:bool=True

class FinalPlan(BaseModel):
    """
    本地生活事务最终计划。

    各节点逐步填充任务、地点、路线、时间和预算信息。
    """

    model_config = ConfigDict(extra="forbid")

    summary: str = Field(
        default="生活事务计划",
        description="计划摘要",
    )

    start_location: str | None = None

    start_time: datetime | None = None

    tasks: list[dict[str, Any]] = Field(
        default_factory=list,
        description="结构化生活任务",
    )

    execution_order: list[dict[str, Any]] = Field(
        default_factory=list,
        description="任务执行顺序",
    )

    place_candidates: list[dict[str, Any]] = Field(
        default_factory=list,
        description="任务对应的地点候选",
    )

    route_segments: list[dict[str, Any]] = Field(
        default_factory=list,
        description="任务之间的交通路线",
    )

    schedule: list[ScheduleItem] = Field(
        default_factory=list,
        description="任务时间安排",
    )

    total_duration: float | None = Field(
        default=None,
        ge=0,
        description="计划总耗时，单位分钟",
    )

    budget: BudgetSummary = Field(
        default_factory=BudgetSummary,
    )

    validation_issues: list[str] = Field(
        default_factory=list,
        description="计划校验问题",
    )

    warnings: list[str] = Field(
        default_factory=list,
        description="非阻断性提示",
    )

    budget_summary: BudgetSummary = Field(
        default_factory=BudgetSummary
    )

    validation: PlanValidation = Field(
        default_factory=lambda: PlanValidation(is_valid=False)
    )

    # 用户最终目的地
    end_location: str | None = None

    # 最后一段交通路线
    final_route: dict[str, Any] | None = None

    # 最终目的地时间安排
    final_travel: dict[str, Any] | None = None

    plan_version: int = 1
    plan_diff: dict[str, Any] = Field(default_factory=dict)



