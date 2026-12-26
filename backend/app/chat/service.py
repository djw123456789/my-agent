"""对话编排服务：串联输入校验、轮次登记、无锁回复生成、超时/取消控制与短事务落盘。"""

from __future__ import annotations

import asyncio
import logging
import time
from collections.abc import Sequence
from dataclasses import dataclass

from app.agent.responder import Responder
from app.chat.models import Conversation, Message, Turn, TurnStatus
from app.chat.store import ConversationStore
from app.chat.tool_trace import ToolSummary, tool_trace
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


@dataclass(frozen=True)
class PendingFailure:
    """存储暂不可写时保留原请求的终态和工具摘要，不缓存会话正文。"""

    turn_id: str
    request_id: str
    status: TurnStatus
    error_code: str
    tools: list[ToolSummary]


class ChatService:
    """对话核心业务服务。

    事务边界设计（兼容内存锁与 SQLite 持久化）：
    1. ``store.begin_turn`` 作为独立短事务完成幂等校验并将轮次置为 ``running``；
    2. ``responder.reply`` 外部调用期间不持有任何存储锁或数据库事务，跨会话可并发执行；
    3. ``store.complete_turn`` 作为独立原子短事务一次性写入双端消息并将轮次置为 ``completed``；
    4. 自 ``begin_turn`` 登记成功后，后续任意环节（含 ``list_messages``、``responder.reply``、
       ``complete_turn``）抛错均统一触发 ``_safe_fail_turn``。由于 ``store.fail_turn`` 仅在轮次仍为
       ``running`` 时条件更新，提交前失败可释放会话互斥，提交后返回异常不覆盖 ``completed``。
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
        self._pending_failures: dict[str, PendingFailure] = {}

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

        # 仅对确定已失败的请求补写终态。进程重启则由数据库启动恢复。
        if conversation_id in self._pending_failures:
            self._release_pending(conversation_id)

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

        trace_token = tool_trace.set([])
        try:
            history = self._store.list_messages(conversation_id)
            reply_text, elapsed_ms = await self._generate_reply(
                turn_id=turn.id,
                conversation_id=conversation_id,
                history=history,
                text=text,
            )
            user_msg, reply_msg = self._store.complete_turn(turn.id, reply_text)
        except asyncio.CancelledError:
            logger.warning(
                "轮次执行期间协程被取消，尝试释放运行态 turn_id=%s conversation_id=%s",
                turn.id,
                conversation_id,
            )
            self._safe_fail_turn(turn, TurnStatus.INTERRUPTED, "CANCELLED")
            raise
        except AppError as exc:
            self._safe_fail_turn(turn, TurnStatus.FAILED, exc.code)
            raise
        except Exception as exc:
            logger.error(
                "轮次执行期间发生存储或内部异常 turn_id=%s conversation_id=%s exc_type=%s",
                turn.id,
                conversation_id,
                type(exc).__name__,
            )
            self._safe_fail_turn(turn, TurnStatus.FAILED, AppError.code)
            raise AppError() from None
        finally:
            tool_trace.reset(trace_token)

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

    async def _generate_reply(
        self,
        turn_id: str,
        conversation_id: str,
        history: Sequence[Message],
        text: str,
    ) -> tuple[str, float]:
        """调用回复生成器并统计耗时，将超时与下游故障统一转换为可辨识的业务异常。"""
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
                turn_id,
                conversation_id,
                self._reply_timeout_seconds,
                elapsed_ms,
            )
            raise ReplyTimeoutError() from None
        except asyncio.CancelledError:
            raise
        except AppError as exc:
            logger.warning(
                "生成回复抛出业务异常 turn_id=%s conversation_id=%s code=%s",
                turn_id,
                conversation_id,
                exc.code,
            )
            raise
        except Exception as exc:
            # 仅记录异常类名与标识，避免第三方供应商 SDK 异常文本中夹带密钥或对话内容写入日志
            logger.error(
                "生成回复出现未预期异常 turn_id=%s conversation_id=%s exc_type=%s",
                turn_id,
                conversation_id,
                type(exc).__name__,
            )
            raise ReplyFailedError() from None

        elapsed_ms = (time.perf_counter() - started_at) * 1000
        return reply_text, elapsed_ms

    def _safe_fail_turn(self, turn: Turn, status: TurnStatus, error_code: str) -> None:
        """优先保留原业务错误，只有终态写入失败才推迟释放。"""
        try:
            self._store.fail_turn(turn.id, status, error_code, request_id=turn.request_id)
        except Exception as exc:
            self._pending_failures[turn.conversation_id] = PendingFailure(
                turn.id, turn.request_id, status, error_code, list(tool_trace.get() or [])
            )
            logger.error(
                "轮次释放延迟 turn_id=%s target_status=%s exc_type=%s",
                turn.id,
                status,
                type(exc).__name__,
            )

    def _release_pending(self, conversation_id: str) -> None:
        """补写只匹配原请求，成功或确认已结束后才移除记录。"""
        pending = self._pending_failures[conversation_id]
        token = tool_trace.set(pending.tools)
        try:
            changed = self._store.fail_turn(
                pending.turn_id, pending.status, pending.error_code, request_id=pending.request_id
            )
        except Exception as exc:
            logger.error(
                "轮次释放仍失败 turn_id=%s exc_type=%s", pending.turn_id, type(exc).__name__
            )
            raise AppError() from None
        finally:
            tool_trace.reset(token)
        del self._pending_failures[conversation_id]
        logger.info("轮次释放复核完成 turn_id=%s changed=%s", pending.turn_id, changed)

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
