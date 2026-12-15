from typing import Any

from langchain_core.language_models import BaseChatModel
from langchain_core.messages import (
    SystemMessage,
    HumanMessage,
)


def create_response_node(llm: BaseChatModel):
    """创建最终计划回复节点"""

    async def response_node(
        state: dict[str, Any]
    ) -> dict[str, Any]:

        tasks = state.get("tasks", [])
        places = state.get("place_candidates", [])
        warnings = state.get("non_blocking_warnings", [])

        content = f"""
请根据以下结构化信息，向用户生成生活事务处理结果。

任务列表：
{tasks}

地点候选：
{places}

注意事项：
{warnings}

要求：
1. 使用中文回复。
2. 按任务分类展示推荐地点。
3. 不要虚构距离、价格和营业时间。
4. 明确指出尚未完成的路线规划。
5. 没有确认的信息必须标注待确认。
6. 不要声称已经完成预约或保存。
"""

        response = await llm.ainvoke([
            SystemMessage(
                content="你是一个严谨的独居生活事务助手。"
            ),
            HumanMessage(content=content),
        ])

        return {
            "messages": [response],
            "status": "response_generated",
        }

    return response_node