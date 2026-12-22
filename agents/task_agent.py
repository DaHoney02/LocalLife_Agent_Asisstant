from datetime import datetime
from typing import Any
import json
from uuid import uuid4
from copy import deepcopy

from langchain_core.language_models import BaseChatModel
from langchain_core.messages import SystemMessage, HumanMessage, AIMessage

from schemas.task import TaskExtractionResult, PlanEditIntent, LifeTask, TaskEditOperation
from services.validation_service import InformationCheckService
from utils.token_tracker import log_token_usage
import logging

logger = logging.getLogger(__name__)

# 计划修改前需要保护的 State 字段。
# 新增会影响计划输入或规划结果的字段时，应同步更新这里。
PLAN_EDIT_SNAPSHOT_FIELDS = (
    # 用户输入和约束
    "tasks",
    "start_location",
    "end_location",
    "end_location_address",
    "start_time",
    "total_budget",
    "constraints",
    "preserve_task_order",

    # 地点与路线规划结果
    "place_candidates",
    "place_search_results",
    "execution_order",
    "route_segments",
    "final_route",

    # 时间、预算和校验结果
    "schedule",
    "budget_summary",
    "start_coordinate",
    "start_city_code",
    "total_travel_minutes",
    "validation_issues",
    "errors",
    "non_blocking_warnings",

    # 计划版本和修改上下文
    "final_plan",
    "previous_plan",
    "plan_version",
    "plan_diff",
    "base_saved_plan_id",
    "pending_edit",
    "edit_intent",
    "edited_fields",
    "needs_replanning",

    # 工作流状态
    "awaiting_confirmation",
    "awaiting_user_input",
    "status",
)


def create_plan_edit_snapshot(
    state: dict[str, Any],
) -> dict[str, Any]:
    """深拷贝计划修改前需要保护的 State 字段。"""

    defaults = {
        "tasks": [],
        "constraints": [],
        "preserve_task_order": True,

        "place_candidates": [],
        "place_search_results": [],
        "execution_order": [],
        "route_segments": [],
        "schedule": [],
        "budget_summary": {},

        "total_travel_minutes": 0,
        "validation_issues": [],
        "errors": [],
        "non_blocking_warnings": [],

        "final_plan": {},
        "previous_plan": None,
        "plan_version": 0,
        "plan_diff": {},

        "pending_edit": None,
        "edit_intent": None,
        "edited_fields": [],
        "needs_replanning": False,

        "awaiting_confirmation": True,
        "awaiting_user_input": False,
        "status": "awaiting_confirmation",
    }

    return {
        field: deepcopy(
            state.get(field, defaults.get(field))
        )
        for field in PLAN_EDIT_SNAPSHOT_FIELDS
    }

