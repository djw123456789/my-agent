"""全局异常处理器：将业务异常、参数校验错误与 HTTP 异常统一转换为 ``ErrorResponse``。"""

from __future__ import annotations

import logging
from collections.abc import Mapping
from http import HTTPStatus

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.api.schemas import ErrorBody, ErrorResponse
from app.errors import AppError
from app.logging_config import request_id_var

logger = logging.getLogger(__name__)

REQUEST_ID_HEADER = "X-Request-ID"


def error_response(
    status_code: int,
    code: str,
    message: str,
    extra_headers: Mapping[str, str] | None = None,
) -> JSONResponse:
    """构造标准错误 JSON 响应，并确保响应头与响应体携带同一个 ``request_id``。

    :param status_code: HTTP 状态码。
    :param code: 机器可读错误码。
    :param message: 面向用户的错误说明。
    :param extra_headers: 需保留的协议头（如 405 的 ``Allow``、429 的 ``Retry-After``）。
    """
    request_id = request_id_var.get()
    payload = ErrorResponse(
        error=ErrorBody(code=code, message=message, request_id=request_id),
    )
    headers = {
        key: value
        for key, value in (extra_headers or {}).items()
        if key.lower() != REQUEST_ID_HEADER.lower()
    }
    headers[REQUEST_ID_HEADER] = request_id
    return JSONResponse(
        status_code=status_code,
        content=payload.model_dump(),
        headers=headers,
    )


def _format_validation_errors(exc: RequestValidationError) -> str:
    """提取校验失败的字段路径与原因摘要，刻意丢弃原始 input 值以防敏感内容外泄。"""
    parts: list[str] = []
    for err in exc.errors():
        raw_loc = err.get("loc", ())
        loc = ".".join(str(item) for item in raw_loc) or "request"
        msg = str(err.get("msg", "参数校验失败"))
        parts.append(f"{loc}: {msg}")
    return "; ".join(parts) if parts else "请求参数格式不合法"


def _safe_http_detail(status_code: int, detail: object) -> str:
    """提取安全的 HTTP 错误说明；非空字符串以外的对象回退至标准 HTTP 状态短语。"""
    if isinstance(detail, str) and detail.strip():
        return detail
    try:
        return HTTPStatus(status_code).phrase
    except ValueError:
        return "请求处理失败"


async def handle_app_error(request: Request, exc: Exception) -> JSONResponse:
    """拦截可预期业务异常 ``AppError``，按 4xx/5xx 分级打日志并返回统一错误。"""
    assert isinstance(exc, AppError)
    log_fn = logger.warning if exc.status_code >= 500 else logger.info
    log_fn(
        "业务异常 method=%s path=%s status=%d code=%s",
        request.method,
        request.url.path,
        exc.status_code,
        exc.code,
    )
    return error_response(exc.status_code, exc.code, exc.message)


async def handle_validation_error(request: Request, exc: Exception) -> JSONResponse:
    """拦截请求参数校验失败，脱敏输出字段与原因，统一返回 422 ``VALIDATION_ERROR``。"""
    assert isinstance(exc, RequestValidationError)
    summary = _format_validation_errors(exc)
    logger.info(
        "请求参数校验失败 method=%s path=%s error_count=%d summary=%s",
        request.method,
        request.url.path,
        len(exc.errors()),
        summary,
    )
    return error_response(422, "VALIDATION_ERROR", f"请求参数不合法：{summary}")


async def handle_http_exception(request: Request, exc: Exception) -> JSONResponse:
    """拦截框架层 ``HTTPException``（如 404/405），保留协议头并归一化为统一错误结构。"""
    assert isinstance(exc, StarletteHTTPException)
    code = f"HTTP_{exc.status_code}"
    message = _safe_http_detail(exc.status_code, exc.detail)
    log_fn = logger.warning if exc.status_code >= 500 else logger.info
    log_fn(
        "HTTP 路由异常 method=%s path=%s status=%d code=%s",
        request.method,
        request.url.path,
        exc.status_code,
        code,
    )
    return error_response(exc.status_code, code, message, extra_headers=exc.headers)


def register_error_handlers(app: FastAPI) -> None:
    """向 FastAPI 应用实例注册统一异常处理器。"""
    app.add_exception_handler(AppError, handle_app_error)
    app.add_exception_handler(RequestValidationError, handle_validation_error)
    app.add_exception_handler(StarletteHTTPException, handle_http_exception)
    logger.debug("统一异常处理器注册完成")
