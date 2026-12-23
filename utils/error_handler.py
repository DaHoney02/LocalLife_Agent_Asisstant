import logging

logger = logging.getLogger(__name__)


class BusinessError(Exception):
    """可安全展示给用户的业务异常。"""


class ExternalServiceError(Exception):
    """第三方服务调用异常。"""


def handle_node_error(
    error: Exception,
    *,
    node_name: str,
    user_message: str = "当前操作暂时无法完成，请稍后重试。",
) -> dict:
    """
    统一处理工作流节点异常。

    完整异常只写入服务端日志；
    返回给用户的内容不包含内部异常细节。
    """

    if isinstance(error, BusinessError):
        logger.warning(
            "业务异常 | node=%s | error=%s",
            node_name,
            str(error),
        )
        return {
            "success": False,
            "error": str(error),
        }

    logger.exception(
        "节点执行异常 | node=%s",
        node_name,
    )

    return {
        "success": False,
        "error": user_message,
    }