class TaskExtractionAgent:
    """
    生活事务任务提取Agent

    负责：
    1.接收用户自然语言需求
    2.识别生活事务
    3.提取任务约束
    4.使用pydantic进行结构化输出校验
    """

    def __init__(self,llm:BaseChatModel):
        self.llm=llm
        #使用模型的with_structured_output结构化输出能力
        self.structured_llm=llm.with_structured_output(
            TaskExtractionResult,
            method="function_calling",
            include_raw=True
        )

        # 计划修改意图识别模型
        self.edit_intent_llm = llm.with_structured_output(
            PlanEditIntent,
            method="function_calling",
            include_raw=True,
        )
    def _build_system_prompt(self)->str:
        """构造任务提取提示词"""
        # 注入带时区的时间，方便辨认“今天、昨天、周三等等输入”
        current_time=datetime.now().astimezone().isoformat()
        return  f"""
你是一名专业而有趣的独居生活事务任务提取助手。

你的唯一职责是：
将用户的自然语言需求转换为结构化的生活事务数据
当前时间：{current_time}

一、支持的任务类别
1.shopping:购物采购
2.delivery：快递取件
3.medicine：药品购药
4.repair:家庭维修
5.laundry:洗衣服务
6.food：餐饮需求
7.service:其他生活服务
8.other:其他事务

二、提取规则
1.意向独立的生活事务对应一个任务
2.不要把多个独立事务合并为一个任务
3.title使用简洁、明确的中文名称
4.keyword应当适合用于地图POI搜索
5.estimated_dur使用分钟
6.priority范围1-5，数字越小优先级越高
7.deadline只有在用户明确提供截止时间才填写
8.estimated_cost只有用户明确提供费用时才填写
9.用户没有提供的信息必须保留null
10.不得虚构用户的位置、预算、时间和费用
11.total_budget表示用户对整组任务设置的总预算
12.additional_constraints保存用户提出的其他要求
13. end_location表示所有生活事务完成后的最终目的地。
14. 只有用户明确提出回家、去公司或前往某个地点时才填写。
15. 用户没有指定最终目的地时必须返回null。
16. 不得将start_location自动复制为end_location。
17. end_location表示用户最终目的地的意图。
18. end_location_address表示可以实际用于地图地理编码的具体地址。
19. 用户只说回家、去公司、回宿舍等，但没有提供地址时，
    end_location可以填写对应意图，end_location_address必须为null。
20. 只有用户明确给出具体地点或地址时，
    才填写end_location_address。
21. 不得把start_location当作end_location_address。

三、任务拆解示例
下班后先买菜，再取快递，最后去药店买药。

应该识别为三个独立任务：

- 购买食材，category=shopping
- 取快递，category=delivery
- 购买药品，category=medicine

四、任务时间规则
1. 区分任务开始时间、任务截止时间和任务预计耗时。
2. 用户只说下班时间时，不要自动认定为任务开始时间。
3. 相对时间可以根据当前时间理解，但必须避免无依据地推断。
4. 如果时间表达存在歧义，保留为空，并在 additional_constraints 中记录需要确认的内容。

五、输出要求

严格按照提供的数据结构返回结果。


六、多轮对话规则

1. 当前用户输入是本轮最重要的信息。
2. 历史对话只用于补充理解，不能将旧需求当作本轮新需求。
3. 如果用户是在补充此前任务的信息，需要结合历史信息理解。
4. 如果用户明确修改之前的要求，以最新要求为准。
5. 不要因为用户本轮只提供了一个地点或时间，
   就丢弃历史对话中的其他有效任务。
6. 对无法确定的信息继续保留为空，不得自行推断。

七、普通对话处理规则

1. 如果用户输入属于普通聊天、问候、身份询问、
   能力询问或一般知识问题，不应强行提取生活事务。
2. 此时 tasks 必须返回空列表。
3. assistant_reply 必须生成简短、自然、准确的中文回复。
4. 如果用户输入包含明确的生活事务，
   则正常提取 tasks，assistant_reply 返回 null。
5. 不得将普通聊天错误识别为购物、维修、
   取件等生活事务。
   
八、任务执行顺序识别

1. 如果用户明确使用“先……再……”
   “然后……”“最后……”等表达指定任务顺序，
   preserve_task_order 返回 true。

2. 如果用户只是列举多个生活事务，
   没有明确要求执行顺序，
   preserve_task_order 返回 false。

3. 不得仅根据任务在句子中的出现顺序，
   就认定用户要求固定执行顺序。

4. 如果用户提出“必须先完成某任务”
   “某任务结束后才能进行另一任务”等要求，
   必须保留顺序约束。

5. 无法判断时，默认返回 true，
   优先保证用户原始意图不被改变。
"""

    def classify_edit(
            self,
            user_request: str,
            conversation_context: str | None = None,
    ) -> PlanEditIntent:
        """识别用户对当前待确认计划的操作意图。"""

        if not user_request or not user_request.strip():
            raise ValueError("修改内容不能为空")

        system_prompt = """
    你是本地生活计划修改意图识别器。

    你的任务是识别用户对当前待确认计划的修改要求。

    一、action 类型

    1. modify：用户希望修改当前计划中的部分内容。
    2. replan：用户明确要求重新生成整份计划。
    3. unknown：无法判断用户是否在修改计划。

    二、target 类型

    1. tasks：增加、删除、替换或调整生活事务。
    2. start_time：修改出发时间。
    3. start_location：修改出发地点。
    4. end_location：修改最终目的地。
    5. budget：修改总预算。
    6. constraints：修改其他约束。
    7. all：重新规划整份计划。

    三、识别规则

    - “预算改成300元”：action=modify，targets=["budget"]。
    - “把出发时间改成下午三点”：action=modify，targets=["start_time"]。
    - “增加一个咖啡店”：action=modify，targets=["tasks"]。
    - “预算改成300元，下午三点出发”：
      action=modify，targets=["budget", "start_time"]。
    - “删除药店任务，并增加一个咖啡馆”：
      action=modify，targets=["tasks"]。
    - “重新规划一份完整计划”：
      action=replan，targets=["all"]。

    四、任务级操作规则

    1. 对于增加、删除、修改任务的要求，
       必须根据当前计划上下文识别目标任务。
    2. 修改或删除现有任务时，必须使用上下文中对应的 task_id。
    3. 新增任务时，由程序生成 task_id，不得自行指定。
    4. 不得修改用户没有提出修改的任务。
    5. 用户没有明确说明目标任务且无法唯一判断时，
       不得随意选择任务。

    五、其他规则

    1. 不得遗漏用户明确提出的修改目标。
    2. 不得自行增加用户没有提出的修改。
    3. targets 允许同时包含多个字段。
    4. 如果 action 为 replan，targets 必须包含 all。
    5. instruction 必须保留用户原始修改要求。
    6. 普通聊天、确认和取消不属于计划修改。
    7. 无法确定修改目标时返回 unknown。

    严格按照结构化数据格式输出。
    """

        messages = [
            SystemMessage(content=system_prompt),
        ]

        if conversation_context:
            messages.append(
                SystemMessage(
                    content=(
                        "以下是当前待修改计划的上下文，"
                        "请结合其中的任务 ID 和任务信息识别修改目标：\n"
                        f"{conversation_context}"
                    )
                )
            )

        messages.append(HumanMessage(content=user_request))

        result = self.edit_intent_llm.invoke(messages)

        raw_response = result.get("raw")

        if raw_response is not None:
            log_token_usage(
                node_name="classify_edit",
                model_name=(
                        getattr(self.llm, "model_name", None)
                        or getattr(self.llm, "model", "unknown")
                ),
                response=raw_response,
            )

        if result.get("parsing_error") is not None:
            raise ValueError("修改意图识别失败")

        parsed = result.get("parsed")

        if parsed is None:
            raise ValueError("没有识别出有效的修改意图")

        if not isinstance(parsed, PlanEditIntent):
            parsed = PlanEditIntent.model_validate(parsed)

        if parsed.action == "modify" and not parsed.targets:
            raise ValueError("没有识别出具体的修改字段")

        if parsed.action == "replan" and "all" not in parsed.targets:
            parsed.targets = ["all"]

        return parsed

    def extract(self,user_request:str,conversation_context:str |None=None)->TaskExtractionResult:
        """将自然语言转换为结构化生活任务"""
        if not user_request or not user_request.strip():
            raise  ValueError("用户需求不能为空")

        messages = [
            SystemMessage(
                content=self._build_system_prompt()
            )
        ]

        if conversation_context:
            messages.append(
                SystemMessage(
                    content=(
                        "以下是此前对话中仍然有效的信息，"
                        "仅用于理解用户本轮补充或修改的内容。"
                        "如果本轮要求与历史信息冲突，以本轮要求为准。\n\n"
                        f"{conversation_context}"
                    )
                )
            )

        messages.append(
            HumanMessage(
                content=user_request
            )
        )

        result = self.structured_llm.invoke(messages)

        # 1. 获取原始模型响应
        raw_response = result.get("raw")

        # 2. 记录任务提取阶段的 Token 用量
        if raw_response is not None:
            log_token_usage(
                node_name="extract_tasks",
                model_name=(
                        getattr(self.llm, "model_name", None)
                        or getattr(self.llm, "model", "unknown")
                ),
                response=raw_response,
            )

        # 3. 检查结构化输出解析结果
        parsing_error = result.get("parsing_error")
        if parsing_error is not None:
            raise ValueError(
                f"任务结构化输出解析失败：{parsing_error}"
            )

        parsed_result = result.get("parsed")

        if parsed_result is None:
            raise ValueError("模型未返回有效的结构化任务数据")

        # 4. 确保返回 Pydantic 对象
        if not isinstance(parsed_result, TaskExtractionResult):
            parsed_result = TaskExtractionResult.model_validate(
                parsed_result
            )

        return parsed_result


