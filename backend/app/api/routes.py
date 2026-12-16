"""HTTP 路由定义。"""

from __future__ import annotations

import logging
from typing import Any

from fastapi import APIRouter, Depends

from app import __version__
from app.api.deps import require_access_token
from app.api.schemas import ErrorResponse, HealthOut

logger = logging.getLogger(__name__)

# 所有 /api 业务接口共享的鉴权失败响应契约声明
COMMON_API_RESPONSES: dict[int | str, dict[str, Any]] = {
    401: {"model": ErrorResponse, "description": "访问令牌缺失或无效"},
}


def create_api_router() -> APIRouter:
    """创建挂载于 ``/api`` 前缀下并统一启用个人访问令牌鉴权的业务路由器。"""
    return APIRouter(
        prefix="/api",
        dependencies=[Depends(require_access_token)],
        responses=COMMON_API_RESPONSES,
    )


api_router = create_api_router()
health_router = APIRouter()


@health_router.get("/health", response_model=HealthOut, tags=["system"])
async def health() -> HealthOut:
    """进程健康检查接口：确认应用进程能够正常响应 HTTP 请求（无需访问令牌）。"""
    logger.debug("健康检查通过 version=%s", __version__)
    return HealthOut(status="ok", version=__version__)
