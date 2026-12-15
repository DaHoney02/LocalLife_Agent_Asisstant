
from typing import Any

from langchain_core.language_models import BaseChatModel
from langchain_core.messages import SystemMessage, HumanMessage


def create_response_node(llm: BaseChatModel):
    """创建最终计划回复节点。"""

    async def response_node(state: dict[str, Any]) -> dict[str, Any]:

        final_plan = state.get("final_plan", {})

        if not final_plan:
            return {
                "status": "failed",
                "errors": ["最终计划数据为空，无法生成回复"],
            }

        content = f"""
请根据以下结构化计划，向用户生成清晰、准确的中文回复。

最终计划：
{final_plan}

展示要求：
1. 先概括本次生活事务计划。
2. 按任务执行顺序展示任务。
3. 展示每项任务的预计开始时间和结束时间。
4. 展示对应地点和可用路线信息。
5. 展示已知费用、预算余额和未知费用数量。
6. 明确说明路线、费用或时间中尚未确认的信息。
7. 如果 validation.is_valid 为 false，
   必须说明计划存在待处理问题。
8. warnings 中的提示不能省略。
9. 不得编造地点、路线、耗时、价格或营业时间。
10. 不得声称已经完成预约、付款或保存计划。

注意：
所有金额、时间和路线数据必须以结构化计划为准。
"""

        response = await llm.ainvoke([
            SystemMessage(
                content="你是一个严谨的本地生活事务规划助手。"
            ),
            HumanMessage(content=content),
        ])

        return {
            "messages": [response],
            "status": "response_generated",
        }

    return response_node