def reset_planning_outputs() -> dict[str, Any]:
    """清理依赖任务、地点和路线的旧规划结果。"""
    return {
        "place_candidates": [],
        "place_search_results": [],
        "execution_order": [],
        "route_segments": [],
        "schedule": [],
        "budget_summary": {},
        "final_route": None,
        "start_coordinate": None,
        "start_city_code": None,
        "total_travel_minutes": 0,
        "validation_issues": [],
        "errors": [],
        "non_blocking_warnings": [],
        "final_plan": {},
    }


def build_plan_edit_context(state: dict[str, Any]) -> str:
    """构建当前计划上下文，避免修改时丢失原有任务和约束。"""

    current_plan = {
        "tasks": state.get("tasks", []),
        "start_location": state.get("start_location"),
        "start_time": state.get("start_time"),
        "total_budget": state.get("total_budget"),
        "constraints": state.get("constraints", []),
        "preserve_task_order": state.get(
            "preserve_task_order", True
        ),
        "end_location": state.get("end_location"),
        "end_location_address": state.get(
            "end_location_address"
        ),
    }

    return (
        "以下是用户当前待修改的完整计划信息。\n"
        "请以此为基础执行用户本轮修改。\n"
        "没有明确要求修改的字段必须保留。\n"
        "如果用户只修改预算，不得删除原有任务。\n"
        "如果用户只修改时间，不得改变原有地点。\n"
        "如果用户增加或删除任务，必须保留其他任务。\n\n"
        + json.dumps(
            current_plan,
            ensure_ascii=False,
            default=str,
        )
    )

