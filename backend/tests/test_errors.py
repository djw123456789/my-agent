"""统一异常处理测试：覆盖业务异常、参数校验异常、HTTP 路由异常与脱敏保护。"""

from __future__ import annotations

import logging
import re

import httpx
import pytest
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.api.schemas import ErrorBody, ErrorResponse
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
from tests.conftest import make_settings

REQUEST_ID_PATTERN = re.compile(r"^req_[0-9a-f]{16}$")


class ProbePayload(BaseModel):
    """用于触发 Pydantic 参数校验错误的测试请求体。"""

    count: int = Field(gt=0)
    tag: str = Field(pattern=r"^[a-z]+$")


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
    ("error_cls", "expected_status", "expected_code", "expected_level_no", "expected_level_name"),
    [
        (UnauthorizedError, 401, "UNAUTHORIZED", logging.INFO, "INFO"),
        (ConversationNotFoundError, 404, "CONVERSATION_NOT_FOUND", logging.INFO, "INFO"),
        (InputInvalidError, 422, "INPUT_INVALID", logging.INFO, "INFO"),
        (TurnInProgressError, 409, "TURN_IN_PROGRESS", logging.INFO, "INFO"),
        (ConversationBusyError, 409, "CONVERSATION_BUSY", logging.INFO, "INFO"),
        (ReplyFailedError, 502, "REPLY_FAILED", logging.WARNING, "WARNING"),
        (ReplyTimeoutError, 504, "REPLY_TIMEOUT", logging.WARNING, "WARNING"),
    ],
)
async def test_app_error_subclasses_return_unified_json_and_log_by_severity(
    error_cls: type[AppError],
    expected_status: int,
    expected_code: str,
    expected_level_no: int,
    expected_level_name: str,
    caplog: pytest.LogCaptureFixture,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """验证各标准业务异常转换为对应状态码与错误码，且该条业务异常日志本身精确匹配预期级别。"""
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

    # 1. 精确锁定 app.api.errors 输出的那一条 LogRecord，杜绝被其他 INFO 日志干扰造成假通过
    matched_records = [
        rec
        for rec in caplog.records
        if rec.name == "app.api.errors"
        and getattr(rec, "request_id", None) == error["request_id"]
        and f"code={expected_code}" in rec.getMessage()
    ]
    assert len(matched_records) == 1
    assert matched_records[0].levelno == expected_level_no

    # 2. 同时精确断言标准输出中该行本身的格式化前缀级别，而非全文模糊包含
    output_lines = capsys.readouterr().out.splitlines()
    expected_fragment = (
        f"{expected_level_name:<5} [{error['request_id']}] app.api.errors: "
        f"业务异常 method=GET path=/raise-default status={expected_status} code={expected_code}"
    )
    assert any(expected_fragment in line for line in output_lines)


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


class CustomValidatedPayload(BaseModel):
    """包含自定义字段校验器、模型校验器与禁止额外字段的测试请求体。"""

    model_config = ConfigDict(extra="forbid")

    token: str
    note: str = "ok"

    @field_validator("token")
    @classmethod
    def check_token_prefix(cls, value: str) -> str:
        """故意在自定义异常文本中拼入输入值，模拟开发者或第三方校验器未脱敏写法。"""
        if not value.startswith("valid_"):
            raise ValueError(f"非法令牌内容: {value}")
        return value

    @model_validator(mode="after")
    def check_note_content(self) -> CustomValidatedPayload:
        """故意在模型级校验异常中拼入字段值，验证响应与日志均能彻底脱敏。"""
        if self.note != "ok":
            raise ValueError(f"备注校验未通过: {self.note}")
        return self


async def test_custom_validators_and_extra_keys_do_not_leak_sensitive_input(
    capsys: pytest.CaptureFixture[str],
) -> None:
    """验证自定义校验器抛出的异常消息与未知额外字段键名均不会泄露到响应或日志。"""
    app = create_app(settings=make_settings())

    @app.post("/custom-validate")
    async def custom_validate(payload: CustomValidatedPayload) -> dict[str, str]:
        """用于验证自定义参数校验脱敏的测试路由。"""
        return {"token": payload.token}

    field_secret = "CUSTOM_FIELD_SECRET_777"
    model_secret = "CUSTOM_MODEL_SECRET_888"
    extra_key_secret = "EXTRA_KEY_SECRET_999"

    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app),
        base_url="http://test",
    ) as client:
        resp_field = await client.post(
            "/custom-validate",
            json={"token": field_secret, "note": "ok"},
        )
        resp_model = await client.post(
            "/custom-validate",
            json={"token": "valid_token", "note": model_secret},
        )
        resp_extra = await client.post(
            "/custom-validate",
            json={"token": "valid_token", "note": "ok", extra_key_secret: "1"},
        )

    err_field = assert_unified_error(resp_field, 422, "VALIDATION_ERROR")
    assert "body.token" in err_field["message"]
    assert_unified_error(resp_model, 422, "VALIDATION_ERROR")
    assert_unified_error(resp_extra, 422, "VALIDATION_ERROR")

    logs = capsys.readouterr().out
    for secret in (field_secret, model_secret, extra_key_secret):
        assert secret not in resp_field.text
        assert secret not in resp_model.text
        assert secret not in resp_extra.text
        assert secret not in logs


