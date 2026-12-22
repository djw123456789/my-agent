"""日志初始化与请求 ID 上下文管理。

通过 ``ContextVar`` 在异步调用链中传递当前请求的 ``request_id``。
使用挂载在应用日志处理器上的 ``RequestIdFilter`` 按需补齐 ``request_id`` 字段（不篡改进程全局
``LogRecordFactory``），既保证所有日志自动携带 ``[req_xxx]``，又兼容业务或第三方库通过
``extra={"request_id": ...}`` 显式传入同名字段而不触发 ``KeyError``。
"""

from __future__ import annotations

import logging
import sys
from contextvars import ContextVar

# 当前协程上下文的请求 ID；非请求期间默认为 "-"
request_id_var: ContextVar[str] = ContextVar("request_id", default="-")

LOG_FORMAT = "%(asctime)s %(levelname)-5s [%(request_id)s] %(name)s: %(message)s"


class RequestIdFilter(logging.Filter):
    """日志过滤器：当日志记录未显式携带 ``request_id`` 时注入当前请求上下文 ID。"""

    def filter(self, record: logging.LogRecord) -> bool:
        """在不覆盖调用方显式 ``extra`` 字段的前提下补齐 ``request_id`` 属性。"""
        existing = record.__dict__.get("request_id")
        if existing is None or existing == "":
            record.request_id = request_id_var.get()
        return True


def setup_logging(level: str = "INFO") -> None:
    """初始化根日志处理器与输出格式。

    支持幂等调用：若此前已安装本应用的日志处理器，会先移除旧处理器以避免重复打印。
    处理器插入到根日志器首位，确保 ``RequestIdFilter`` 先于其他挂载处理器（如测试捕获器）执行。

    :param level: 日志级别（DEBUG / INFO / WARNING / ERROR）。
    """
    root_logger = logging.getLogger()
    for existing in list(root_logger.handlers):
        if getattr(existing, "_my_agent_handler", False):
            root_logger.removeHandler(existing)

    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(logging.Formatter(LOG_FORMAT, defaults={"request_id": "-"}))
    handler.addFilter(RequestIdFilter())
    handler._my_agent_handler = True  # type: ignore[attr-defined]

    normalized_level = level.upper()
    root_logger.handlers.insert(0, handler)
    root_logger.setLevel(normalized_level)

    # 降低 uvicorn 默认访问日志级别，统一由应用请求中间件输出带 request_id 的访问日志；
    # 同时钳制第三方 HTTP/SDK 日志器至 WARNING，防止 DEBUG 模式下打印密钥或对话报文
    for noisy_logger in (
        "uvicorn.access",
        "openai",
        "httpx",
        "httpcore",
        "httpx2",
        "httpcore2",
    ):
        logging.getLogger(noisy_logger).setLevel(logging.WARNING)
    logging.getLogger(__name__).info("日志系统初始化完成 level=%s", normalized_level)
