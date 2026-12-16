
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
            model: 模型名称，例如 gpt、qwen、deepseek、ZHIPU/GLM-5.4。
            temperature: 模型生成温度。
        """

        if not model or temperature is None:
            raise ValueError("必须指定 model 和 temperature")

        # 1. GPT 模型：使用 OpenAI 官方接口
        if model.startswith("gpt"):
            return ChatOpenAI(
                model=model,
                temperature=temperature,
                streaming=True,
            )

        # 2. GLM 模型：使用阿里云百炼智谱专属接口
        elif model.upper().startswith("ZHIPU/GLM"):
            api_key = os.getenv("DASHSCOPE_API_KEY")
            # 兼容 README 中的 DashScope 配置，避免重复维护相同 URL。
            base_url = os.getenv("GLM_BASE_URL") or os.getenv("DASHSCOPE_BASE_URL")

            if not api_key:
                raise ValueError("未配置 DASHSCOPE_API_KEY")

            if not base_url:
                raise ValueError("未配置 GLM_BASE_URL 或 DASHSCOPE_BASE_URL")

            return ChatOpenAI(
                api_key=api_key,
                base_url=base_url,
                model=model,
                temperature=temperature,
                streaming=True,
            )

        # 3. Qwen / DeepSeek：使用阿里云百炼通用接口
        elif model.lower().startswith(("qwen", "deepseek")):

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
