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
from app.api.errors import register_error_handlers
from app.api.middleware import request_context_middleware
from app.api.routes import api_router, health_router
from app.config import Settings, get_settings
from app.logging_config import setup_logging

logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    """管理应用启动与关闭生命周期，输出关键状态日志。"""
    logger.info("服务启动完成 version=%s", __version__)
    yield
    logger.info("服务已关闭")


def create_app(settings: Settings | None = None) -> FastAPI:
    """创建并配置 FastAPI 应用实例。

    :param settings: 可选配置对象；未传入时从环境变量或 ``.env`` 加载。
    :return: 组装完毕的 FastAPI 应用实例。
    """
    # 先读配置（日志级别来自配置），再初始化日志；配置相关日志必须放在 setup_logging 之后
    resolved_settings = settings or get_settings()
    setup_logging(resolved_settings.log_level)
    logger.info(
        "配置加载完成 source=%s log_level=%s",
        "injected" if settings else "env",
        resolved_settings.log_level,
    )

    app = FastAPI(
        title="My Agent API",
        version=__version__,
        lifespan=lifespan,
    )
    app.state.settings = resolved_settings

    app.middleware("http")(request_context_middleware)
    register_error_handlers(app)
    app.include_router(health_router)
    app.include_router(api_router)

    logger.info("应用实例组装完成 version=%s", __version__)
    return app
