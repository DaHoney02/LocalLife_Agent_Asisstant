from datetime import datetime
from decimal import Decimal
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

# 生活任务类别
TaskCategory=Literal[
    "shopping",
    "delivery",
    "medicine",
    "repair",
    "laundry",
    "food",
    "service",
    "other"
]
# 生活任务状态
TaskStatus=Literal[
    "pending",
    "planned",
    "in_progress",
    "completed",
    "cancelled"
]

class LifeTask(BaseModel):
    """单个生活事务"""
    model_config=ConfigDict(
        extra="forbid",
        str_strip_whitespace=True
    )
    task_id:str | None=None
    title:str=Field(
        description="任务名称"
    )
    category:TaskCategory=Field(
        description="任务类别"
    )
    keyword:str=Field(
        description="搜索附近服务时使用的关键词"
    )
    location:str|None=Field(
        default=None,
        description="任务相关地点"
    )
    estimated_dur:int=Field(
        default=30,
        ge=5,le=480,
        description="预计耗时，单位分钟"
    )
    deadline:datetime |None=Field(
        default=None,
        description="任务截止时间"
    )

    priority:int=Field(
        default=3,ge=1,le=5,description="优先级，1最高，5最低"
    )
    estimated_cost:Decimal | None=Field(
        default=None,ge=0,description="预计费用，未知保持为空"
    )
    status:TaskStatus="pending"

class TaskExtractionResult(BaseModel):
    """从用户自然语言提取出的任务集合"""
    model_config = ConfigDict(extra="forbid")
    tasks:list[LifeTask]=Field(
        default_factory=list,
        description="识别出的生活任务列表,没有生活事务时返回空列表"
    )
    preserve_task_order:bool=Field(
        default=True,
        description=(
            "用户是否明确要求按照特定顺序执行任务。"
            "例如先买菜再取快递、最后去药店，返回true；"
            "如果只是罗列多个任务且没有明确顺序要求，返回false。"
        )
    )
    assistant_reply:str | None=Field(
        default=None,
        description=(
            "当用户输入不属于生活事务规划，"
            "例如问候、身份询问、能力询问或普通聊天时，"
            "生成简短自然的中文回复；"
            "如果存在生活事务任务，则返回null"
        )
    )

    start_location: str | None = Field(
        default=None,
        description="任务执行的起始位置"
    )

    start_time: datetime | None = Field(
        default=None,
        description="任务开始时间"
    )

    total_budget: Decimal | None = Field(
        default=None,
        ge=0,
        description="总预算"
    )

    additional_constraints: list[str] = Field(
        default_factory=list,
        description="其他约束条件"
    )
    end_location: str | None = Field(
        default=None,
        description=(
            "用户完成所有生活事务后的最终目的地。"
            "例如回家、去公司、前往某个指定地址。"
            "用户没有明确指定时必须返回null，不能默认返回起点。"
        ),
    )
    end_location_address: str | None = Field(
        default=None,
        description=(
            "最终目的地的具体地理地址。"
            "只有用户明确提供了可用于地图地理编码的地址时才填写。"
            "例如深圳市南山区科技园某路某号。"
            "用户只说回家、去公司等意图，但没有提供具体地址时返回null。"
            "不得虚构、推测或从其他用户信息中猜测地址。"
        ),
    )



class PlanEditIntent(BaseModel):
    """用户对当前待确认计划的修改意图。"""

    model_config = ConfigDict(extra="forbid")

    action: Literal[
        "modify",
        "replan",
        "unknown",
    ] = Field(
        description="局部修改、整体重新规划或无法判断"
    )

    targets: list[
        Literal[
            "tasks",
            "start_time",
            "start_location",
            "end_location",
            "budget",
            "constraints",
            "all",
        ]
    ] = Field(
        default_factory=list,
        description="本轮用户要求修改的全部字段，允许同时修改多个字段"
    )

    instruction: str = Field(
        default="",
        max_length=1000,
        description="保留用户本轮提出的完整修改要求"
    )
    # Values are applied only for targets named above; null means explicitly clear.
    values: dict[str, Any] = Field(default_factory=dict)
    clear_fields: list[str] = Field(default_factory=list)
