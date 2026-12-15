"""统一异常处理测试：覆盖业务异常、参数校验异常、HTTP 路由异常与脱敏保护。"""

from __future__ import annotations

import re

import httpx
import pytest
from pydantic import BaseModel, Field
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.api.schemas import ErrorBody, ErrorResponse
from app.config import Settings
from app.errors import (
    AppError,
    ConversationBusyError,
    ConversationNotFoundError,
    InputInvalidError,
    ReplyFailedError,
    ReplyTimeoutError,
    TurnInProgressError,
    UnauthorizedError,
)
from app.main import create_app

REQUEST_ID_PATTERN = re.compile(r"^req_[0-9a-f]{16}$")


class ProbePayload(BaseModel):
    """用于触发 Pydantic 参数校验错误的测试请求体。"""

    count: int = Field(gt=0)
    tag: str = Field(pattern=r"^[a-z]+$")


def make_settings() -> Settings:
    """构造隔离的测试配置，不读取本地 .env 文件。"""
    return Settings(_env_file=None, log_level="INFO")  # type: ignore[call-arg]


def assert_unified_error(
    response: httpx.Response,
    expected_status: int,
    expected_code: str,
) -> dict[str, str]:
    """断言响应符合统一错误契约，且响应头与响应体中的 request_id 完全一致。"""
    assert response.status_code == expected_status, response.text
    parsed = ErrorResponse.model_validate(response.json())
    assert isinstance(parsed.error, ErrorBody)
    assert parsed.error.code == expected_code
    assert REQUEST_ID_PATTERN.match(parsed.error.request_id)
    assert response.headers["X-Request-ID"] == parsed.error.request_id
    return response.json()["error"]


@pytest.mark.parametrize(
    ("error_cls", "expected_status", "expected_code", "expected_log_level"),
    [
        (UnauthorizedError, 401, "UNAUTHORIZED", "INFO"),
        (ConversationNotFoundError, 404, "CONVERSATION_NOT_FOUND", "INFO"),
        (InputInvalidError, 422, "INPUT_INVALID", "INFO"),
        (TurnInProgressError, 409, "TURN_IN_PROGRESS", "INFO"),
        (ConversationBusyError, 409, "CONVERSATION_BUSY", "INFO"),
        (ReplyFailedError, 502, "REPLY_FAILED", "WARN"),
        (ReplyTimeoutError, 504, "REPLY_TIMEOUT", "WARN"),
    ],
)
async def test_app_error_subclasses_return_unified_json_and_log_by_severity(
    error_cls: type[AppError],
    expected_status: int,
    expected_code: str,
    expected_log_level: str,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """验证各标准业务异常均转换为对应状态码与错误码，并按 4xx/5xx 分级输出追踪日志。"""
    app = create_app(settings=make_settings())

    @app.get("/raise-default")
    async def raise_default() -> dict[str, str]:
        """抛出带默认文案的业务异常。"""
        raise error_cls()

    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app),
        base_url="http://test",
    ) as client:
        response = await client.get("/raise-default")

    error = assert_unified_error(response, expected_status, expected_code)
    assert error["message"] == error_cls.default_message

    output = capsys.readouterr().out
    assert f"[{error['request_id']}] app.api.errors: 业务异常" in output
    assert f"code={expected_code}" in output
    assert expected_log_level in output


async def test_app_error_allows_custom_message() -> None:
    """验证业务异常支持覆盖默认提示文案，同时保持稳定错误码。"""
    app = create_app(settings=make_settings())

    @app.get("/custom-msg")
    async def custom_msg() -> dict[str, str]:
        """抛出自定义提示文案的输入异常。"""
        raise InputInvalidError("消息长度不能超过 4000 个字符")

    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app),
        base_url="http://test",
    ) as client:
        response = await client.get("/custom-msg")

    error = assert_unified_error(response, 422, "INPUT_INVALID")
    assert error["message"] == "消息长度不能超过 4000 个字符"


async def test_http_exceptions_use_unified_format_and_preserve_protocol_headers() -> None:
    """验证 404/405 及带自定义响应头或非字符串 detail 的 HTTPException 均被安全归一化。"""
    app = create_app(settings=make_settings())

    @app.get("/rate-limited")
    async def rate_limited() -> dict[str, str]:
        """模拟携带协议头与非字符串 detail 的框架层 HTTPException。"""
        raise StarletteHTTPException(
            status_code=429,
            detail={"internal_secret": "do-not-leak"},  # type: ignore[arg-type]
            headers={"Retry-After": "15"},
        )

    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app),
        base_url="http://test",
    ) as client:
        not_found = await client.get("/unknown-endpoint")
        wrong_method = await client.post("/health")
        limited = await client.get("/rate-limited")

    assert_unified_error(not_found, 404, "HTTP_404")

    assert_unified_error(wrong_method, 405, "HTTP_405")
    assert "GET" in wrong_method.headers.get("allow", "")

    limited_error = assert_unified_error(limited, 429, "HTTP_429")
    assert limited.headers.get("Retry-After") == "15"
    assert limited_error["message"] == "Too Many Requests"
    assert "do-not-leak" not in limited.text


async def test_validation_error_redacts_raw_user_input_in_response_and_logs(
    capsys: pytest.CaptureFixture[str],
) -> None:
    """验证请求参数校验失败与非法 JSON 均返回 422 VALIDATION_ERROR，且不回显敏感原始输入。"""
    app = create_app(settings=make_settings())

    @app.post("/probe")
    async def probe(payload: ProbePayload) -> dict[str, int]:
        """接收测试请求体的探测路由。"""
        return {"count": payload.count}

    secret_int_input = "not-an-int-SECRET-111"
    secret_tag_input = "INVALID_TOKEN_SECRET_222"
    secret_raw_json = "{malformed: RAW_BODY_SECRET_333"

    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app),
        base_url="http://test",
    ) as client:
        field_resp = await client.post(
            "/probe",
            json={"count": secret_int_input, "tag": secret_tag_input},
        )
        json_resp = await client.post(
            "/probe",
            content=secret_raw_json,
            headers={"Content-Type": "application/json"},
        )

    field_error = assert_unified_error(field_resp, 422, "VALIDATION_ERROR")
    assert "body.count" in field_error["message"]
    assert "body.tag" in field_error["message"]

    assert_unified_error(json_resp, 422, "VALIDATION_ERROR")

    combined_logs = capsys.readouterr().out
    for sensitive in (secret_int_input, secret_tag_input, "RAW_BODY_SECRET_333"):
        assert sensitive not in field_resp.text
        assert sensitive not in json_resp.text
        assert sensitive not in combined_logs
