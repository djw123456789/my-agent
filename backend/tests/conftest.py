"""测试公共配置与夹具。"""

from __future__ import annotations

from app.config import Settings

TEST_ACCESS_TOKEN = "test-token-0123456789abcdef"


def make_settings(**overrides: object) -> Settings:
    """构造与本地 ``.env`` 隔离的测试配置实例。

    默认提供合法长度的测试个人访问令牌，各测试用例可按需覆盖任意字段。
    """
    defaults: dict[str, object] = {
        "access_token": TEST_ACCESS_TOKEN,
        "log_level": "INFO",
    }
    defaults.update(overrides)
    return Settings(_env_file=None, **defaults)  # type: ignore[arg-type]
