"""HTTP 路由定义。"""

from __future__ import annotations

import logging

from fastapi import APIRouter

from app import __version__
from app.api.schemas import HealthOut

logger = logging.getLogger(__name__)

health_router = APIRouter()


@health_router.get("/health", response_model=HealthOut, tags=["system"])
async def health() -> HealthOut:
    """进程健康检查接口：确认应用进程能够正常响应 HTTP 请求。"""
    logger.debug("健康检查通过 version=%s", __version__)
    return HealthOut(status="ok", version=__version__)
