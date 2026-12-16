"""全局异常处理器：将业务异常、参数校验错误与 HTTP 异常统一转换为 ``ErrorResponse``。"""

from __future__ import annotations

import logging
import re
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
INTERNAL_ERROR_MESSAGE = "服务内部错误"

# 允许直接拼入校验错误位置路径的安全字段标识格式（防止动态字典键带入任意外部字符串）
_SAFE_LOC_SEGMENT = re.compile(r"^[A-Za-z0-9_-]{1,64}$")

# 受控的 Pydantic 校验错误类型到中文说明白名单映射（绝不读取可能含原始输入值的 err["msg"]）
_VALIDATION_TYPE_MESSAGES: dict[str, str] = {
    "json_invalid": "JSON 格式不合法",
    "missing": "缺少必填字段",
    "extra_forbidden": "包含未定义的额外字段",
    "string_type": "必须为字符串",
    "string_too_short": "字符串长度不足",
    "string_too_long": "字符串超出最大长度",
    "string_pattern_mismatch": "字符串格式不匹配",
    "int_type": "必须为整数",
    "int_parsing": "整数格式不合法",
    "float_type": "必须为数字",
    "float_parsing": "数字格式不合法",
    "bool_type": "必须为布尔值",
    "bool_parsing": "布尔值格式不合法",
    "greater_than": "数值必须大于下限",
    "greater_than_equal": "数值不能小于下限",
    "less_than": "数值必须小于上限",
    "less_than_equal": "数值不能大于上限",
    "too_short": "元素数量或长度不足",
    "too_long": "元素数量或长度超出上限",
    "literal_error": "不在允许的取值范围内",
    "enum": "不在允许的枚举范围内",
    "value_error": "参数值未通过校验",
    "assertion_error": "参数值未通过校验",
}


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


def _sanitize_loc(raw_loc: tuple[object, ...] | list[object], err_type: str) -> str:
    """清洗参数错误字段路径：剥离未声明的额外字段名，并对非常规动态键名做占位替换。"""
    segments = list(raw_loc)
    if err_type == "extra_forbidden" and len(segments) > 1:
        segments = segments[:-1]

    cleaned: list[str] = []
    for item in segments:
        if isinstance(item, int):
            cleaned.append(str(item))
        elif isinstance(item, str) and _SAFE_LOC_SEGMENT.match(item):
            cleaned.append(item)
        else:
            cleaned.append("<key>")
    return ".".join(cleaned) or "request"


def _format_validation_errors(exc: RequestValidationError) -> str:
    """基于错误类型白名单生成参数校验失败摘要，不读取 ``msg``/``input``/``ctx`` 以彻底脱敏。"""
    parts: list[str] = []
    for err in exc.errors():
        err_type = str(err.get("type", ""))
        raw_loc = err.get("loc", ())
        loc = _sanitize_loc(raw_loc if isinstance(raw_loc, (tuple, list)) else (), err_type)
        reason = _VALIDATION_TYPE_MESSAGES.get(err_type, "参数校验未通过")
        parts.append(f"{loc}: {reason}")
    return "; ".join(parts) if parts else "请求参数格式不合法"


def _safe_http_detail(status_code: int, detail: object) -> str:
    """提取安全的 HTTP 错误说明：5xx 一律隐藏内部详情，4xx 非字符串回退至标准状态短语。"""
    if status_code >= 500:
        return INTERNAL_ERROR_MESSAGE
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
    # 500 内部错误始终隐藏底层异常细节，仅返回固定安全提示
    safe_message = INTERNAL_ERROR_MESSAGE if exc.status_code == 500 else exc.message
    return error_response(exc.status_code, exc.code, safe_message, extra_headers=exc.headers)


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
    """拦截框架层 ``HTTPException``（如 404/405/5xx），保留协议头并归一化为统一错误结构。"""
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
