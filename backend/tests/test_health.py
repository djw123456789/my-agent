"""后端基础骨架、配置校验、请求 ID 日志中间件与健康检查接口测试。"""

from __future__ import annotations

import logging
import re
from pathlib import Path

import httpx
import pytest
from pydantic import ValidationError

from app import __version__
from app.config import Settings, get_settings
from app.main import create_app

REQUEST_ID_PATTERN = re.compile(r"^req_[0-9a-f]{16}$")


def make_settings(**overrides: object) -> Settings:
    """构造隔离的测试配置，不读取本地 .env 文件。"""
    defaults: dict[str, object] = {"log_level": "DEBUG"}
    defaults.update(overrides)
    return Settings(_env_file=None, **defaults)  # type: ignore[arg-type]


async def test_health_returns_ok_and_request_id_header() -> None:
    """验证 /health 返回进程存活状态、版本号以及合法的 X-Request-ID 响应头。"""
    app = create_app(settings=make_settings())
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app),
        base_url="http://test",
    ) as client:
        response = await client.get("/health")

    assert response.status_code == 200
    assert response.json() == {"status": "ok", "version": __version__}
    request_id = response.headers.get("X-Request-ID", "")
    assert REQUEST_ID_PATTERN.match(request_id)


async def test_server_generates_unique_request_id_ignoring_client_header() -> None:
    """验证请求 ID 始终由服务端独立生成，不采信客户端伪造的 X-Request-ID。"""
    app = create_app(settings=make_settings())
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app),
        base_url="http://test",
    ) as client:
        first = await client.get("/health", headers={"X-Request-ID": "forged_id"})
        second = await client.get("/health")

    first_id = first.headers["X-Request-ID"]
    second_id = second.headers["X-Request-ID"]
    assert first_id != "forged_id"
    assert REQUEST_ID_PATTERN.match(first_id)
    assert REQUEST_ID_PATTERN.match(second_id)
    assert first_id != second_id


async def test_logs_carry_matching_request_id(caplog: pytest.LogCaptureFixture) -> None:
    """验证单次请求期间产生的日志均自动注入与响应头一致的 request_id。

    测试不做任何额外配置，完全依赖应用自身的日志初始化，避免掩盖生产配置缺陷。
    """
    app = create_app(settings=make_settings(log_level="DEBUG"))

    with caplog.at_level(logging.DEBUG):
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app),
            base_url="http://test",
        ) as client:
            response = await client.get("/health")

    request_id = response.headers["X-Request-ID"]
    matched_records = [
        record for record in caplog.records if getattr(record, "request_id", None) == request_id
    ]
    messages = [record.getMessage() for record in matched_records]
    assert any("请求开始 GET /health" in msg for msg in messages)
    assert any("健康检查通过" in msg for msg in messages)
    assert any("请求结束 GET /health status=200" in msg for msg in messages)


async def test_stdout_log_lines_include_request_id(capsys: pytest.CaptureFixture[str]) -> None:
    """验证应用真实输出到控制台的日志行中带有 ``[req_xxx]`` 标识。

    直接检查生产日志处理器的格式化结果，而不是日志记录对象。
    """
    app = create_app(settings=make_settings(log_level="DEBUG"))
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app),
        base_url="http://test",
    ) as client:
        response = await client.get("/health")

    request_id = response.headers["X-Request-ID"]
    output = capsys.readouterr().out
    assert f"[{request_id}] app.api.middleware: 请求开始 GET /health" in output
    assert f"[{request_id}] app.api.routes: 健康检查通过" in output
    # 请求之外的日志使用占位符 "-"
    assert "[-] app.main: 应用实例组装完成" in output


def test_config_log_is_emitted_after_logging_setup(
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    """验证从环境变量加载配置时，“配置加载完成”日志不会因日志系统尚未初始化而丢失。"""
    monkeypatch.chdir(tmp_path)  # 避免读到开发者本地的 backend/.env
    monkeypatch.setenv("MY_AGENT_LOG_LEVEL", "info")
    get_settings.cache_clear()
    try:
        create_app()
    finally:
        get_settings.cache_clear()

    output = capsys.readouterr().out
    assert "配置加载完成 source=env log_level=INFO" in output


async def test_unhandled_exception_returns_500_with_request_id() -> None:
    """验证路由发生未预期异常时，中间件兜底返回 500 并附带可追溯的 request_id。"""
    app = create_app(settings=make_settings())

    @app.get("/boom")
    async def boom() -> dict[str, str]:
        """用于触发未捕获异常的测试路由。"""
        raise RuntimeError("unexpected failure")

    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app),
        base_url="http://test",
    ) as client:
        response = await client.get("/boom")

    assert response.status_code == 500
    request_id = response.headers["X-Request-ID"]
    assert REQUEST_ID_PATTERN.match(request_id)
    assert response.json() == {
        "error": {
            "code": "INTERNAL_ERROR",
            "message": "服务内部错误",
            "request_id": request_id,
        }
    }


def test_settings_validates_and_normalizes_log_level() -> None:
    """验证配置类可将小写日志级别归一化为大写，并拒绝非法日志级别。"""
    settings = make_settings(log_level="debug")
    assert settings.log_level == "DEBUG"

    with pytest.raises(ValidationError):
        make_settings(log_level="INVALID_LEVEL")


async def test_logging_compatible_with_explicit_request_id_in_extra(
    capsys: pytest.CaptureFixture[str],
) -> None:
    """验证业务或第三方库通过 extra 显式传入 request_id 等字段时不会触发字段覆盖冲突。"""
    app = create_app(settings=make_settings(log_level="INFO"))

    @app.get("/extra-log")
    async def extra_log() -> dict[str, str]:
        """在请求上下文中测试显式传入 extra={'request_id': ...} 与其他自定义字段。"""
        ext_logger = logging.getLogger("third_party.client")
        ext_logger.info("第三方显式请求标识", extra={"request_id": "ext_req_001", "vendor": "demo"})
        ext_logger.info("第三方普通扩展字段", extra={"vendor": "demo"})
        return {"ok": "true"}

    logging.getLogger("startup.probe").info("请求外显式标识", extra={"request_id": "boot_001"})

    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app),
        base_url="http://test",
    ) as client:
        response = await client.get("/extra-log")

    assert response.status_code == 200
    req_id = response.headers["X-Request-ID"]
    output = capsys.readouterr().out
    assert "[boot_001] startup.probe: 请求外显式标识" in output
    assert "[ext_req_001] third_party.client: 第三方显式请求标识" in output
    assert f"[{req_id}] third_party.client: 第三方普通扩展字段" in output