def merge_edit_result(state, result, targets):
    """根据修改目标合并计划字段。"""

    updated = {}

    if "all" in targets or "tasks" in targets:
        updated["tasks"] = [
            task.model_dump(mode="json")
            for task in result.tasks
        ]
        updated["preserve_task_order"] = result.preserve_task_order

    if "all" in targets or "start_location" in targets:
        updated["start_location"] = result.start_location

    if "all" in targets or "start_time" in targets:
        updated["start_time"] = (
            result.start_time.isoformat()
            if result.start_time else None
        )

    if "all" in targets or "budget" in targets:
        updated["total_budget"] = (
            str(result.total_budget)
            if result.total_budget is not None else None
        )

    if "all" in targets or "constraints" in targets:
        updated["constraints"] = result.additional_constraints

    if "all" in targets or "end_location" in targets:
        updated["end_location"] = result.end_location
        updated["end_location_address"] = result.end_location_address

    return updated

def extract_tasks_node(
    state: dict[str, Any],
    agent: TaskExtractionAgent
) -> dict[str, Any]:
    """
    LangGraph 任务提取节点。

    从 State 获取用户需求，
    调用 TaskExtractionAgent，
    将结构化任务写回 State。
    """
    messages=state.get("messages",[])

    # 始终从当前最新消息列表中获取最新用户输入   next（生成器，None）
    current_message = next(
        (
            message
            for message in reversed(messages)
            if isinstance(message, HumanMessage)
        ),
        None,
    )
    if current_message is None:
        return {
            "errors":["没有获取到有效的用户需求"],
            "status":"failed"
        }
    user_request=current_message.content

    if not isinstance(user_request,str) or not user_request.strip():
        return {
            "errors": ["没有获取到有效的用户需求"],
            "status": "failed"
        }

    # Handle confirmation actions before another extraction/API round trip.
    action = user_request.strip().lower()
    was_awaiting_confirmation = state.get("awaiting_confirmation", False)
    previous_plan = state.get("final_plan") if was_awaiting_confirmation else None

    if was_awaiting_confirmation:
        # 1.用户确认计划
        if action in {"确认", "确认计划", "保存", "同意", "confirm"}:
            from database.repository import  PlanRepository
            try:
                repository = PlanRepository()

                plan_id=repository.save(
                    state.get("final_plan",{}),
                    state.get("session_id", ""),
                    confirmed=True,
                    parent_plan_id=state.get("base_saved_plan_id"),
                    edit_reason=state.get("pending_edit"),
                )
                saved_version = repository.get_version(
                    plan_id,
                    state.get("session_id", ""),
                )
                if saved_version is None:
                    raise RuntimeError("计划已保存，但无法读取版本信息")

                saved_plan = {
                    **state.get("final_plan", {}),
                    "plan_version": saved_version,
                }

            except Exception:
                return {
                    "status":"plan_confirmed",
                    "plan_confirmed":True,
                    "messages":[AIMessage(content="计划保存失败，请稍后重试")],

                }

            return {
                "awaiting_confirmation": False,
                "status": "plan_confirmed",
                "saved_plan_id": plan_id,
                "base_saved_plan_id": plan_id,
                "plan_version": saved_version,
                "final_plan": saved_plan,
                "previous_plan": None,
                "edit_snapshot": None,
                "messages": [
                    AIMessage(
                        content=(
                            f"计划已确认并保存，编号：{plan_id}，"
                            f"当前版本：V{saved_version}"
                        )
                    )
                ],
            }

        # 2.用户取消计划

        if was_awaiting_confirmation:

            # 1. 用户确认保存
            if action in {"确认", "确认计划", "保存", "同意", "confirm"}:
                from database.repository import PlanRepository

                try:
                    repository = PlanRepository()

                    plan_id = repository.save(
                        state.get("final_plan", {}),
                        state.get("session_id", ""),
                        confirmed=True,
                        parent_plan_id=state.get("base_saved_plan_id"),
                        edit_reason=state.get("pending_edit"),
                    )

                    saved_version = repository.get_version(
                        plan_id,
                        state.get("session_id", ""),
                    )

                    if saved_version is None:
                        raise RuntimeError("保存后无法读取计划版本")

                except Exception:
                    logger.exception("计划修改意图识别失败")

                    # 内部异常不要直接返回给用户。
                    # 数据库保存可能已经成功，重试由 Repository 幂等处理。
                    return {
                        "status": "awaiting_confirmation",
                        "awaiting_confirmation": True,
                        "messages": [
                            AIMessage(
                                content=(
                                    "计划保存暂未完成，请稍后再次确认。"
                                    "当前计划仍然保留。"
                                )
                            )
                        ],
                    }

                saved_plan = {
                    **state.get("final_plan", {}),
                    "plan_version": saved_version,
                }

                return {
                    "awaiting_confirmation": False,
                    "status": "plan_confirmed",

                    "saved_plan_id": plan_id,
                    "base_saved_plan_id": plan_id,
                    "plan_version": saved_version,
                    "final_plan": saved_plan,

                    "previous_plan": None,
                    "edit_snapshot": None,
                    "pending_edit": None,
                    "edit_intent": None,
                    "edited_fields": [],
                    "needs_replanning": False,
                    "plan_diff": {},

                    "messages": [
                        AIMessage(
                            content=(
                                f"计划已确认并保存，编号：{plan_id}，"
                                f"当前版本：V{saved_version}"
                            )
                        )
                    ],
                }

            # 2. 用户取消本次计划或修改
            if action in {"取消", "取消计划", "放弃", "cancel"}:
                edit_snapshot = state.get("edit_snapshot")
                previous_plan = state.get("previous_plan")

                if edit_snapshot:
                    # 修改期间取消：恢复修改前的完整 State。
                    rollback_state = dict(edit_snapshot)

                    return {
                        **rollback_state,

                        "edit_snapshot": None,
                        "previous_plan": None,
                        "pending_edit": None,
                        "edit_intent": None,
                        "edited_fields": [],
                        "needs_replanning": False,

                        "messages": [
                            AIMessage(
                                content="已取消本次修改，修改前的计划和状态均已恢复。"
                            )
                        ],
                    }

                # 首次创建计划时取消，没有修改快照。
                return {
                    "awaiting_confirmation": False,
                    "awaiting_user_input": False,
                    "needs_replanning": False,

                    "final_plan": previous_plan or {},

                    "previous_plan": None,
                    "edit_snapshot": None,
                    "pending_edit": None,
                    "edit_intent": None,
                    "edited_fields": [],
                    "plan_diff": {},

                    "status": "plan_cancelled",

                    # 不清理已保存的计划 ID。
                    "messages": [
                        AIMessage(content="已取消本次计划。")
                    ],
                }

            # 3. 识别用户修改意图
            try:
                edit_intent = agent.classify_edit(
                    user_request,
                    conversation_context=build_plan_edit_context(state),
                )
            except Exception:
                logger.exception("计划修改内容解析失败")

                return {
                    "status": "awaiting_confirmation",
                    "awaiting_confirmation": True,

                    "messages": [
                        AIMessage(
                            content="暂时无法识别修改内容，请重新描述。"
                        )
                    ],
                }

            if edit_intent.action == "unknown":
                return {
                    "status": "awaiting_confirmation",
                    "awaiting_confirmation": True,
                    "messages": [
                        AIMessage(
                            content=(
                                "请说明需要修改计划的哪一部分，"
                                "例如预算、出发时间或任务内容。"
                            )
                        )
                    ],
                }

            # 4. 保存修改前的计划和完整 State 快照
            previous_plan = state.get("final_plan", {})
            edit_snapshot = create_plan_edit_snapshot(state)

            edit_context = build_plan_edit_context(state)

            # 5. 解析并应用修改
            try:
                targets = set(edit_intent.targets)

                if edit_intent.action == "replan":
                    targets.add("all")

                if not targets:
                    raise ValueError("没有识别到修改目标")

                updated = {}

                if "tasks" in targets:
                    updated["tasks"] = apply_task_operations(
                        current_tasks=state.get("tasks", []),
                        operations=edit_intent.task_operations,
                    )

                other_targets = targets - {"tasks"}

                if other_targets:
                    result = agent.extract(
                        user_request=user_request,
                        conversation_context=edit_context,
                    )

                    updated.update(
                        merge_edit_result(
                            state,
                            result,
                            other_targets,
                        )
                    )

            except Exception:
                return {
                    "status": "awaiting_confirmation",
                    "awaiting_confirmation": True,
                    "awaiting_user_input": False,
                    "messages": [
                        AIMessage(
                            content=(
                                "修改内容解析失败，原计划仍然保留，"
                                "请重新描述修改要求。"
                            )
                        )
                    ],
                }

            # 6. 清理旧规划数据，重新规划
            return {
                **updated,
                **reset_planning_outputs(),

                "user_request": user_request,
                "previous_plan": previous_plan,
                "edit_snapshot": edit_snapshot,

                "base_saved_plan_id": state.get("base_saved_plan_id"),
                "plan_version": state.get("plan_version", 0),

                "pending_edit": user_request,
                "edit_intent": edit_intent.model_dump(),
                "edited_fields": list(targets),

                "needs_replanning": True,

                "awaiting_confirmation": False,
                "awaiting_user_input": False,

                "status": "edit_requested",

                "messages": [
                    AIMessage(
                        content="已识别修改要求，正在重新规划并校验计划。"
                    )
                ],
            }

        # 3.识别用户修改意图
        try:
            edit_intent=agent.classify_edit(
                user_request,
                conversation_context=build_plan_edit_context(state),)
        except Exception:
            return {
                "status": "awaiting_confirmation",
                "awaiting_confirmation": True,
                "messages": [
                    AIMessage(
                        content="暂时无法识别修改内容，请重新描述。"
                    )
                ],
            }
        # 4.无法识别修改意图
        if edit_intent.action=="unknown":
            return {
                "status": "awaiting_confirmation",
                "awaiting_confirmation": True,
                "messages": [
                    AIMessage(
                        content=(
                            "请说明需要修改计划的哪一部分，"
                            "例如修改预算、出发时间或任务地点。"
                        )
                    )
                ],
            }

        # 5. 保存原计划
        previous_plan = state.get("final_plan", {})
        # 保存本轮修改前的完整 State 快照
        edit_snapshot = create_plan_edit_snapshot(state)


        # 6. 构建当前计划上下文
        edit_context = build_plan_edit_context(state)

        # 7. 提取并应用修改内容
        try:
            targets = set(edit_intent.targets)

            if edit_intent.action == "replan":
                targets.add("all")

            if not targets:
                raise ValueError("没有识别到修改目标")

            updated = {}

            # 任务级修改：直接执行增删改，不重新提取整组任务
            if "tasks" in targets:
                updated["tasks"] = apply_task_operations(
                    current_tasks=state.get("tasks", []),
                    operations=edit_intent.task_operations,
                )

            # 非任务字段修改：通过任务提取 Agent 解析具体值
            other_targets = targets - {"tasks"}

            if other_targets:
                result = agent.extract(
                    user_request=user_request,
                    conversation_context=edit_context,
                )

                updated.update(
                    merge_edit_result(
                        state,
                        result,
                        other_targets,
                    )
                )

        except Exception:
            return {
                "status": "awaiting_confirmation",
                "awaiting_confirmation": True,
                "messages": [
                    AIMessage(
                        content=(
                            "修改内容解析失败，原计划仍然保留，"
                            "请重新描述修改要求。"
                        )
                    )
                ],
            }

        # 8. 清理旧规划结果，重新执行完整规划
        return {
            **updated,
            **reset_planning_outputs(),

            "user_request": user_request,
            "previous_plan": previous_plan,
            "edit_snapshot": edit_snapshot,

            "base_saved_plan_id": state.get("base_saved_plan_id"),
            "plan_version": state.get("plan_version", 0),

            "pending_edit": user_request,
            "edit_intent": edit_intent.model_dump(),
            "edited_fields": list(targets),

            "needs_replanning": True,

            "awaiting_confirmation": False,
            "awaiting_user_input": False,

            "status": "edit_requested",

            "messages": [
                AIMessage(
                    content="已识别修改要求，正在重新规划并校验计划。"
                )
            ],
        }


    # =====================================================
    # 正常任务提取分支
    # 首次规划、普通新需求和非待确认状态下的任务提取
    # =====================================================

    try:
        conversation_context = get_conversation_context(
            messages,
            exclude_latest_user=True,
        )

        result = agent.extract(
            user_request=user_request,
            conversation_context=conversation_context,
        )

    except Exception as exc:
        logger.exception("任务提取失败，当前工作流无法继续")
        return {
            "status": "failed",
            "errors": [
                f"任务提取失败：请稍后重试"
            ],
            "awaiting_user_input": False,
            "messages": [
                AIMessage(
                    content="暂时无法准确识别你的生活事务需求，请重新描述。"
                )
            ],
        }

    # 普通聊天不进入后续规划流程
    if not result.tasks:
        reply = (
            result.assistant_reply
            or "请描述你需要安排的生活事务，我可以帮你制定计划。"
        )

        return {
            "user_request": user_request,
            "status": "general_chat",
            "awaiting_confirmation": False,
            "awaiting_user_input": False,
            "messages": [
                AIMessage(content=reply)
            ],
        }

    # 将提取结果转换为 State 可保存的数据
    tasks = [
        {
            **task.model_dump(mode="json"),
            "task_id": task.task_id or str(uuid4()),
        }
        for task in result.tasks
    ]

    return {
        "user_request": user_request,

        "tasks": tasks,

        "start_location": result.start_location,

        "start_time": (
            result.start_time.isoformat()
            if result.start_time is not None
            else None
        ),

        "total_budget": (
            str(result.total_budget)
            if result.total_budget is not None
            else None
        ),

        "constraints": result.additional_constraints,

        "preserve_task_order": result.preserve_task_order,

        "end_location": result.end_location,

        "end_location_address": result.end_location_address,
        **reset_planning_outputs(),

        # 当前不是待确认状态
        "awaiting_confirmation": False,
        "awaiting_user_input": False,
        "needs_replanning": False,

        # 新计划不继承旧计划的修改关系
        "previous_plan": None,
        "pending_edit": None,
        "edit_intent": None,
        "edited_fields": [],
        "plan_diff": {},
        "base_saved_plan_id": None,
        "plan_version": 0,

        "status": "tasks_extracted",
    }


