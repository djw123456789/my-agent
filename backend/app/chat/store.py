"""会话存储协议与 M1 线程安全内存实现。

一致性约束（内存与 SQLite 实现均须遵守）：
1. ``(conversation_id, client_message_id)`` 联合唯一；同一 ID 重试时文本必须与原请求一致。
2. 同一会话同一时刻最多存在一个 ``running`` 轮次。
3. 仅当轮次成功完成时，用户消息与助手回复才一并写入会话历史；超时/失败/中断轮次不留半截消息。
"""

from __future__ import annotations

import logging
import threading
from dataclasses import dataclass, replace
from typing import Protocol

from app.chat.models import (
    DEFAULT_TITLE,
    Conversation,
    Message,
    Role,
    Turn,
    TurnStatus,
    new_id,
    utc_now,
)
from app.errors import (
    ConversationBusyError,
    ConversationNotFoundError,
    InputInvalidError,
    TurnInProgressError,
)

logger = logging.getLogger(__name__)

# 首轮消息自动生成会话标题时保留的最大字符数
TITLE_MAX_CHARS = 30


@dataclass
class BeginTurnResult:
    """登记轮次的返回结果。

    :ivar turn: 新建、重置或命中的已有轮次快照。
    :ivar replayed: 为 True 表示命中已完成轮次的幂等重放，调用方应直接返回原消息。
    """

    turn: Turn
    replayed: bool


class ConversationStore(Protocol):
    """对话服务所依赖的会话存储抽象协议。

    事务边界约定（适用于内存锁与 SQLite 实现）：
    - ``begin_turn``、``complete_turn``、``fail_turn`` 各自构成独立的原子短写事务；
    - 外部模型/工具执行期间不跨越存储事务；
    - ``fail_turn`` 为条件迁移（仅 ``running -> failed | interrupted``），不覆盖 ``completed``。
    """

    def create_conversation(self, title: str | None = None) -> Conversation:
        """创建会话并返回快照。"""
        ...

    def list_conversations(self) -> list[Conversation]:
        """按最近活动倒序返回全部会话快照。"""
        ...

    def get_conversation(self, conversation_id: str) -> Conversation | None:
        """按会话 ID 查询会话，不存在时返回 None。"""
        ...

    def list_messages(self, conversation_id: str) -> list[Message]:
        """按序号返回已完成轮次的消息历史；会话不存在时抛出 ``ConversationNotFoundError``。"""
        ...

    def begin_turn(
        self,
        conversation_id: str,
        client_message_id: str,
        request_id: str,
        user_text: str,
    ) -> BeginTurnResult:
        """原子地校验并登记一轮请求，处理幂等重放、同 ID 内容冲突与单会话并发互斥。"""
        ...

    def complete_turn(self, turn_id: str, reply_text: str) -> tuple[Message, Message]:
        """原子地写入本轮用户消息与助手回复，更新轮次完成状态与会话活动时间。"""
        ...

    def fail_turn(
        self, turn_id: str, status: TurnStatus, error_code: str, *, request_id: str | None = None
    ) -> bool:
        """仅释放仍在运行的轮次。传入 request_id 时只允许更新该次请求。"""
        ...

    def get_turn_messages(self, turn_id: str) -> tuple[Message, Message]:
        """读取已完成轮次对应的用户消息与助手回复。"""
        ...


def collapse_single_line(raw: str) -> str:
    """将空白与换行折叠为单个空格并去除首尾空白，避免会话标题出现多行控制字符。"""
    return " ".join(raw.split())


