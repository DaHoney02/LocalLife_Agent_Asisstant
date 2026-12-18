from datetime import datetime
from typing import Any

from langchain_core.language_models import BaseChatModel
from langchain_core.messages import SystemMessage, HumanMessage, AIMessage

from schemas.task import TaskExtractionResult
from services.validation_service import InformationCheckService
from utils.token_tracker import log_token_usage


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
    if was_awaiting_confirmation:
        if action in {"确认", "确认计划", "保存", "同意", "confirm"}:
            from database.repository import PlanRepository
            try:
                plan_id = PlanRepository().save(
                    state.get("final_plan", {}),
                    state.get("session_id", "unknown"),
                )
            except Exception as exc:
                return {
                    "status": "awaiting_confirmation",
                    "awaiting_confirmation": True,
                    "errors": [f"计划保存失败：{exc}"],
                    "messages": [AIMessage(content=f"计划保存失败，请稍后重试：{exc}")],
                }
            return {
                "awaiting_confirmation": False,
                "status": "plan_confirmed",
                "saved_plan_id": plan_id,
                "messages": [AIMessage(content=f"计划已确认并保存，编号：{plan_id}")],
            }
        if action in {"取消", "取消计划", "放弃", "cancel"}:
            return {
                "awaiting_confirmation": False,
                "final_plan": {},
                "status": "plan_cancelled",
                "messages": [AIMessage(content="已取消本次计划。")],
            }
        # Other input is treated as an edit and continues through normal extraction.

    try:
        conversation_context = get_conversation_context(
            messages,
            exclude_latest_user=True
        )

        result = agent.extract(
            user_request=user_request,
            conversation_context=conversation_context,
        )
        if not result.tasks:
            assistant_reply=result.assistant_reply or "我是你的本地生活助手，可帮助你拆解生活事务、搜索附近服务和规划办事路线。"
            return {
                "user_request":user_request,
                "tasks":[],
                "messages":[AIMessage(content=assistant_reply)],
                "status":"general_chat",
                "awaiting_user_input":False,
                # 清空旧状态
                "end_location": None,
                "end_location_address": None,
            }

        return {
            "user_request": user_request,
            "tasks": [
                task.model_dump(mode="json")  #pydantic模型转换成JSON可序列化的dict,
                for task in result.tasks
            ],
            "start_location": result.start_location,
            "start_time": (
                result.start_time.isoformat()   #isoformat()时间转字符串，为了序列化一致性
                if result.start_time
                else None
            ),
            "total_budget": (
                str(result.total_budget)
                if result.total_budget is not None
                else None
            ),
            "constraints": result.additional_constraints,
            "needs_clarification": False,
            "status": "tasks_extracted",
            "awaiting_confirmation": False,
            "pending_edit": None,
            "preserve_task_order": result.preserve_task_order,
            "end_location": result.end_location,
            "end_location_address": result.end_location_address,
        }

    except Exception as exc:
        return {
            "errors": [f"任务提取失败：{str(exc)}"],
            "status": "failed"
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
