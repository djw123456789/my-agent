"""服务端领域与业务异常定义。

对话服务、存储层与助手节点仅抛出 ``AppError`` 子类，不直接依赖 FastAPI 的 ``HTTPException``，
由 HTTP 接口层统一捕获并转换为带 ``request_id`` 的标准错误响应。
"""

from __future__ import annotations

from collections.abc import Mapping


class AppError(Exception):
    """可预期业务异常的基类。

    :param message: 面向调用方的中文错误提示；缺省使用子类定义的 ``default_message``。
    """

    code: str = "INTERNAL_ERROR"
    status_code: int = 500
    default_message: str = "服务内部错误"
    default_headers: Mapping[str, str] | None = None

    def __init__(
        self,
        message: str | None = None,
        headers: Mapping[str, str] | None = None,
    ) -> None:
        """初始化业务异常实例，记录提示文案并复制附加协议头以防类属性被意外篡改。"""
        self.message = message or self.default_message
        resolved_headers = headers if headers is not None else self.default_headers
        self.headers: dict[str, str] | None = (
            dict(resolved_headers) if resolved_headers is not None else None
        )
        super().__init__(self.message)


class UnauthorizedError(AppError):
    """缺少个人访问令牌或令牌校验不通过。"""

    code = "UNAUTHORIZED"
    status_code = 401
    default_message = "访问令牌缺失或无效"
    default_headers = {"WWW-Authenticate": "Bearer"}


class ConversationNotFoundError(AppError):
    """目标会话不存在。"""

    code = "CONVERSATION_NOT_FOUND"
    status_code = 404
    default_message = "会话不存在"


class InputInvalidError(AppError):
    """用户输入内容不符合业务约束（如纯空白或超出字符上限）。"""

    code = "INPUT_INVALID"
    status_code = 422
    default_message = "输入内容不合法"


class TurnInProgressError(AppError):
    """同一客户端消息 ID 的请求正在执行中（重复提交）。"""

    code = "TURN_IN_PROGRESS"
    status_code = 409
    default_message = "该消息正在处理中，请稍候"


class ConversationBusyError(AppError):
    """同一会话已有另一条消息正在执行，拒绝并发开启新轮次。"""

    code = "CONVERSATION_BUSY"
    status_code = 409
    default_message = "当前会话有一条消息正在处理，请等待完成后再发送"


class ReplyFailedError(AppError):
    """生成回复过程中出现非超时类下游故障。"""

    code = "REPLY_FAILED"
    status_code = 502
    default_message = "助手暂时无法回复，请稍后重试"


class ReplyTimeoutError(AppError):
    """助手生成回复超出服务端设定的超时阈值。"""

    code = "REPLY_TIMEOUT"
    status_code = 504
    default_message = "助手响应超时，请稍后重试"