async def test_http_5xx_exceptions_hide_internal_error_details(
    capsys: pytest.CaptureFixture[str],
) -> None:
    """验证 HTTP 500 及其他 5xx 异常彻底隐藏内部敏感 detail，统一向客户端返回安全提示。"""
    app = create_app(settings=make_settings())

    db_secret = "sqlite:///var/secret/DB_PASSWORD_123.db"
    upstream_secret = "upstream_key=SK_LIVE_SECRET_456"
    internal_app_secret = "raw_internal_trace_SECRET_789"

    @app.get("/http-500")
    async def http_500() -> dict[str, str]:
        """模拟框架或依赖抛出的带内部详情的 HTTP 500 异常。"""
        raise StarletteHTTPException(status_code=500, detail=f"Database error: {db_secret}")

    @app.get("/http-503")
    async def http_503() -> dict[str, str]:
        """模拟带敏感上游信息的 HTTP 503 异常。"""
        raise StarletteHTTPException(
            status_code=503,
            detail=f"Service unavailable ({upstream_secret})",
            headers={"Retry-After": "30"},
        )

    @app.get("/app-500")
    async def app_500() -> dict[str, str]:
        """模拟直接抛出基类 AppError(status_code=500) 且附带内部错误文本的场景。"""
        raise AppError(f"Unexpected state: {internal_app_secret}")

    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app),
        base_url="http://test",
    ) as client:
        resp_500 = await client.get("/http-500")
        resp_503 = await client.get("/http-503")
        resp_app_500 = await client.get("/app-500")

    err_500 = assert_unified_error(resp_500, 500, "HTTP_500")
    assert err_500["message"] == "服务内部错误"

    err_503 = assert_unified_error(resp_503, 503, "HTTP_503")
    assert err_503["message"] == "服务内部错误"
    assert resp_503.headers.get("Retry-After") == "30"

    err_app_500 = assert_unified_error(resp_app_500, 500, "INTERNAL_ERROR")
    assert err_app_500["message"] == "服务内部错误"

    logs = capsys.readouterr().out
    secrets_to_check = (
        db_secret,
        upstream_secret,
        internal_app_secret,
        "DB_PASSWORD_123",
        "SK_LIVE_SECRET_456",
        "SECRET_789",
    )
    for secret in secrets_to_check:
        assert secret not in resp_500.text
        assert secret not in resp_503.text
        assert secret not in resp_app_500.text
        assert secret not in logs
