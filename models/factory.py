
import os

from langchain_openai import ChatOpenAI

from dotenv import load_dotenv, find_dotenv

# 加载项目根目录环境变量
load_dotenv(find_dotenv())

class LLMFactory:
    """
    大语言模型工厂。

    统一管理不同模型的初始化配置，
    让 Agent 和 Graph 不需要关心底层模型服务商。
    """

    @staticmethod
    def get_llm(model: str | None = None, temperature: float | None = None):
        """
        根据模型名称创建对应的 LLM 实例。

        Args:
            model: 模型名称，例如 qwen、deepseek。
            temperature: 模型生成温度。
        """

        if not model or temperature is None:
            raise ValueError("必须指定 model 和 temperature")

        # GPT 模型：使用 OpenAI 官方接口
        if model.startswith("gpt"):
            return ChatOpenAI(
                model=model,
                temperature=temperature,
                streaming=True,
            )

        # Qwen / DeepSeek：使用阿里云百炼 OpenAI 兼容接口
        elif model.startswith(("qwen", "deepseek")):

            api_key = os.getenv("DASHSCOPE_API_KEY")
            base_url = os.getenv("DASHSCOPE_BASE_URL")

            if not api_key:
                raise ValueError("未配置 DASHSCOPE_API_KEY")

            if not base_url:
                raise ValueError("未配置 DASHSCOPE_BASE_URL")

            return ChatOpenAI(
                api_key=api_key,
                base_url=base_url,
                model=model,
                temperature=temperature,
                streaming=True,
            )

        raise ValueError(f"暂不支持该模型：{model}")


"""
1. LLMFactory类
LLMFactory 是一个工厂类，用于根据传入的参数创建和返回相应的语言模型实例。

2. get_llm 静态方法
get_llm 是一个静态方法，用于根据传入的 model和temperature参数创建并返回相应的语言模型实例。
参数：
model: 字符串类型，指定要使用的语言模型的名称（例如 "gpt-3.5-turbo"）。
temperature: 浮点数类型，控制生成文本的随机性。值越高，生成的文本越随机；值越低，生成的文本越确定。

代码逻辑：
    参数检查:
    如果model或temperature为None，则抛出ValueError异常，提示必须指定这两个参数。
    模型匹配:
    如果model以"gpt"开头(例如"gpt-3.5-turbo"或 "gpt-4")，则使用ChatOpenAI类创建一个OpenAI的聊天模型实例。
    ChatOpenAI是langchain_openai模块中的一个类，用于与OpenAI的聊天模型进行交互。
    创建实例时，传入的参数包括：
        model: 模型名称。
        temperature: 控制生成文本的随机性。
        streaming=True: 启用流式输出（即逐块生成响应，而不是一次性生成完整响应）。
    不支持的模型:
    如果传入的model不是以"gpt"开头，则抛出ValueError异常，提示该模型不受支持。
"""
