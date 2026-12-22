"""个人访问令牌（Bearer Token）配置边界与接口鉴权测试。"""

from __future__ import annotations

import re
import secrets
import shutil
from pathlib import Path

import httpx
import pytest
from fastapi import FastAPI
from pydantic import ValidationError

from app.api.deps import require_access_token
from app.api.routes import api_router, create_api_router
from app.config import Settings, get_settings
from app.main import create_app
from tests.conftest import TEST_ACCESS_TOKEN, make_settings

REQUEST_ID_PATTERN = re.compile(r"^req_[0-9a-f]{16}$")


def create_app_with_protected_probe(token: str = TEST_ACCESS_TOKEN) -> FastAPI:
    """创建挂载了受 ``/api`` 鉴权保护的探测路由的应用实例（遵循方案 B，仅测试期挂载）。"""
    app = create_app(settings=make_settings(access_token=token))
    probe_router = create_api_router()

    @probe_router.get("/probe")
    async def probe() -> dict[str, bool]:
        """受个人访问令牌保护的测试探测接口。"""
        return {"ok": True}

    app.include_router(probe_router)
    return app


def assert_unauthorized(response: httpx.Response) -> dict[str, str]:
    """断言响应符合 401 UNAUTHORIZED 统一错误契约且携带 WWW-Authenticate: Bearer 协议头。"""
    assert response.status_code == 401, response.text
    body = response.json()["error"]
    assert body["code"] == "UNAUTHORIZED"
    assert body["message"] == "访问令牌缺失或无效"
    assert REQUEST_ID_PATTERN.match(body["request_id"])
    assert response.headers["X-Request-ID"] == body["request_id"]
    assert response.headers.get("WWW-Authenticate") == "Bearer"
    return body


async def test_protected_api_accepts_valid_bearer_token() -> None:
    """验证携带正确 Bearer 令牌（含大小写不敏感的 scheme 名）可正常访问受保护的 /api 路由。"""
    app = create_app_with_protected_probe()
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app),
        base_url="http://test",
    ) as client:
        standard = await client.get(
            "/api/probe",
            headers={"Authorization": f"Bearer {TEST_ACCESS_TOKEN}"},
        )
        lowercase_scheme = await client.get(
            "/api/probe",
            headers={"Authorization": f"bearer {TEST_ACCESS_TOKEN}"},
        )

    assert standard.status_code == 200
    assert standard.json() == {"ok": True}
    assert lowercase_scheme.status_code == 200
    assert lowercase_scheme.json() == {"ok": True}


async def test_health_endpoint_remains_public_without_token() -> None:
    """验证 /health 健康检查接口保持公开，无需携带访问令牌即可响应。"""
    app = create_app_with_protected_probe()
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app),
        base_url="http://test",
    ) as client:
        response = await client.get("/health")

    assert response.status_code == 200
    assert response.json()["status"] == "ok"


@pytest.mark.parametrize(
    ("headers", "expected_reason", "secret_probe"),
    [
        ({}, "missing_header", None),
        ({"Authorization": "   "}, "missing_header", None),
        ({"Authorization": "Basic dXNlcjpwYXNz"}, "invalid_scheme", "dXNlcjpwYXNz"),
        (
            {"Authorization": "accidental-raw-secret-without-scheme"},
            "invalid_scheme",
            "accidental-raw-secret-without-scheme",
        ),
        ({"Authorization": "Bearer"}, "malformed_header", None),
        ({"Authorization": "Bearer    "}, "malformed_header", None),
        (
            {"Authorization": "Bearer token_part_1 extra_part_SECRET"},
            "malformed_header",
            "extra_part_SECRET",
        ),
        (
            {"Authorization": "Bearer wrong-token-0123456789abcdef"},
            "token_mismatch",
            "wrong-token-0123456789abcdef",
        ),
        (
            {"Authorization": "Bearer 错误中文令牌-SECRET-9999".encode()},
            "token_mismatch",
            "SECRET-9999",
        ),
    ],
)
async def test_protected_api_rejects_invalid_credentials_and_redacts_logs(
    headers: dict[str, str | bytes],
    expected_reason: str,
    secret_probe: str | None,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """验证缺失令牌、错误认证方案、格式畸形及错误令牌均返回 401，且日志仅记录原因不泄露凭据。"""
    app = create_app_with_protected_probe()
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app),
        base_url="http://test",
    ) as client:
        response = await client.get("/api/probe", headers=headers)

    error = assert_unauthorized(response)
    logs = capsys.readouterr().out
    assert f"[{error['request_id']}] app.api.deps: 访问令牌校验未通过" in logs
    assert f"reason={expected_reason}" in logs
    assert TEST_ACCESS_TOKEN not in logs
    assert TEST_ACCESS_TOKEN not in response.text
    if secret_probe is not None:
        assert secret_probe not in logs
        assert secret_probe not in response.text


