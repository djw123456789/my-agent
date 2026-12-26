"""FastAPI 应用组装入口。

本地开发启动命令（在 ``backend`` 目录下执行）::

    uv run uvicorn app.main:create_app --factory --reload
"""

from __future__ import annotations

import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI

from app import __version__
from app.agent.llm_responder import LlmResponder
from app.agent.responder import FixedResponder, Responder
from app.api.errors import register_error_handlers
from app.api.middleware import request_context_middleware
from app.api.routes import api_router, health_router
from app.api.web import mount_web
from app.chat.service import ChatService
from app.chat.sqlite_store import SQLiteConversationStore
from app.chat.store import ConversationStore
from app.config import Settings, get_settings
from app.logging_config import setup_logging

logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    """管理应用启动与关闭生命周期，输出关键状态日志。"""
    logger.info("服务启动完成 version=%s", __version__)
    yield
    logger.info("服务已关闭")


def create_app(
    settings: Settings | None = None,
    store: ConversationStore | None = None,
    responder: Responder | None = None,
) -> FastAPI:
    """创建并配置 FastAPI 应用实例。

    所有核心依赖均支持外部注入，便于测试替换配置、会话存储或回复生成器。

    :param settings: 可选配置对象；未传入时从环境变量或 ``.env`` 加载。
    :param store: 可选会话存储实现；默认使用 SQLite 存储。
    :param responder: 可选回复生成器实现；默认按 ``responder_mode`` 组装真实或固定回复生成器。
    :return: 组装完毕的 FastAPI 应用实例。
    """
    # 先读配置（日志级别来自配置），再初始化日志；配置相关日志必须放在 setup_logging 之后
    resolved_settings = settings or get_settings()
    setup_logging(resolved_settings.log_level)
    logger.info(
        "配置加载完成 source=%s log_level=%s responder_mode=%s model=%s "
        "max_input_chars=%d timeout_s=%.1f",
        "injected" if settings else "env",
        resolved_settings.log_level,
        resolved_settings.responder_mode,
        resolved_settings.llm_model if resolved_settings.responder_mode == "llm" else "-",
        resolved_settings.max_input_chars,
        resolved_settings.reply_timeout_seconds,
    )

    app = FastAPI(
        title="My Agent API",
        version=__version__,
        lifespan=lifespan,
    )
    if resolved_settings.web_dist is not None:
        mount_web(app, resolved_settings.web_dist)

    resolved_store = (
        store if store is not None else SQLiteConversationStore(resolved_settings.db_path)
    )
    if responder is not None:
        resolved_responder = responder
    elif resolved_settings.responder_mode == "fixed":
        resolved_responder = FixedResponder(
            delay_seconds=resolved_settings.fixed_reply_delay_seconds,
        )
    else:
        resolved_responder = LlmResponder.from_settings(resolved_settings)
    chat_service = ChatService(
        store=resolved_store,
        responder=resolved_responder,
        max_input_chars=resolved_settings.max_input_chars,
        reply_timeout_seconds=resolved_settings.reply_timeout_seconds,
    )

    app.state.settings = resolved_settings
    app.state.chat_service = chat_service

    app.middleware("http")(request_context_middleware)
    register_error_handlers(app)
    app.include_router(health_router)
    app.include_router(api_router)

    logger.info(
        "应用实例组装完成 version=%s store=%s responder=%s",
        __version__,
        type(resolved_store).__name__,
        type(resolved_responder).__name__,
    )
    return app
