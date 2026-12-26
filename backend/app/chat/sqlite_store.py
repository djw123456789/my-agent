"""会话存储的 SQLite 实现。每个公开方法独立完成一次短事务。"""

import logging
import sqlite3
from datetime import datetime
from pathlib import Path

from app.chat.database import initialize, transaction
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
from app.chat.store import TITLE_MAX_CHARS, BeginTurnResult, collapse_single_line
from app.chat.tool_trace import tool_trace
from app.errors import (
    ConversationBusyError,
    ConversationNotFoundError,
    InputInvalidError,
    TurnInProgressError,
)

logger = logging.getLogger(__name__)


def _conversation(row: sqlite3.Row) -> Conversation:
    return Conversation(
        id=row["id"],
        title=row["title"],
        has_custom_title=bool(row["has_custom_title"]),
        created_at=datetime.fromisoformat(row["created_at"]),
        updated_at=datetime.fromisoformat(row["updated_at"]),
    )


def _message(row: sqlite3.Row) -> Message:
    return Message(
        id=row["id"],
        conversation_id=row["conversation_id"],
        turn_id=row["turn_id"],
        seq=row["seq"],
        role=Role(row["role"]),
        content=row["content"],
        created_at=datetime.fromisoformat(row["created_at"]),
    )


def _turn(row: sqlite3.Row) -> Turn:
    return Turn(
        id=row["id"],
        conversation_id=row["conversation_id"],
        client_message_id=row["client_message_id"],
        request_id=row["request_id"],
        user_text=row["user_text"],
        status=TurnStatus(row["status"]),
        created_at=datetime.fromisoformat(row["created_at"]),
        error_code=row["error_code"],
        finished_at=datetime.fromisoformat(row["finished_at"]) if row["finished_at"] else None,
    )


def _require_conversation(db: sqlite3.Connection, cid: str) -> None:
    if not db.execute("SELECT 1 FROM conversations WHERE id=?", (cid,)).fetchone():
        raise ConversationNotFoundError()


def _save_tools(db: sqlite3.Connection, turn_id: str) -> None:
    """将当前尝试的工具摘要与轮次终态一同提交，重放不经过此处。"""
    calls = tool_trace.get()
    if not calls:
        return
    db.executemany(
        """INSERT INTO tool_calls
           (turn_id, request_id, call_id, round_number, name, status, elapsed_ms)
           SELECT id, request_id, ?, ?, ?, ?, ? FROM turns WHERE id=?""",
        [(c.call_id, c.round_number, c.name, c.status, c.elapsed_ms, turn_id) for c in calls],
    )


