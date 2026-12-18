"""个人 AI 助手 HTTP 接口客户端：复用网页端接口契约，统一转换响应与错误结构。"""

from __future__ import annotations

import logging
import time
import urllib.parse
import uuid
from dataclasses import dataclass
from typing import Any

import httpx

logger = logging.getLogger(__name__)


@dataclass
class ApiError(Exception):
    """服务端返回的非 2xx 统一业务错误或协议格式异常。

    :ivar status_code: HTTP 状态码。
    :ivar code: 机器可读错误码（如 ``REPLY_TIMEOUT``、``UNAUTHORIZED``）。
    :ivar message: 面向用户的错误说明。
    :ivar request_id: 服务端生成的请求 ID，供按 ID 检索服务端日志。
    """

    status_code: int
    code: str
    message: str
    request_id: str | None

    def __str__(self) -> str:
        """格式化为单行终端可读的错误描述。"""
        req_label = self.request_id or "未知"
        return f"[{self.code}] {self.message}（请求 ID：{req_label}）"


class ConnectionFailedError(Exception):
    """网络连接失败或客户端传输超时，未收到完整 HTTP 响应。"""


def new_client_message_id() -> str:
    """生成终端侧唯一的幂等消息标识，失败重试同一条消息时须原样复用。"""
    return f"cli_{uuid.uuid4().hex}"


def _encode_conversation_id(conversation_id: str) -> str:
    """校验并对会话 ID 做单段 URL 编码，防止 ``/``、``?``、``..`` 等字符引发路径越界。"""
    cleaned = conversation_id.strip()
    if not cleaned or cleaned in {".", ".."}:
        raise ValueError("会话 ID 不能为空或相对路径标识")
    return urllib.parse.quote(cleaned, safe="")