async def test_openapi_declares_http_bearer_security_scheme() -> None:
    """验证默认 api_router 已挂载鉴权依赖，且挂载子路由后 OpenAPI 自动声明 HTTPBearer 组件。"""
    assert any(dep.dependency is require_access_token for dep in api_router.dependencies)
    assert 401 in api_router.responses

    app = create_app_with_protected_probe()
    schema = app.openapi()
    security_schemes = schema.get("components", {}).get("securitySchemes", {})
    assert "HTTPBearer" in security_schemes
    assert security_schemes["HTTPBearer"]["type"] == "http"
    assert security_schemes["HTTPBearer"]["scheme"] == "bearer"


async def test_duplicate_authorization_headers_are_rejected(
    capsys: pytest.CaptureFixture[str],
) -> None:
    """验证携带多个 Authorization 头的歧义请求被拒绝为 malformed_header，不泄露任何令牌。"""
    app = create_app_with_protected_probe()
    raw_headers = [
        (b"authorization", f"Bearer {TEST_ACCESS_TOKEN}".encode()),
        (b"authorization", b"Bearer second_header_SECRET_555"),
    ]
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app),
        base_url="http://test",
    ) as client:
        response = await client.get("/api/probe", headers=raw_headers)

    assert_unauthorized(response)
    logs = capsys.readouterr().out
    assert "reason=malformed_header" in logs
    assert TEST_ACCESS_TOKEN not in logs
    assert "second_header_SECRET_555" not in logs


def test_settings_requires_strong_non_whitespace_access_token(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    """验证缺少令牌、长度不足 16 位、纯空白或含空白字符的令牌均被拒绝，且报错不泄露明文。"""
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("MY_AGENT_ACCESS_TOKEN", raising=False)
    get_settings.cache_clear()

    try:
        with pytest.raises(ValidationError):
            get_settings()
    finally:
        get_settings.cache_clear()

    short_secret = "short_SEC_123"
    with pytest.raises(ValidationError) as short_exc:
        Settings(_env_file=None, access_token=short_secret)  # type: ignore[arg-type]
    assert short_secret not in str(short_exc.value)

    with pytest.raises(ValidationError):
        Settings(_env_file=None, access_token=" " * 20)  # type: ignore[arg-type]

    spaced_secret = "valid_prefix_12345 spaced_SEC_999"
    with pytest.raises(ValidationError) as spaced_exc:
        Settings(_env_file=None, access_token=spaced_secret)  # type: ignore[arg-type]
    assert spaced_secret not in str(spaced_exc.value)

    non_ascii_secret = "中文不可用于HTTP头_SEC_88888"
    with pytest.raises(ValidationError) as non_ascii_exc:
        Settings(_env_file=None, access_token=non_ascii_secret)  # type: ignore[arg-type]
    assert non_ascii_secret not in str(non_ascii_exc.value)


def test_settings_rejects_verbatim_env_example_placeholder_token(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    """验证原样复制 backend/.env.example 启动配置校验必失败，替换为合法随机令牌后成功。"""
    env_example = Path(__file__).resolve().parents[1] / ".env.example"
    target_env = tmp_path / ".env"
    shutil.copyfile(env_example, target_env)

    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("MY_AGENT_ACCESS_TOKEN", raising=False)
    monkeypatch.delenv("MY_AGENT_LLM_API_KEY", raising=False)
    monkeypatch.delenv("MY_AGENT_RESPONDER_MODE", raising=False)
    get_settings.cache_clear()

    try:
        with pytest.raises(ValidationError):
            get_settings()

        with pytest.raises(ValidationError):
            Settings(
                _env_file=None,
                access_token="REPLACE-WITH-AT-LEAST-16-RANDOM-CHARS",  # type: ignore[arg-type]
                responder_mode="fixed",
            )

        valid_random_token = secrets.token_hex(24)
        updated_content = re.sub(
            r"^MY_AGENT_ACCESS_TOKEN=.*$",
            f"MY_AGENT_ACCESS_TOKEN={valid_random_token}",
            target_env.read_text(encoding="utf-8"),
            flags=re.MULTILINE,
        )
        target_env.write_text(updated_content, encoding="utf-8")
        get_settings.cache_clear()

        # 仅替换访问令牌但保留 .env.example 中的模型密钥占位值时，llm 默认模式仍应拒绝启动
        with pytest.raises(ValidationError):
            get_settings()

        valid_llm_key = f"sk-{secrets.token_hex(16)}"
        updated_content = re.sub(
            r"^MY_AGENT_LLM_API_KEY=.*$",
            f"MY_AGENT_LLM_API_KEY={valid_llm_key}",
            updated_content,
            flags=re.MULTILINE,
        )
        target_env.write_text(updated_content, encoding="utf-8")
        get_settings.cache_clear()

        loaded = get_settings()
        assert loaded.access_token.get_secret_value() == valid_random_token
        assert loaded.llm_api_key is not None
        assert loaded.llm_api_key.get_secret_value() == valid_llm_key
    finally:
        get_settings.cache_clear()