class SQLiteConversationStore:
    """单进程应用启动时构造一次，跨请求共享文件路径，不共享连接。"""

    def __init__(self, path: Path) -> None:
        self.path = path.expanduser().resolve()
        try:
            initialize(self.path)
        except (OSError, sqlite3.Error, RuntimeError) as exc:
            logger.error("SQLite 初始化失败 exc_type=%s", type(exc).__name__)
            raise

    def create_conversation(self, title: str | None = None) -> Conversation:
        cleaned = collapse_single_line(title or "")
        cid = new_id("conv")
        with transaction(self.path, write=True) as db:
            now = utc_now()
            db.execute(
                """INSERT INTO conversations
                   (id, title, created_at, updated_at, has_custom_title, activity)
                   SELECT ?, ?, ?, ?, ?, COALESCE(MAX(activity), 0)+1 FROM conversations""",
                (cid, cleaned or DEFAULT_TITLE, now.isoformat(), now.isoformat(), bool(cleaned)),
            )
        logger.info("会话创建完成 conversation_id=%s", cid)
        return Conversation(cid, cleaned or DEFAULT_TITLE, now, now, bool(cleaned))

    def list_conversations(self) -> list[Conversation]:
        with transaction(self.path) as db:
            rows = db.execute("SELECT * FROM conversations ORDER BY updated_at DESC, activity DESC")
            return [_conversation(row) for row in rows]

    def get_conversation(self, conversation_id: str) -> Conversation | None:
        with transaction(self.path) as db:
            row = db.execute(
                "SELECT * FROM conversations WHERE id=?", (conversation_id,)
            ).fetchone()
            return _conversation(row) if row else None

    def list_messages(self, conversation_id: str) -> list[Message]:
        with transaction(self.path) as db:
            _require_conversation(db, conversation_id)
            rows = db.execute(
                "SELECT * FROM messages WHERE conversation_id=? ORDER BY seq", (conversation_id,)
            )
            return [_message(row) for row in rows]

    def begin_turn(
        self, conversation_id: str, client_message_id: str, request_id: str, user_text: str
    ) -> BeginTurnResult:
        """串行判定同 ID 重放、冲突和失败重试，返回后即可无锁调用模型。"""
        with transaction(self.path, write=True) as db:
            _require_conversation(db, conversation_id)
            row = db.execute(
                "SELECT * FROM turns WHERE conversation_id=? AND client_message_id=?",
                (conversation_id, client_message_id),
            ).fetchone()
            if row:
                if row["user_text"] != user_text:
                    raise InputInvalidError(
                        "client_message_id 已被其他消息内容使用，请生成新的消息 ID"
                    )
                if row["status"] == TurnStatus.COMPLETED:
                    return BeginTurnResult(_turn(row), replayed=True)
                if row["status"] == TurnStatus.RUNNING:
                    raise TurnInProgressError()

            busy = db.execute(
                "SELECT 1 FROM turns WHERE conversation_id=? AND status='running'",
                (conversation_id,),
            ).fetchone()
            if busy:
                raise ConversationBusyError()

            if row:
                turn_id = row["id"]
                db.execute(
                    """UPDATE turns SET request_id=?, status='running',
                       error_code=NULL, finished_at=NULL WHERE id=?""",
                    (request_id, turn_id),
                )
            else:
                turn_id = new_id("turn")
                db.execute(
                    """INSERT INTO turns
                       (id, conversation_id, client_message_id, request_id, user_text,
                        status, created_at) VALUES (?, ?, ?, ?, ?, 'running', ?)""",
                    (
                        turn_id,
                        conversation_id,
                        client_message_id,
                        request_id,
                        user_text,
                        utc_now().isoformat(),
                    ),
                )
            turn = _turn(db.execute("SELECT * FROM turns WHERE id=?", (turn_id,)).fetchone())
        logger.info("登记运行中轮次 turn_id=%s retry=%s", turn_id, row is not None)
        return BeginTurnResult(turn, replayed=False)

    def complete_turn(self, turn_id: str, reply_text: str) -> tuple[Message, Message]:
        """两条消息、自动标题、工具摘要及终态共同提交或回滚。"""
        with transaction(self.path, write=True) as db:
            row = db.execute("SELECT * FROM turns WHERE id=?", (turn_id,)).fetchone()
            if not row or row["status"] != TurnStatus.RUNNING:
                raise RuntimeError("轮次未处于运行状态")
            turn = _turn(row)
            cid = turn.conversation_id
            seq = db.execute(
                "SELECT COALESCE(MAX(seq),0)+1 FROM messages WHERE conversation_id=?", (cid,)
            ).fetchone()[0]
            now = utc_now()
            user = Message(
                new_id("msg"), cid, turn_id, seq, Role.USER, turn.user_text, turn.created_at
            )
            reply = Message(new_id("msg"), cid, turn_id, seq + 1, Role.ASSISTANT, reply_text, now)
            db.executemany(
                """INSERT INTO messages
                   (id, conversation_id, turn_id, seq, role, content, created_at)
                   VALUES (?, ?, ?, ?, ?, ?, ?)""",
                [
                    (m.id, cid, turn_id, m.seq, m.role, m.content, m.created_at.isoformat())
                    for m in (user, reply)
                ],
            )
            if seq == 1:
                db.execute(
                    """UPDATE conversations SET title=?, has_custom_title=1
                       WHERE id=? AND has_custom_title=0""",
                    (collapse_single_line(turn.user_text)[:TITLE_MAX_CHARS] or DEFAULT_TITLE, cid),
                )
            db.execute(
                """UPDATE conversations SET updated_at=?,
                   activity=(SELECT MAX(activity)+1 FROM conversations) WHERE id=?""",
                (now.isoformat(), cid),
            )
            _save_tools(db, turn_id)
            db.execute(
                "UPDATE turns SET status='completed', finished_at=? WHERE id=?",
                (now.isoformat(), turn_id),
            )
        logger.info("轮次已提交 turn_id=%s conversation_id=%s", turn_id, cid)
        return user, reply

    def fail_turn(
        self, turn_id: str, status: TurnStatus, error_code: str, *, request_id: str | None = None
    ) -> bool:
        """只有运行态允许释放，避免覆盖已经提交的回复。"""
        with transaction(self.path, write=True) as db:
            changed = db.execute(
                """UPDATE turns SET status=?, error_code=?, finished_at=?
                   WHERE id=? AND status='running' AND (? IS NULL OR request_id=?)""",
                (status, error_code, utc_now().isoformat(), turn_id, request_id, request_id),
            ).rowcount
            if changed and tool_trace.get():
                # 摘要写入本身可能是本轮失败的原因，不能让它再次回滚运行态释放。
                db.execute("SAVEPOINT failure_tools")
                try:
                    _save_tools(db, turn_id)
                except sqlite3.Error as exc:
                    db.execute("ROLLBACK TO failure_tools")
                    logger.error(
                        "失败轮次工具摘要未保存 turn_id=%s exc_type=%s",
                        turn_id,
                        type(exc).__name__,
                    )
                db.execute("RELEASE failure_tools")
        logger.info("轮次释放 turn_id=%s status=%s changed=%d", turn_id, status, changed)
        return bool(changed)

    def get_turn_messages(self, turn_id: str) -> tuple[Message, Message]:
        with transaction(self.path) as db:
            rows = db.execute(
                "SELECT * FROM messages WHERE turn_id=? ORDER BY seq", (turn_id,)
            ).fetchall()
            if len(rows) != 2:
                raise RuntimeError("已完成轮次缺少完整消息")
            return _message(rows[0]), _message(rows[1])
