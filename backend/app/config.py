"""服务端运行配置加载与校验。

所有配置项通过环境变量（前缀 ``MY_AGENT_``）或 ``backend/.env`` 注入，
仓库仅保留 ``.env.example`` 配置样例。
"""

from __future__ import annotations

from functools import lru_cache
from typing import Literal

from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

LogLevel = Literal["DEBUG", "INFO", "WARNING", "ERROR"]


class Settings(BaseSettings):
    """服务端全局配置类。

    字段对应的环境变量名为 ``MY_AGENT_<字段名大写>``，
    例如 ``log_level`` 对应 ``MY_AGENT_LOG_LEVEL``。
    """

    model_config = SettingsConfigDict(
        env_prefix="MY_AGENT_",
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    log_level: LogLevel = "INFO"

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
    return Settings()