def check_information_node(
    state: dict[str, Any],
) -> dict[str, Any]:
    """
    LangGraph 信息完整性检查节点。  【规则问题：LLM做理解，代码做约束】
    """
    if state.get("status")=="failed":
        return {
            "status":"failed",
            "awaiting_user_input":False
        }
    service = InformationCheckService()

    result = service.check(
        tasks=state.get("tasks", []),
        start_location=state.get("start_location"),
        start_time=state.get("start_time"),
        total_budget=state.get("total_budget"),
        end_location=state.get("end_location"),
        end_location_address=state.get("end_location_address"),
    )

    # 存在阻断性问题：等待用户补充
    if not result["is_complete"]:
        return {
            "missing_fields": result["missing_fields"],
            "clarification_questions": result["blocking_questions"],
            "non_blocking_warnings": result["non_blocking_warnings"],
            "awaiting_user_input": True,
            "status": "waiting_for_input",
        }

    # 信息基本完整：进入下一阶段
    return {
        "missing_fields": [],
        "clarification_questions": [],
        "non_blocking_warnings": result["non_blocking_warnings"],
        "awaiting_user_input": False,
        "status": "information_checked",
    }


def get_conversation_context(
    messages: list,
    exclude_latest_user: bool = True,
    max_messages: int = 4,
    max_chars_per_message: int = 500,
    max_total_chars: int = 1500,
) -> str:
    """
    提取精简的多轮对话上下文。

    处理原则：
    1. 只保留最近几条有效消息。
    2. 排除当前用户输入，避免重复传递。
    3. 限制单条消息和总上下文长度。
    4. 忽略过长的助手计划回复。
    """

    if not messages:
        return ""

    selected_messages = messages[-(max_messages + 1):]

    if exclude_latest_user:
        for index in range(len(selected_messages) - 1, -1, -1):
            message = selected_messages[index]

            if isinstance(message, HumanMessage):
                selected_messages.pop(index)
                break

    context_parts = []
    total_chars = 0
    for message in selected_messages:
        content = getattr(message, "content", "")
        if not isinstance(content, str) or not content.strip():
            continue

        if isinstance(message, HumanMessage):
            role = "用户"
        elif isinstance(message, AIMessage):
            role = "助手"
        else:
            continue

        content = content.strip()

        # 跳过过长的助手回复，避免完整计划重复进入上下文。
        if role == "助手" and len(content) > max_chars_per_message:
            continue

        content = content[:max_chars_per_message]
        remaining = max_total_chars - total_chars

        if remaining <= 0:
            break

        content = content[:remaining]

        context_parts.append(f"{role}：{content}")
        total_chars += len(content)

    return "\n".join(context_parts)


