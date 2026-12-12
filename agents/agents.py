
from typing import Optional

from langchain_core.messages import HumanMessage, SystemMessage
from langchain_core.tools import StructuredTool

from models.factory import LLMFactory
from states.state import PublicState
from utils.helper import get_current_local_datetime


class Agent:
    """封装模型初始化、工具绑定和提示词构造。"""

    def __init__(
        self,
        model_name: str,
        temperature: float,
        prompt_template: str,
        tools: Optional[list[StructuredTool]] = None,
    ):
        self.llm = LLMFactory.get_llm(
            model=model_name,
            temperature=temperature,
        )

        self.tools = tools or []

        if self.tools:
            self.llm = self.llm.bind_tools(self.tools)

        self.prompt_template = prompt_template

    @staticmethod
    def _get_latest_user_message(state: PublicState) -> str:
        """从当前会话消息中提取最近一条用户输入。"""

        for message in reversed(state.get("messages", [])):
            if isinstance(message, HumanMessage):
                content = message.content
                return content if isinstance(content, str) else str(content)

        return str(state.get("user_request", ""))

    def _build_messages(self, state: PublicState):
        """构造模型输入，保留完整对话历史。"""

        messages = list(state.get("messages", []))

        if not messages:
            raise ValueError("当前会话没有可供模型处理的消息。")

        latest_user_message = self._get_latest_user_message(state)

        system_prompt = self.prompt_template.format(
            current_time=get_current_local_datetime(),
            first_user_message=latest_user_message,
        )

        return [
            SystemMessage(content=system_prompt),
            *messages,
        ]


class AsyncAgent(Agent):
    """异步调用模型，适用于 Gradio 异步流式会话。"""

    async def __call__(self, state: PublicState):
        prompt = self._build_messages(state)

        response = await self.llm.ainvoke(prompt)

        return {
            "messages": [response]
        }


class SyncAgent(Agent):
    """同步调用模型，便于脚本和测试场景复用。"""

    def __call__(self, state: PublicState):
        prompt = self._build_messages(state)

        response = self.llm.invoke(prompt)

        return {
            "messages": [response]
        }


"""
1. Agent类
Agent 类是一个基类，用于初始化语言模型（LLM）和相关的工具。
__init__ 方法:
    model_name: 指定要使用的语言模型的名称。
    temperature: 控制生成文本的随机性，值越高生成的文本越随机。
    prompt_template: 提示模板，用于生成系统提示和用户消息的组合。
    tools: 一个包含 StructuredTool 对象的列表，这些工具可以绑定到语言模型上。
在初始化时，Agent类通过LLMFactory.get_llm方法获取指定的语言模型，
并将其绑定到提供的工具上（如果有的话）。prompt_template 也被存储在实例变量中，供后续使用。

2. AsyncAgent类
AsyncAgent 类继承自 Agent，并实现了异步调用语言模型的功能。
__call__ 方法:
state: 一个 PublicState 对象，包含了当前的状态信息，通常包括用户的消息列表。
该方法首先构造一个first_prompt，它是系统提示和第一个用户消息的组合。由于某些语言模型（如 Gemini）不支持系统提示，因此通过这种方式来绕过限制。
first_prompt 是通过格式化 prompt_template 生成的，其中包含了当前时间和第一个用户消息。
然后,prompt列表被构造first_prompt加上剩余的用户消息。最后，使用self.llm.ainvoke方法异步调用语言模型，并返回包含模型响应的字典。


3. SyncAgent类
SyncAgent类也继承自Agent，但实现了同步调用语言模型的功能。
__call__ 方法:
state: 一个PublicState对象，包含了当前的状态信息，通常包括用户的消息列表。
与AsyncAgent类似，SyncAgent 也构造了一个first_prompt，并将其与剩余的用户消息组合成 prompt列表。
然后，使用 self.llm.invoke 方法同步调用语言模型，并返回包含模型响应的字典。


4. 其他依赖
PublicState: 一个状态类，用于存储和管理当前的状态信息。
LLMFactory: 一个工厂类，用于根据模型名称和温度参数获取相应的语言模型。
StructuredTool: 一个工具类，用于定义可以与语言模型绑定的工具。
HumanMessage和ToolMessage: 用于构造和传递消息的类。
get_current_local_datetime: 一个辅助函数，用于获取当前的本地时间。
"""