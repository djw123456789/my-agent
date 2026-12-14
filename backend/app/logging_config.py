"""日志初始化与请求 ID 上下文管理。

通过 ``ContextVar`` 在异步调用链中传递当前请求的 ``request_id``。
请求 ID 在 **日志记录创建时** 由自定义 ``LogRecord`` 工厂写入，而不是挂在某个处理器上，
因此无论日志最终交给哪个处理器（控制台、文件、pytest caplog），都能拿到 ``[req_xxx]`` 标识。
"""

from __future__ import annotations

import logging
import sys
from contextvars import ContextVar
from typing import Any

# 当前协程上下文的请求 ID；非请求期间默认为 "-"
request_id_var: ContextVar[str] = ContextVar("request_id", default="-")

LOG_FORMAT = "%(asctime)s %(levelname)-5s [%(request_id)s] %(name)s: %(message)s"

# 安装自定义工厂前的原始 LogRecord 工厂；为 None 表示尚未安装
_original_record_factory: Any = None


def install_request_id_record_factory() -> None:
    """安装 LogRecord 工厂，使每条日志在创建时自动带上当前请求 ID。

    幂等：重复调用只会安装一次，避免工厂被层层包裹。
    """
    global _original_record_factory
    if _original_record_factory is not None:
        return

    original = logging.getLogRecordFactory()

    def record_factory(*args: Any, **kwargs: Any) -> logging.LogRecord:
        """创建日志记录并附加 ``request_id`` 属性。"""
        record = original(*args, **kwargs)
        record.request_id = request_id_var.get()
        return record

    _original_record_factory = original
    logging.setLogRecordFactory(record_factory)


def setup_logging(level: str = "INFO") -> None:
    """初始化根日志处理器与输出格式。

    支持幂等调用：若此前已安装本应用的日志处理器，会先移除旧处理器以避免重复打印。

    :param level: 日志级别（DEBUG / INFO / WARNING / ERROR）。
    """
    install_request_id_record_factory()

    root_logger = logging.getLogger()
    for existing in list(root_logger.handlers):
        if getattr(existing, "_my_agent_handler", False):
            root_logger.removeHandler(existing)

    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(logging.Formatter(LOG_FORMAT))
    handler._my_agent_handler = True  # type: ignore[attr-defined]

    normalized_level = level.upper()
    root_logger.addHandler(handler)
    root_logger.setLevel(normalized_level)

    # 降低 uvicorn 默认访问日志级别，统一由应用请求中间件输出带 request_id 的访问日志
    logging.getLogger("uvicorn.access").setLevel(logging.WARNING)
    logging.getLogger(__name__).info("日志系统初始化完成 level=%s", normalized_level)