class ApiClient:
    """个人 AI 助手同步 HTTP 客户端。

    所有日志仅输出请求方法、路径、状态码、请求 ID、字符数与耗时，绝不记录令牌与消息正文。
    """

    def __init__(
        self,
        base_url: str,
        token: str | None = None,
        *,
        timeout: float = 60.0,
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        """初始化 HTTP 客户端连接池。

        :param base_url: 服务端根地址，如 ``http://127.0.0.1:8000``。
        :param token: 个人访问令牌；仅访问公开的 ``/health`` 时可为 None。
        :param timeout: 单次 HTTP 请求超时秒数（应略大于服务端回复生成超时）。
        :param transport: 可选自定义传输层，供单元测试注入 ``MockTransport``。
        """
        normalized_base = base_url.strip().rstrip("/")
        if not normalized_base.startswith(("http://", "https://")):
            raise ValueError("服务地址必须以 http:// 或 https:// 开头")
        if timeout <= 0:
            raise ValueError("HTTP 超时时间必须大于 0 秒")

        headers: dict[str, str] = {}
        if token is not None:
            headers["Authorization"] = f"Bearer {token}"

        self._http = httpx.Client(
            base_url=normalized_base,
            headers=headers,
            timeout=timeout,
            transport=transport,
            # 个人版服务端通常位于本机回环地址或 SSH 隧道，禁用系统/环境代理解析，
            # 避免请求被系统代理改写（如后端未启动时误收 502）或将令牌转发给代理。
            trust_env=False,
        )
        logger.debug("客户端初始化完成 base_url=%s timeout_s=%.1f", normalized_base, timeout)

    def close(self) -> None:
        """关闭底层 HTTP 连接池。"""
        self._http.close()

    def __enter__(self) -> ApiClient:
        """进入上下文管理器。"""
        return self

    def __exit__(self, *exc_info: object) -> None:
        """退出上下文管理器时自动关闭连接池。"""
        self.close()

    def health(self) -> dict[str, Any]:
        """调用公开的 ``GET /health`` 接口检查服务进程状态。"""
        data = self._request("GET", "/health")
        self._require_text_field(data, "status", "健康检查响应")
        self._require_text_field(data, "version", "健康检查响应")
        return data

    def create_conversation(self, title: str | None = None) -> dict[str, Any]:
        """调用 ``POST /api/conversations`` 创建新会话。"""
        cleaned_title = (title or "").strip()
        payload = {"title": cleaned_title} if cleaned_title else None
        data = self._request("POST", "/api/conversations", json=payload)
        self._require_text_field(data, "conversation_id", "创建会话响应")
        return data

    def list_conversations(self) -> list[dict[str, Any]]:
        """调用 ``GET /api/conversations`` 按最近活动顺序获取会话列表。"""
        data = self._request("GET", "/api/conversations")
        return self._require_item_list(data, "服务端返回的会话列表结构异常")

    def list_messages(self, conversation_id: str) -> list[dict[str, Any]]:
        """调用 ``GET /api/conversations/{id}/messages`` 获取已完成的消息历史。"""
        encoded_id = _encode_conversation_id(conversation_id)
        data = self._request("GET", f"/api/conversations/{encoded_id}/messages")
        return self._require_item_list(data, "服务端返回的消息历史结构异常")

    def send_message(
        self,
        conversation_id: str,
        text: str,
        *,
        client_message_id: str | None = None,
    ) -> dict[str, Any]:
        """调用 ``POST /api/conversations/{id}/messages`` 发送单条消息并同步等待回复。

        :param conversation_id: 目标会话 ID。
        :param text: 用户消息文本。
        :param client_message_id: 客户端幂等标识；省略时自动生成，重试时须原样传入。
        """
        encoded_id = _encode_conversation_id(conversation_id)
        resolved_msg_id = client_message_id or new_client_message_id()
        logger.info(
            "准备发送消息 client_message_id=%s input_chars=%d",
            resolved_msg_id,
            len(text),
        )
        data = self._request(
            "POST",
            f"/api/conversations/{encoded_id}/messages",
            json={"client_message_id": resolved_msg_id, "text": text},
        )
        reply = data.get("reply")
        if not isinstance(reply, dict):
            raise self._invalid_response("服务端返回的助手回复结构异常")
        self._require_text_field(reply, "content", "助手回复", allow_empty=True)
        return data

    def _request(self, method: str, path: str, **kwargs: Any) -> dict[str, Any]:
        """发送底层 HTTP 请求并统一解析 JSON 或转换异常。"""
        started_at = time.perf_counter()
        logger.debug("HTTP 请求开始 %s %s", method, path)
        try:
            response = self._http.request(method, path, **kwargs)
        except httpx.HTTPError as exc:
            elapsed_ms = (time.perf_counter() - started_at) * 1000
            logger.warning(
                "HTTP 请求传输失败 %s %s exc_type=%s elapsed_ms=%.1f",
                method,
                path,
                type(exc).__name__,
                elapsed_ms,
            )
            raise ConnectionFailedError(
                f"无法连接服务端或网络超时（{type(exc).__name__}）"
            ) from exc

        elapsed_ms = (time.perf_counter() - started_at) * 1000
        request_id = response.headers.get("X-Request-ID")
        logger.info(
            "HTTP 响应完成 %s %s status=%d request_id=%s elapsed_ms=%.1f",
            method,
            path,
            response.status_code,
            request_id or "-",
            elapsed_ms,
        )

        if response.is_success:
            try:
                parsed = response.json()
            except ValueError as exc:
                raise ApiError(
                    status_code=response.status_code,
                    code="INVALID_RESPONSE",
                    message="服务端返回了无法解析的响应格式",
                    request_id=request_id,
                ) from exc
            if not isinstance(parsed, dict):
                raise ApiError(
                    status_code=response.status_code,
                    code="INVALID_RESPONSE",
                    message="服务端返回了非对象结构的 JSON 响应",
                    request_id=request_id,
                )
            return parsed

        raise self._to_api_error(response, request_id)

    @staticmethod
    def _to_api_error(response: httpx.Response, header_request_id: str | None) -> ApiError:
        """从非 2xx 响应中解析标准 ``ErrorResponse``，非标准响应时安全退化且不回显原始正文。"""
        try:
            payload = response.json()
            if isinstance(payload, dict) and isinstance(payload.get("error"), dict):
                err_obj = payload["error"]
                code = err_obj.get("code")
                message = err_obj.get("message")
                body_req_id = err_obj.get("request_id")
                if isinstance(code, str) and isinstance(message, str):
                    resolved_req_id = (
                        body_req_id
                        if isinstance(body_req_id, str) and body_req_id
                        else header_request_id
                    )
                    return ApiError(
                        status_code=response.status_code,
                        code=code,
                        message=message,
                        request_id=resolved_req_id,
                    )
        except ValueError:
            logger.debug("非 2xx 响应体不是有效 JSON status=%d", response.status_code)

        return ApiError(
            status_code=response.status_code,
            code=f"HTTP_{response.status_code}",
            message=response.reason_phrase or "请求处理失败",
            request_id=header_request_id,
        )

    @staticmethod
    def _invalid_response(message: str) -> ApiError:
        """构造 2xx 但不符合接口契约的协议异常。"""
        return ApiError(
            status_code=200,
            code="INVALID_RESPONSE",
            message=message,
            request_id=None,
        )

    @classmethod
    def _require_text_field(
        cls,
        data: dict[str, Any],
        field: str,
        context: str,
        *,
        allow_empty: bool = False,
    ) -> str:
        """校验响应中的必填文本字段，缺失、类型不符或为空白时统一抛出协议异常。"""
        value = data.get(field)
        if not isinstance(value, str) or (not allow_empty and not value.strip()):
            raise cls._invalid_response(f"服务端返回的{context}缺少有效字段 {field}")
        return value

    @classmethod
    def _require_item_list(cls, data: dict[str, Any], error_message: str) -> list[dict[str, Any]]:
        """校验响应列表字段及每个列表项均为对象，防止展示层因格式不符而崩溃。"""
        items = data.get("items")
        if not isinstance(items, list) or not all(isinstance(item, dict) for item in items):
            raise cls._invalid_response(error_message)
        return items
