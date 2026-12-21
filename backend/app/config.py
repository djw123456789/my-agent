"""服务端运行配置加载与校验。

所有配置项通过环境变量（前缀 ``MY_AGENT_``）或 ``backend/.env`` 注入，
仓库仅保留 ``.env.example`` 配置样例，敏感凭据由部署环境提供。
"""

from __future__ import annotations

from functools import lru_cache
from typing import Literal

from pydantic import Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

LogLevel = Literal["DEBUG", "INFO", "WARNING", "ERROR"]

MIN_ACCESS_TOKEN_CHARS = 16
# 拒绝仓库公开配置样例及常见占位文本作为生产/本地访问令牌，防止未改 .env 直接暴露接口
FORBIDDEN_PLACEHOLDER_TOKENS = frozenset(
    {
        "replace-with-at-least-16-random-chars",
        "change-me-at-least-16-random-chars",
        "your-personal-access-token",
        "your-secret-access-token",
    }
)


class Settings(BaseSettings):
    """服务端全局配置类。

    字段对应的环境变量名为 ``MY_AGENT_<字段名大写>``，
    例如 ``access_token`` 对应 ``MY_AGENT_ACCESS_TOKEN``。
    """

    model_config = SettingsConfigDict(
        env_prefix="MY_AGENT_",
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        # 配置校验失败时不在异常文本中打印原始输入值，防止启动报错日志泄露半截密钥或令牌
        hide_input_in_errors=True,
    )

    # 个人访问令牌（必填），使用 SecretStr 防止在 repr 或校验错误中暴露明文
    access_token: SecretStr
    log_level: LogLevel = "INFO"
    # 单条用户消息最大允许字符数
    max_input_chars: int = Field(default=4000, gt=0, le=100_000)
    # 单轮回复生成超时时间（秒），超时返回 504 REPLY_TIMEOUT
    reply_timeout_seconds: float = Field(default=30.0, gt=0.0, le=600.0)
    # M1 固定回复模拟延迟（秒），用于本地联调等待态与超时提示
    fixed_reply_delay_seconds: float = Field(default=0.0, ge=0.0, le=600.0)

    @field_validator("access_token", mode="after")
    @classmethod
    def validate_access_token(cls, value: SecretStr) -> SecretStr:
        """校验访问令牌长度不低于最小阈值、仅由可见 ASCII 非空白字符组成，且非公开样例占位值。"""
        raw = value.get_secret_value()
        if (
            len(raw) < MIN_ACCESS_TOKEN_CHARS
            or not raw.isascii()
            or any(ch.isspace() or not ch.isprintable() for ch in raw)
        ):
            raise ValueError(
                f"访问令牌长度至少为 {MIN_ACCESS_TOKEN_CHARS} 位，且仅能包含可见 ASCII 非空白字符"
            )
        if raw.lower() in FORBIDDEN_PLACEHOLDER_TOKENS or (
            raw.startswith("<") and raw.endswith(">")
        ):
            raise ValueError("访问令牌不能使用公开配置样例中的占位值，请生成高强度随机令牌")
        return value

    @field_validator("log_level", mode="before")
    @classmethod
    def normalize_log_level(cls, value: object) -> object:
        """将字符串类型的日志级别统一转为大写后再做枚举校验。"""
        if isinstance(value, str):
            return value.strip().upper()
        return value


@lru_cache
def get_settings() -> Settings:
    """加载并缓存服务端配置实例。

    生产运行期仅解析一次环境变量；单元测试可直接构造 ``Settings`` 注入 ``create_app``。

    注意：此函数在日志系统初始化之前调用（日志级别本身来自配置），
    因此这里不打日志；配置摘要由 ``create_app`` 在 ``setup_logging`` 之后输出。
    """
    return Settings()  # type: ignore[call-arg]
