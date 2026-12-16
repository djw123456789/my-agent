"""对话编排服务：串联输入校验、轮次登记、无锁回复生成、超时/取消控制与短事务落盘。"""

from __future__ import annotations

import asyncio
import logging
import time
from dataclasses import dataclass

from app.agent.responder import Responder
from app.chat.models import Conversation, Message, Turn, TurnStatus
from app.chat.store import ConversationStore
from app.errors import (
    AppError,
    InputInvalidError,
    ReplyFailedError,
    ReplyTimeoutError,
)

logger = logging.getLogger(__name__)


@dataclass
class TurnResult:
    """单轮发送消息请求的完整处理结果。

    :ivar turn: 轮次记录；``turn.request_id`` 为首次成功执行该轮次的请求 ID。
    :ivar user_message: 已入库的用户消息。
    :ivar reply_message: 已入库的助手回复。
    :ivar replayed: 是否来自已完成重复请求的幂等重放。
    """

    turn: Turn
    user_message: Message
    reply_message: Message
    replayed: bool


class ChatService:
    """对话核心业务服务。

    调用外部 ``Responder`` 期间不持有存储锁或数据库事务，保证单会话串行互斥的同时跨会话可并发执行。
    """

    def __init__(
        self,
        store: ConversationStore,
        responder: Responder,
        max_input_chars: int,
        reply_timeout_seconds: float,
    ) -> None:
        """初始化对话服务及其存储、回复生成器与边界阈值。"""
        self._store = store
        self._responder = responder
        self._max_input_chars = max_input_chars
        self._reply_timeout_seconds = reply_timeout_seconds

    def create_conversation(self, title: str | None = None) -> Conversation:
        """创建新会话。"""
        return self._store.create_conversation(title)

    def list_conversations(self) -> list[Conversation]:
        """按最近活动时间倒序返回会话列表。"""
        return self._store.list_conversations()

    def list_messages(self, conversation_id: str) -> list[Message]:
        """返回指定会话已完成轮次的消息历史；会话不存在时抛出 ``ConversationNotFoundError``。"""
        return self._store.list_messages(conversation_id)

    async def send_message(
        self,
        conversation_id: str,
        client_message_id: str,
        text: str,
        request_id: str,
    ) -> TurnResult:
        """处理用户发送的一条消息并返回完整回复。

        日志仅记录各类标识、字符数与耗时，绝不输出消息原文。
        """
        logger.info(
            "收到发送消息请求 conversation_id=%s client_message_id=%s input_chars=%d",
            conversation_id,
            client_message_id,
            len(text),
        )
        self._validate_text(text)

        begin = self._store.begin_turn(
            conversation_id=conversation_id,
            client_message_id=client_message_id,
            request_id=request_id,
            user_text=text,
        )
        turn = begin.turn
        if begin.replayed:
            user_msg, reply_msg = self._store.get_turn_messages(turn.id)
            logger.info(
                "幂等重放已完成轮次 turn_id=%s conversation_id=%s original_request_id=%s",
                turn.id,
                conversation_id,
                turn.request_id,
            )
            return TurnResult(
                turn=turn,
                user_message=user_msg,
                reply_message=reply_msg,
                replayed=True,
            )

        history = self._store.list_messages(conversation_id)
        started_at = time.perf_counter()
        try:
            reply_text = await asyncio.wait_for(
                self._responder.reply(history, text),
                timeout=self._reply_timeout_seconds,
            )
        except TimeoutError:
            elapsed_ms = (time.perf_counter() - started_at) * 1000
            logger.warning(
                "生成回复超时 turn_id=%s conversation_id=%s timeout_s=%.2f elapsed_ms=%.2f",
                turn.id,
                conversation_id,
                self._reply_timeout_seconds,
                elapsed_ms,
            )
            self._store.fail_turn(turn.id, TurnStatus.FAILED, ReplyTimeoutError.code)
            raise ReplyTimeoutError() from None
        except asyncio.CancelledError:
            logger.warning(
                "生成回复协程被取消，标记为中断 turn_id=%s conversation_id=%s",
                turn.id,
                conversation_id,
            )
            self._store.fail_turn(turn.id, TurnStatus.INTERRUPTED, "CANCELLED")
            raise
        except AppError as exc:
            logger.warning(
                "生成回复抛出业务异常 turn_id=%s conversation_id=%s code=%s",
                turn.id,
                conversation_id,
                exc.code,
            )
            self._store.fail_turn(turn.id, TurnStatus.FAILED, exc.code)
            raise
        except Exception as exc:
            # 仅记录异常类名与标识，避免第三方供应商 SDK 异常文本中夹带密钥或对话内容写入日志
            logger.error(
                "生成回复出现未预期异常 turn_id=%s conversation_id=%s exc_type=%s",
                turn.id,
                conversation_id,
                type(exc).__name__,
            )
            self._store.fail_turn(turn.id, TurnStatus.FAILED, ReplyFailedError.code)
            raise ReplyFailedError() from None

        elapsed_ms = (time.perf_counter() - started_at) * 1000
        user_msg, reply_msg = self._store.complete_turn(turn.id, reply_text)
        turn.status = TurnStatus.COMPLETED
        logger.info(
            "消息处理完成 turn_id=%s conversation_id=%s reply_chars=%d elapsed_ms=%.2f",
            turn.id,
            conversation_id,
            len(reply_text),
            elapsed_ms,
        )
        return TurnResult(
            turn=turn,
            user_message=user_msg,
            reply_message=reply_msg,
            replayed=False,
        )

    def _validate_text(self, text: str) -> None:
        """校验用户输入非空白且未超过服务端字符数上限。"""
        if not text.strip():
            logger.info("拒绝空白消息输入 input_chars=%d", len(text))
            raise InputInvalidError("消息内容不能为空")
        if len(text) > self._max_input_chars:
            logger.info(
                "拒绝超长消息输入 input_chars=%d max_input_chars=%d",
                len(text),
                self._max_input_chars,
            )
            raise InputInvalidError(f"消息长度不能超过 {self._max_input_chars} 个字符")
