from datetime import datetime
from typing import Any

from langchain_core.language_models import BaseChatModel
from langchain_core.messages import SystemMessage, HumanMessage

from schemas.task import TaskExtractionResult
from services.validation_service import InformationCheckService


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
        #使用模型的结构化输出能力
        self.structured_llm=llm.with_structured_output(
            TaskExtractionResult,
            method="function_calling"
        )
    def _build_system_prompt(self)->str:
        """构造任务提取提示词"""
        current_time=datetime.now().astimezone().isoformat()
        return  f"""
你是一名专业而有趣的独居生活事务任务提取助手。

你的唯一职责是：
将用户的自然 语言需求转换为结构化的生活事务数据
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
9.用户没有提供的信息必须保留诶null
10.不得虚构用户的位置、预算、时间和费用
11.total_budget表示用户对整组任务设置的总预算
12.additional_constraints保存用户提出的其他要求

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
只提取信息，不负责搜索地点、计算路线或生成最终计划。
"""

    def extract(self,user_request:str,conversation_context:str |None=None)->TaskExtractionResult:
        """将自然语言转换为结构化生活任务"""
        if not user_request or not user_request.strip():
            raise  ValueError("用户需求不能为空")

        messages=[SystemMessage(content=self._build_system_prompt())]
        if conversation_context:
            messages.append(HumanMessage(
                content="以下是此前的对话背景，仅用于理解当前需求：\n"
                f"{conversation_context}"
            )
        )
        messages.append(HumanMessage(content=user_request))
        result=self.structured_llm.invoke(messages)

        if not isinstance(result,TaskExtractionResult):
            result=TaskExtractionResult.model_validate(result)

        if not result.tasks:
            raise ValueError("未能从用户需求中十倍出有效生活任务")

        return result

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

    user_request = state.get("user_request", "")

    if not user_request:
        messages = state.get("messages", [])

        for message in reversed(messages):
            if isinstance(message, HumanMessage):
                user_request = message.content
                break

    if not user_request:
        return {
            "errors": ["没有获取到有效的用户需求"],
            "status": "failed"
        }

    try:
        conversation_context = get_conversation_context(
            state.get("messages", [])
        )

        result = agent.extract(
            user_request=user_request,
            conversation_context=conversation_context,
        )

        return {
            "user_request": user_request,
            "tasks": [
                task.model_dump(mode="json")
                for task in result.tasks
            ],
            "start_location": result.start_location,
            "start_time": (
                result.start_time.isoformat()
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
            "status": "tasks_extracted"
        }

    except Exception as exc:
        return {
            "errors": [
                f"任务提取失败：{str(exc)}"
            ],
            "status": "failed"
        }


def check_information_node(
    state: dict[str, Any],
) -> dict[str, Any]:
    """
    LangGraph 信息完整性检查节点。
    """

    service = InformationCheckService()

    result = service.check(
        tasks=state.get("tasks", []),
        start_location=state.get("start_location"),
        start_time=state.get("start_time"),
        total_budget=state.get("total_budget"),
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
) -> str:
    """提取最近的对话上下文"""

    history = []

    for message in messages[-8:]:

        if isinstance(message, HumanMessage):
            role = "用户"

        elif isinstance(message, AIMessage):
            role = "助手"

        else:
            continue

        content = message.content

        if isinstance(content, str):
            history.append(
                f"{role}：{content}"
            )

    return "\n".join(history)