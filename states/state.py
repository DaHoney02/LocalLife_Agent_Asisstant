from typing import TypedDict, Annotated, NotRequired, Any

from langgraph.graph.message import add_messages

class PublicState(TypedDict):

    # 对话消息
    messages: Annotated[list, add_messages]
    # 原始用户需求
    user_request: NotRequired[str]
    # 提取后的结构化任务
    tasks: NotRequired[list[dict[str, Any]]]
    # 起始位置
    start_location: NotRequired[str | None]
    # 用户指定的最终目的地
    end_location: NotRequired[str | None]
    # 最终目的地路线
    final_route: NotRequired[dict[str, Any] | None]
    # 开始时间
    start_time: NotRequired[str | None]
    # 总预算
    total_budget: NotRequired[str | None]
    # 其他约束
    constraints: NotRequired[list[str]]
    # 地点搜索结果
    place_candidates: NotRequired[list[dict[str, Any]]]
    # 每项任务的 POI 搜索状态
    place_search_results: NotRequired[list[dict[str, Any]]]
    # 最终任务执行顺序
    execution_order: NotRequired[list[dict[str, Any]]]
    # 路线信息
    route_segments: NotRequired[list[dict[str, Any]]]
    # 最终生活事务计划
    final_plan: NotRequired[dict[str, Any]]
    # 校验问题
    validation_issues: NotRequired[list[str]]
    # 是否需要用户补充信息
    needs_clarification: NotRequired[bool]
    # 是否需要用户确认
    needs_confirmation: NotRequired[bool]
    # 当前工作流状态
    status: NotRequired[str]
    # 错误信息
    errors: NotRequired[list[str]]
    # 信息完整性检查
    missing_fields: NotRequired[list[str]]
    # 需要用户回答的问题
    clarification_questions: NotRequired[list[str]]
    # 非阻断性提示
    non_blocking_warnings: NotRequired[list[str]]

    # 是否等待用户补充信息
    awaiting_user_input: NotRequired[bool]

    # 总交通耗时
    total_travel_minutes: NotRequired[float]

    # 时间安排
    schedule: NotRequired[list[dict[str, Any]]]
    # 预算汇总
    budget_summary: NotRequired[dict[str, Any]]
    # 起点经纬度
    start_coordinate: NotRequired[str]
    # 起点城市编码
    start_city_code: NotRequired[str]
    # 是否必须保留用户指定的任务顺序
    preserve_task_order: NotRequired[bool]

    # 最终目的地的具体地址
    end_location_address: NotRequired[str | None]
    # P3 人工确认状态，仅在当前会话生效
    awaiting_confirmation: NotRequired[bool]
    pending_action: NotRequired[str | None]
    pending_edit: NotRequired[str | None]
    session_id: NotRequired[str]
    saved_plan_id: NotRequired[str | None]

    # 计划修改前的完整快照
    previous_plan: NotRequired[dict[str, Any] | None]

    # 本轮修改意图
    edit_intent: NotRequired[dict[str, Any] | None]

    # 本轮被修改的字段
    edited_fields: NotRequired[list[str]]

    # 是否需要重新规划
    needs_replanning: NotRequired[bool]
    # 计划修改前的完整 State 快照
    edit_snapshot: NotRequired[dict[str, Any] | None]
    # 当前计划版本
    plan_version: NotRequired[int]
    plan_diff: NotRequired[dict[str, Any]]
    base_saved_plan_id: NotRequired[str | None]




"""
TypedDict:
    来自typing模块，用于定义具有特定字段和类型的字典。
    它允许你明确指定字典中每个字段的名称和类型，类似于定义一个类，但更轻量级。
Annotated:
    来自typing模块，用于为字段添加额外的元数据（注解）。
    它允许你在类型注解的基础上附加其他信息，这些信息可以被工具或框架使用。
add_messages:
    来自langgraph.graph.message模块，是一个函数或工具，用于处理消息列表。

PublicState类
PublicState是一个类型化字典（TypedDict），用于表示一个包含消息列表的状态对象。
字段：
    messages:
        类型为list，表示一个消息列表。
        使用 Annotated对messages字段进行了注解，附加了add_messages函数。
        这意味着messages字段不仅是一个普通的列表，还带有额外的元数据或行为(由add_messages提供)。
        例如，add_messages可能用于在向messages 列表中添加消息时执行某些操作（如验证、格式化或记录）。
"""
