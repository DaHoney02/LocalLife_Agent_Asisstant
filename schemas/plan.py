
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

    start_time: datetime
    end_time: datetime

    duration: int = Field(
        gt=0,
        description="任务预计耗时，单位分钟",
    )

    duration_is_estimated: bool = Field(
        default=False,
        description="是否使用默认耗时估算",
    )

    status: str = "planned"


class BudgetSummary(BaseModel):
    """计划预算汇总。"""

    model_config = ConfigDict(extra="forbid")

    total_budget: Decimal | None = Field(
        default=None,
        ge=0,
        description="用户设定的总预算",
    )

    known_cost: Decimal = Field(
        default=Decimal("0"),
        ge=0,
        description="目前已知的费用总额",
    )

    remaining_budget: Decimal | None = Field(
        default=None,
        description="剩余预算，预算未知时保持为空",
    )

    within_budget: bool | None = Field(
        default=None,
        description="是否在预算范围内，无法判断时保持为空",
    )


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
