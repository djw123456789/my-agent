"""HTTP 接口依赖注入：配置读取与个人访问令牌（Bearer Token）鉴权。"""

from __future__ import annotations

import hashlib
import logging
import secrets

from fastapi import Depends, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from app.chat.service import ChatService
from app.config import Settings
from app.errors import UnauthorizedError

logger = logging.getLogger(__name__)

# auto_error=False：由 require_access_token 统一抛出带 request_id 的 UnauthorizedError；
# 保留该安全方案依赖可让 FastAPI 自动在 OpenAPI (/docs) 中注册 Authorize 按钮。
bearer_scheme = HTTPBearer(
    auto_error=False,
    description="个人访问令牌（格式：Authorization: Bearer <token>）",
)


def get_settings_dep(request: Request) -> Settings:
    """从应用状态中获取当前生效的服务端配置。"""
    return request.app.state.settings


def get_chat_service(request: Request) -> ChatService:
    """从应用状态中获取对话核心业务服务。"""
    return request.app.state.chat_service


def get_request_id(request: Request) -> str:
    """读取请求上下文中间件为当前 HTTP 请求生成的唯一请求 ID。"""
    return request.state.request_id


def _constant_time_token_equals(provided: str, expected: str) -> bool:
    """以常量时间比对两个令牌字符串，先做 SHA-256 摘要以避免泄露令牌长度并兼容任意 UTF-8 字符。"""
    provided_digest = hashlib.sha256(provided.encode("utf-8")).digest()
    expected_digest = hashlib.sha256(expected.encode("utf-8")).digest()
    return secrets.compare_digest(provided_digest, expected_digest)


def _client_host(request: Request) -> str:
    """提取请求来源客户端地址，未知时返回 ``-``。"""
    return request.client.host if request.client and request.client.host else "-"


def require_access_token(
    request: Request,
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
    settings: Settings = Depends(get_settings_dep),
) -> None:
    """校验 ``Authorization: Bearer <token>`` 请求头。

    鉴权失败时在日志中仅记录受控的原因分类枚举，绝不记录原始请求头、scheme 片段或令牌内容。

    :raises UnauthorizedError: 请求未携带合法的个人访问令牌。
    """
    auth_headers = request.headers.getlist("Authorization")
    if not auth_headers or (len(auth_headers) == 1 and not auth_headers[0].strip()):
        logger.info(
            "访问令牌校验未通过 reason=missing_header method=%s path=%s client=%s",
            request.method,
            request.url.path,
            _client_host(request),
        )
        raise UnauthorizedError()

    if len(auth_headers) > 1:
        logger.info(
            "访问令牌校验未通过 reason=malformed_header method=%s path=%s client=%s",
            request.method,
            request.url.path,
            _client_host(request),
        )
        raise UnauthorizedError()

    raw_header = auth_headers[0]

    parts = raw_header.strip().split(None, 1)
    if parts[0].lower() != "bearer":
        logger.info(
            "访问令牌校验未通过 reason=invalid_scheme method=%s path=%s client=%s",
            request.method,
            request.url.path,
            _client_host(request),
        )
        raise UnauthorizedError()

    if len(parts) < 2 or credentials is None:
        logger.info(
            "访问令牌校验未通过 reason=malformed_header method=%s path=%s client=%s",
            request.method,
            request.url.path,
            _client_host(request),
        )
        raise UnauthorizedError()

    provided_token = parts[1].strip()
    if not provided_token or any(ch.isspace() for ch in provided_token):
        logger.info(
            "访问令牌校验未通过 reason=malformed_header method=%s path=%s client=%s",
            request.method,
            request.url.path,
            _client_host(request),
        )
        raise UnauthorizedError()

    expected_token = settings.access_token.get_secret_value()
    if not _constant_time_token_equals(provided_token, expected_token):
        logger.info(
            "访问令牌校验未通过 reason=token_mismatch method=%s path=%s client=%s",
            request.method,
            request.url.path,
            _client_host(request),
        )
        raise UnauthorizedError()

    logger.debug("访问令牌校验通过 method=%s path=%s", request.method, request.url.path)
