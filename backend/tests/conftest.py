"""测试公共配置、受控回复生成器与异步客户端夹具。"""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator, Callable, Sequence

import httpx
import pytest

from app.agent.responder import FixedResponder, Responder
from app.chat.models import Message
from app.config import Settings
from app.main import create_app

TEST_ACCESS_TOKEN = "test-token-0123456789abcdef"
AUTH_HEADERS = {"Authorization": f"Bearer {TEST_ACCESS_TOKEN}"}


class GatedResponder:
    """受控回复生成器：进入后发出 ``started`` 信号，等待测试触发 ``release`` 后才返回回复。

    用于稳定复现并发重复提交、单会话互斥、跨会话并行、超时及协程取消场景。
    """

    def __init__(self) -> None:
        """初始化门控事件与调用计数。"""
        self.started = asyncio.Event()
        self.second_started = asyncio.Event()
        self.release = asyncio.Event()
        self.calls = 0

    async def reply(self, history: Sequence[Message], user_text: str) -> str:
        """记录调用并挂起，直至测试显式放行。"""
        self.calls += 1
        self.started.set()
        if self.calls >= 2:
            self.second_started.set()
        await self.release.wait()
        return f"gated({len(history) // 2 + 1}):{user_text}"


class FailingResponder:
    """模拟下游故障的回复生成器：始终抛出包含敏感内部细节的异常。"""

    async def reply(self, history: Sequence[Message], user_text: str) -> str:
        """抛出内部运行时异常以测试 502 转换与信息隐藏。"""
        raise RuntimeError("upstream provider key=SK_PROVIDER_SECRET_000 exploded")


@pytest.fixture(autouse=True)
def isolated_database(tmp_path, monkeypatch):
    """所有应用实例使用用例独享的 SQLite 文件，禁止触碰开发库。"""
    monkeypatch.setenv("MY_AGENT_DB_PATH", str(tmp_path / "test.sqlite3"))


def make_settings(**overrides: object) -> Settings:
    """构造与本地 ``.env`` 隔离的测试配置实例。

    默认提供合法测试令牌与较小的 ``max_input_chars=50`` 以便单测快速覆盖长度上限。
    """
    defaults: dict[str, object] = {
        "access_token": TEST_ACCESS_TOKEN,
        "responder_mode": "fixed",
        "log_level": "INFO",
        "max_input_chars": 50,
        "reply_timeout_seconds": 5.0,
        "fixed_reply_delay_seconds": 0.0,
    }
    defaults.update(overrides)
    return Settings(_env_file=None, **defaults)  # type: ignore[arg-type]


ClientFactory = Callable[..., httpx.AsyncClient]


@pytest.fixture
async def client_factory() -> AsyncIterator[ClientFactory]:
    """返回可按需注入 ``responder`` 与配置项的异步测试客户端工厂，用例结束时统一回收。"""
    created_clients: list[httpx.AsyncClient] = []

    def factory(
        responder: Responder | None = None,
        **setting_overrides: object,
    ) -> httpx.AsyncClient:
        """创建绑定独立应用实例与临时数据库的 ASGI 测试客户端。"""
        settings = make_settings(**setting_overrides)
        app = create_app(
            settings=settings,
            responder=responder or FixedResponder(delay_seconds=settings.fixed_reply_delay_seconds),
        )
        http_client = httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app),
            base_url="http://test",
        )
        created_clients.append(http_client)
        return http_client

    yield factory
    for http_client in created_clients:
        await http_client.aclose()


@pytest.fixture
async def client(client_factory: ClientFactory) -> httpx.AsyncClient:
    """使用默认固定回复生成器的标准测试客户端。"""
    return client_factory()