def apply_task_operations(
    current_tasks: list[dict],
    operations: list[TaskEditOperation],
) -> list[dict]:
    """执行任务增删改，保持现有任务 ID 稳定。"""

    tasks = [dict(task) for task in current_tasks]

    allowed_fields = {
        "title",
        "category",
        "keyword",
        "location",
        "estimated_dur",
        "deadline",
        "priority",
        "estimated_cost",
        "status",
    }

    operated_ids = set()

    for operation in operations:
        if operation.action == "add":
            continue

        if operation.task_id in operated_ids:
            raise ValueError(
                f"同一任务不能重复操作：{operation.task_id}"
            )

        operated_ids.add(operation.task_id)

    for operation in operations:
        if operation.action == "add":
            if operation.task is None:
                raise ValueError("新增任务缺少任务内容")

            new_task = operation.task.model_dump(mode="json")
            new_task["task_id"] = str(uuid4())
            tasks.append(new_task)
            continue

        if not operation.task_id:
            raise ValueError("任务操作缺少 task_id")

        indexes = [
            i for i, task in enumerate(tasks)
            if task.get("task_id") == operation.task_id
        ]

        if len(indexes) != 1:
            raise ValueError("目标任务不存在或 ID 不唯一")

        index = indexes[0]

        if operation.action == "delete":
            tasks.pop(index)
            continue

        if operation.action == "update":
            updates = operation.updates

            if not updates:
                raise ValueError("修改内容不能为空")

            invalid_fields = set(updates) - allowed_fields
            if invalid_fields:
                raise ValueError(
                    f"不允许修改的字段：{invalid_fields}"
                )

            updated = {
                **tasks[index],
                **updates,
                "task_id": operation.task_id,
            }

            tasks[index] = LifeTask.model_validate(
                updated
            ).model_dump(mode="json")

    if not tasks:
        raise ValueError("计划至少需要保留一个任务")

    return tasks