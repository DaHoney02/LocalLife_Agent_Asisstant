
import logging
from typing import Any

logger = logging.getLogger(__name__)


def extract_token_usage(response: Any) -> dict:
    """
    从 LangChain 模型响应中提取 Token 使用情况。
    """

    usage = getattr(response, "usage_metadata", None) or {}

    if not usage:
        response_metadata = getattr(
            response,
            "response_metadata",
            {}
        ) or {}

        usage = response_metadata.get("token_usage", {})

    return {
        "input_tokens": usage.get("input_tokens", 0)
        or usage.get("prompt_tokens", 0),

        "output_tokens": usage.get("output_tokens", 0)
        or usage.get("completion_tokens", 0),

        "total_tokens": usage.get("total_tokens", 0),
    }


def log_token_usage(
    node_name: str,
    model_name: str,
    response: Any,
) -> dict:
    """
    记录单个节点的 Token 使用量。
    """

    usage = extract_token_usage(response)

    logger.info(
        "[Token Usage] node=%s model=%s "
        "input=%s output=%s total=%s",
        node_name,
        model_name,
        usage["input_tokens"],
        usage["output_tokens"],
        usage["total_tokens"],
    )

    return usage
