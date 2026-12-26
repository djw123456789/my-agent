"""服务端运行配置加载与校验。

所有配置项通过环境变量（前缀 ``MY_AGENT_``）或 ``backend/.env`` 注入，
仓库仅保留 ``.env.example`` 配置样例，敏感凭据由部署环境提供。
"""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field, SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

LogLevel = Literal["DEBUG", "INFO", "WARNING", "ERROR"]
ResponderMode = Literal["llm", "fixed"]

MIN_ACCESS_TOKEN_CHARS = 16
DEFAULT_LLM_SYSTEM_PROMPT = (
    "你是 My Agent，一个简洁、准确、可靠的个人 AI 助手。"
    "请默认使用清晰自然的中文回答用户问题，不编造未确认的事实。"
    "查询当前时间时调用 get_current_time，根据结果说明当地时间和时区。"
)

# 拒绝仓库公开配置样例及常见占位文本作为生产/本地访问令牌，防止未改 .env 直接暴露接口
FORBIDDEN_PLACEHOLDER_TOKENS = frozenset(
    {
        "replace-with-at-least-16-random-chars",
        "change-me-at-least-16-random-chars",
        "your-personal-access-token",
        "your-secret-access-token",
    }
)

# 拒绝仓库公开配置样例及常见占位文本作为大模型密钥，确保缺有效密钥时启动即快速失败
FORBIDDEN_PLACEHOLDER_LLM_KEYS = frozenset(
    {
        "replace-with-your-llm-api-key",
        "replace-with-your-deepseek-api-key",
        "your-llm-api-key",
        "your-api-key-here",
    }
)


def _is_visible_ascii_no_space(raw: str) -> bool:
    """判断字符串是否非空且全部由可见 ASCII 非空白字符组成。"""
    return (
        bool(raw) and raw.isascii() and not any(ch.isspace() or not ch.isprintable() for ch in raw)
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
    # 开发时由 Vite 提供页面，镜像显式配置前端构建目录。
    web_dist: Path | None = None
    # 默认路径与启动目录无关，部署时可指向持久卷。
    db_path: Path = Path(__file__).resolve().parents[1] / "data" / "my-agent.sqlite3"
    # 单条用户消息最大允许字符数
    max_input_chars: int = Field(default=4000, gt=0, le=100_000)
    # 单轮回复生成超时时间（秒），超时返回 504 REPLY_TIMEOUT
    reply_timeout_seconds: float = Field(default=30.0, gt=0.0, le=600.0)

    # 回复生成器运行模式：默认 llm 接入真实大模型；CI 与离线 E2E 显式设为 fixed 使用模拟回复
    responder_mode: ResponderMode = "llm"
    # 真实大模型 API 密钥（responder_mode=llm 时必填）
    llm_api_key: SecretStr | None = None
    # 真实大模型名称（如 deepseek-flash、deepseek-chat、gpt-4o-mini）
    llm_model: str = "deepseek-flash"
    # OpenAI 兼容接口地址（如 https://api.deepseek.com/v1；留空时使用 SDK 默认地址）
    llm_base_url: str | None = None
    # 系统提示词
    llm_system_prompt: str = DEFAULT_LLM_SYSTEM_PROMPT
    # 历史上下文最大字符预算（按最近完整问答轮次裁剪，为本轮输入与模型回复预留空间）
    llm_max_context_chars: int = Field(default=12_000, gt=0, le=500_000)

    # M1 / CI 固定回复模拟延迟（秒），用于本地联调等待态与超时提示
    fixed_reply_delay_seconds: float = Field(default=0.0, ge=0.0, le=600.0)

    @field_validator("access_token", mode="after")
    @classmethod
    def validate_access_token(cls, value: SecretStr) -> SecretStr:
        """校验访问令牌长度不低于最小阈值、仅由可见 ASCII 非空白字符组成，且非公开样例占位值。"""
        raw = value.get_secret_value()
        if len(raw) < MIN_ACCESS_TOKEN_CHARS or not _is_visible_ascii_no_space(raw):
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

    @field_validator("responder_mode", mode="before")
    @classmethod
    def normalize_responder_mode(cls, value: object) -> object:
        """将回复生成器模式统一转为小写后再做枚举校验。"""
        if isinstance(value, str):
            return value.strip().lower()
        return value

    @field_validator("llm_model", mode="before")
    @classmethod
    def normalize_llm_model(cls, value: object) -> object:
        """去除模型名称首尾空白。"""
        if isinstance(value, str):
            return value.strip()
        return value

    @field_validator("llm_base_url", mode="before")
    @classmethod
    def normalize_and_validate_llm_base_url(cls, value: object) -> object:
        """将空字符串归一化为 None，并校验显式配置的 Base URL 为合法 http/https 地址。"""
        if value is None:
            return None
        if isinstance(value, str):
            cleaned = value.strip()
            if not cleaned:
                return None
            if not (cleaned.startswith("http://") or cleaned.startswith("https://")) or any(
                ch.isspace() for ch in cleaned
            ):
                raise ValueError("LLM Base URL 必须以 http:// 或 https:// 开头且不含空白字符")
            return cleaned
        return value

    @field_validator("llm_system_prompt", mode="before")
    @classmethod
    def normalize_system_prompt(cls, value: object) -> object:
        """去除系统提示词首尾空白；配置为空时回退至默认系统提示词。"""
        if isinstance(value, str):
            cleaned = value.strip()
            return cleaned or DEFAULT_LLM_SYSTEM_PROMPT
        return value

    @model_validator(mode="after")
    def validate_llm_mode_requirements(self) -> Settings:
        """在 llm 模式下强制要求合法的模型密钥与非空模型名称。"""
        if self.responder_mode != "llm":
            return self

        if not self.llm_model:
            raise ValueError(
                "启用真实模型模式（MY_AGENT_RESPONDER_MODE=llm）时必须配置非空模型名称"
            )

        if self.llm_api_key is None:
            raise ValueError(
                "启用真实模型模式（MY_AGENT_RESPONDER_MODE=llm）时必须配置 MY_AGENT_LLM_API_KEY"
            )

        raw_key = self.llm_api_key.get_secret_value()
        if not _is_visible_ascii_no_space(raw_key):
            raise ValueError("MY_AGENT_LLM_API_KEY 不能为空，且仅能包含可见 ASCII 非空白字符")
        if raw_key.lower() in FORBIDDEN_PLACEHOLDER_LLM_KEYS or (
            raw_key.startswith("<") and raw_key.endswith(">")
        ):
            raise ValueError(
                "MY_AGENT_LLM_API_KEY 不能使用公开配置样例中的占位值，请填写有效模型密钥"
            )
        return self


@lru_cache
def get_settings() -> Settings:
    """加载并缓存服务端配置实例。

    生产运行期仅解析一次环境变量；单元测试可直接构造 ``Settings`` 注入 ``create_app``。

    注意：此函数在日志系统初始化之前调用（日志级别本身来自配置），
    因此这里不打日志；配置摘要由 ``create_app`` 在 ``setup_logging`` 之后输出。
    """
    return Settings()  # type: ignore[call-arg]
