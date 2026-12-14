"""HTTP 请求上下文中间件：生成请求 ID、记录请求起止耗时并兜底未预期异常。"""

from __future__ import annotations

import logging
import time
import uuid
from collections.abc import Awaitable, Callable

from fastapi import Request, Response
from fastapi.responses import JSONResponse

from app.logging_config import request_id_var

logger = logging.getLogger(__name__)

REQUEST_ID_HEADER = "X-Request-ID"


def new_request_id() -> str:
    """生成服务端唯一请求 ID，格式为 ``req_<16位十六进制>``。"""
    return f"req_{uuid.uuid4().hex[:16]}"


async def request_context_middleware(
    request: Request,
    call_next: Callable[[Request], Awaitable[Response]],
) -> Response:
    """为每个 HTTP 请求注入服务端生成的请求 ID，并输出请求生命周期日志。

    请求 ID 不采信客户端传入头，防止伪造污染日志链路。若下游抛出未捕获异常，
    则在此记录异常堆栈并返回带 ``request_id`` 的 500 JSON 响应。
    """
    request_id = new_request_id()
    context_token = request_id_var.set(request_id)
    request.state.request_id = request_id
    started_at = time.perf_counter()
    logger.info("请求开始 %s %s", request.method, request.url.path)

    try:
        try:
            response = await call_next(request)
        except Exception:
            logger.exception("请求处理出现未捕获异常 %s %s", request.method, request.url.path)
            response = JSONResponse(
                status_code=500,
                content={
                    "error": {
                        "code": "INTERNAL_ERROR",
                        "message": "服务内部错误",
                        "request_id": request_id,
                    }
                },
            )

        response.headers[REQUEST_ID_HEADER] = request_id
        elapsed_ms = (time.perf_counter() - started_at) * 1000
        logger.info(
            "请求结束 %s %s status=%d elapsed_ms=%.2f",
            request.method,
            request.url.path,
            response.status_code,
            elapsed_ms,
        )
        return response
    finally:
        request_id_var.reset(context_token)