class InMemoryConversationStore:
    """M1 阶段与单测使用的进程内会话存储。

    仅在短小的状态读写临界区内持有线程锁，外部回复生成期间不占锁；进程重启后数据清空。
    """

    def __init__(self) -> None:
        """初始化内存字典、单调活动序号与互斥锁。"""
        self._lock = threading.Lock()
        self._conversations: dict[str, Conversation] = {}
        self._turns: dict[str, Turn] = {}
        self._turns_by_client_key: dict[tuple[str, str], str] = {}
        self._messages: dict[str, list[Message]] = {}
        self._activity_seq = 0
        self._activity_order: dict[str, int] = {}
        logger.info("内存会话存储初始化完成")

    def create_conversation(self, title: str | None = None) -> Conversation:
        """创建新会话；显式提供非空标题时标记 ``has_custom_title=True``，后续不再自动覆盖。"""
        cleaned_title = collapse_single_line(title or "")
        has_custom = bool(cleaned_title)
        now = utc_now()
        conversation = Conversation(
            id=new_id("conv"),
            title=cleaned_title or DEFAULT_TITLE,
            created_at=now,
            updated_at=now,
            has_custom_title=has_custom,
        )
        with self._lock:
            self._conversations[conversation.id] = conversation
            self._messages[conversation.id] = []
            self._activity_seq += 1
            self._activity_order[conversation.id] = self._activity_seq
            snapshot = replace(conversation)

        logger.info(
            "会话创建完成 conversation_id=%s has_custom_title=%s",
            snapshot.id,
            snapshot.has_custom_title,
        )
        return snapshot

    def list_conversations(self) -> list[Conversation]:
        """按最近活动时间倒序返回会话列表（同微秒内以单调活动序号兜底保证稳定顺序）。"""
        with self._lock:
            ordered = sorted(
                self._conversations.values(),
                key=lambda c: (c.updated_at, self._activity_order[c.id]),
                reverse=True,
            )
            result = [replace(c) for c in ordered]
        logger.debug("读取会话列表 count=%d", len(result))
        return result

    def get_conversation(self, conversation_id: str) -> Conversation | None:
        """按 ID 获取单个会话副本，不存在时返回 None。"""
        with self._lock:
            conv = self._conversations.get(conversation_id)
            return replace(conv) if conv is not None else None

    def list_messages(self, conversation_id: str) -> list[Message]:
        """按序号返回指定会话已完成轮次的消息副本；会话不存在时抛出 404 业务异常。"""
        with self._lock:
            if conversation_id not in self._conversations:
                logger.info("读取消息失败，会话不存在 conversation_id=%s", conversation_id)
                raise ConversationNotFoundError()
            result = [replace(m) for m in self._messages[conversation_id]]
        logger.debug("读取会话消息历史 conversation_id=%s count=%d", conversation_id, len(result))
        return result

    def begin_turn(
        self,
        conversation_id: str,
        client_message_id: str,
        request_id: str,
        user_text: str,
    ) -> BeginTurnResult:
        """原子校验并登记轮次状态。"""
        with self._lock:
            if conversation_id not in self._conversations:
                logger.info("登记轮次失败，会话不存在 conversation_id=%s", conversation_id)
                raise ConversationNotFoundError()

            key = (conversation_id, client_message_id)
            existing_turn_id = self._turns_by_client_key.get(key)
            existing = self._turns[existing_turn_id] if existing_turn_id else None

            if existing is not None:
                if existing.user_text != user_text:
                    logger.warning(
                        "拒绝同 client_message_id 篡改消息内容 turn_id=%s conversation_id=%s",
                        existing.id,
                        conversation_id,
                    )
                    raise InputInvalidError(
                        "client_message_id 已被其他消息内容使用，请生成新的消息 ID"
                    )
                if existing.status == TurnStatus.COMPLETED:
                    logger.info(
                        "命中已完成轮次的幂等重放 turn_id=%s original_request_id=%s",
                        existing.id,
                        existing.request_id,
                    )
                    return BeginTurnResult(turn=replace(existing), replayed=True)
                if existing.status == TurnStatus.RUNNING:
                    logger.info("同一消息仍在执行中 turn_id=%s", existing.id)
                    raise TurnInProgressError()

            running = self._find_running_turn(conversation_id)
            if running is not None:
                logger.info(
                    "会话存在运行中轮次，拒绝并发新轮次 conversation_id=%s running_turn_id=%s",
                    conversation_id,
                    running.id,
                )
                raise ConversationBusyError()

            now = utc_now()
            if existing is not None:
                # 失败或中断后的显式同内容重试：复用原 turn_id，刷新 request_id 并重新进入 running
                logger.info(
                    "显式重试未完成轮次 turn_id=%s previous_status=%s",
                    existing.id,
                    existing.status,
                )
                existing.request_id = request_id
                existing.status = TurnStatus.RUNNING
                existing.error_code = None
                existing.finished_at = None
                turn = existing
            else:
                turn = Turn(
                    id=new_id("turn"),
                    conversation_id=conversation_id,
                    client_message_id=client_message_id,
                    request_id=request_id,
                    user_text=user_text,
                    status=TurnStatus.RUNNING,
                    created_at=now,
                )
                self._turns[turn.id] = turn
                self._turns_by_client_key[key] = turn.id

            snapshot = replace(turn)

        logger.info("轮次登记为运行中 turn_id=%s conversation_id=%s", snapshot.id, conversation_id)
        return BeginTurnResult(turn=snapshot, replayed=False)

    def complete_turn(self, turn_id: str, reply_text: str) -> tuple[Message, Message]:
        """原子地写入用户消息与助手回复，推进轮次为 completed，并更新会话活动顺序与自动标题。"""
        with self._lock:
            turn = self._turns[turn_id]
            if turn.status != TurnStatus.RUNNING:
                logger.error("完成轮次时状态非法 turn_id=%s status=%s", turn_id, turn.status)
                raise RuntimeError(f"Turn {turn_id} is not in running state")

            conversation = self._conversations[turn.conversation_id]
            conv_messages = self._messages[turn.conversation_id]
            now = utc_now()
            next_seq = len(conv_messages) + 1

            user_msg = Message(
                id=new_id("msg"),
                conversation_id=turn.conversation_id,
                turn_id=turn.id,
                seq=next_seq,
                role=Role.USER,
                content=turn.user_text,
                created_at=turn.created_at,
            )
            reply_msg = Message(
                id=new_id("msg"),
                conversation_id=turn.conversation_id,
                turn_id=turn.id,
                seq=next_seq + 1,
                role=Role.ASSISTANT,
                content=reply_text,
                created_at=now,
            )
            user_copy, reply_copy = replace(user_msg), replace(reply_msg)
            new_title = (
                collapse_single_line(turn.user_text)[:TITLE_MAX_CHARS] or DEFAULT_TITLE
                if (next_seq == 1 and not conversation.has_custom_title)
                else None
            )

            # 所有对象准备无误后一次性提交内存状态变更，避免中途异常留下半截写入
            conv_messages.extend((user_msg, reply_msg))
            turn.status = TurnStatus.COMPLETED
            turn.finished_at = now
            conversation.updated_at = now
            self._activity_seq += 1
            self._activity_order[conversation.id] = self._activity_seq
            if new_title is not None:
                conversation.title = new_title
                conversation.has_custom_title = True

            total_messages = len(conv_messages)

        logger.info(
            "轮次完成并写入历史 turn_id=%s conversation_id=%s total_messages=%d",
            turn_id,
            user_copy.conversation_id,
            total_messages,
        )
        return user_copy, reply_copy

    def fail_turn(
        self, turn_id: str, status: TurnStatus, error_code: str, *, request_id: str | None = None
    ) -> bool:
        """条件释放运行中轮次（对应 SQLite ``WHERE id = ? AND status = 'running'``）。

        若轮次在 ``complete_turn`` 中已完成提交（``completed``），即使后续返回阶段发生异常，
        此处也绝不回退覆盖已完成状态，从而保证后续客户端重试可安全走幂等重放。
        """
        with self._lock:
            turn = self._turns.get(turn_id)
            if turn is None or turn.status != TurnStatus.RUNNING:
                current = turn.status if turn is not None else "missing"
                logger.info(
                    "跳过轮次失败状态更新，当前已非运行态 turn_id=%s current_status=%s",
                    turn_id,
                    current,
                )
                return False
            if request_id is not None and turn.request_id != request_id:
                logger.info("跳过轮次失败状态更新，原请求已被重试 turn_id=%s", turn_id)
                return False
            turn.status = status
            turn.error_code = error_code
            turn.finished_at = utc_now()
        logger.warning(
            "轮次未完成并已释放运行态 turn_id=%s status=%s error_code=%s",
            turn_id,
            status,
            error_code,
        )
        return True

    def get_turn_messages(self, turn_id: str) -> tuple[Message, Message]:
        """读取指定已完成轮次的两条消息（用户消息在前，助手回复在后）。"""
        with self._lock:
            turn = self._turns[turn_id]
            matched = [
                replace(m) for m in self._messages[turn.conversation_id] if m.turn_id == turn_id
            ]
        matched.sort(key=lambda m: m.seq)
        if len(matched) != 2:
            raise RuntimeError(f"Completed turn {turn_id} expected 2 messages, got {len(matched)}")
        return matched[0], matched[1]

    def _find_running_turn(self, conversation_id: str) -> Turn | None:
        """在调用方已持锁的前提下，查找指定会话当前处于 running 的轮次。"""
        for turn in self._turns.values():
            if turn.conversation_id == conversation_id and turn.status == TurnStatus.RUNNING:
                return turn
        return None
