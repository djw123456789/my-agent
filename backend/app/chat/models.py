"""对话领域模型：会话、轮次与用户可读消息。

与底层存储介质（内存或 SQLite）解耦的纯数据结构。
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import UTC, datetime
from enum import StrEnum

# 未显式指定标题时的初始会话标题；首轮回复完成后自动用首条消息摘要替换
DEFAULT_TITLE = "新会话"


def utc_now() -> datetime:
    """获取当前带 UTC 时区的标准时间。"""
    return datetime.now(UTC)


def new_id(prefix: str) -> str:
    """生成带实体前缀的随机唯一标识，例如 ``conv_3f2a...``。

    :param prefix: 实体类型前缀（如 ``conv``、``turn``、``msg``）。
    """
    return f"{prefix}_{uuid.uuid4().hex}"


class Role(StrEnum):
    """消息发送方角色枚举。"""

    USER = "user"
    ASSISTANT = "assistant"


class TurnStatus(StrEnum):
    """单轮对话请求的生命周期状态枚举。"""

    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"
    INTERRUPTED = "interrupted"


@dataclass
class Conversation:
    """会话元数据实体。"""

    id: str
    title: str
    created_at: datetime
    updated_at: datetime
    has_custom_title: bool = False


@dataclass
class Message:
    """用户可读的一条历史消息（仅已完成轮次的消息会入库）。"""

    id: str
    conversation_id: str
    turn_id: str
    seq: int
    role: Role
    content: str
    created_at: datetime


@dataclass
class Turn:
    """一轮请求执行记录，``(conversation_id, client_message_id)`` 联合唯一。"""

    id: str
    conversation_id: str
    client_message_id: str
    request_id: str
    user_text: str
    status: TurnStatus
    created_at: datetime
    error_code: str | None = None
    finished_at: datetime | None = None
