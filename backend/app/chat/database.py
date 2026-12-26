"""SQLite 文件初始化、离线升级备份及短事务。仅支持单实例运行。"""

import logging
import sqlite3
from collections.abc import Iterator
from contextlib import closing, contextmanager
from pathlib import Path
from uuid import uuid4

from app.chat.models import utc_now

logger = logging.getLogger(__name__)
APPLICATION_ID = 1296123719
MIGRATIONS = (
    Path(__file__).with_name("migrations") / "001_chat.sql",
    Path(__file__).with_name("migrations") / "002_tools.sql",
)


def _backup(db: sqlite3.Connection, path: Path, version: int) -> None:
    """用 SQLite 快照生成独立备份，并实际还原到内存库检查完整性。"""
    backup = path.with_name(f"{path.name}.v{version}.{uuid4().hex}.bak")
    backup.touch(mode=0o600, exist_ok=False)
    with closing(sqlite3.connect(backup)) as copy, closing(sqlite3.connect(":memory:")) as restored:
        db.backup(copy)
        copy.backup(restored)
        if restored.execute("PRAGMA integrity_check").fetchall() != [("ok",)]:
            raise RuntimeError("数据库备份恢复校验失败")
    logger.info("迁移前备份恢复校验通过 version=%d backup=%s", version, backup.name)


def _check_schema(db: sqlite3.Connection) -> None:
    """迁移提交和轮次恢复之前核对应用需要的表、列与互斥索引。"""
    required = {
        "conversations": "id title created_at updated_at has_custom_title activity",
        "turns": (
            "id conversation_id client_message_id request_id user_text status "
            "created_at error_code finished_at"
        ),
        "messages": "id conversation_id turn_id seq role content created_at",
        "tool_calls": "turn_id request_id call_id round_number name status elapsed_ms",
    }
    for table, columns in required.items():
        actual = {row[0] for row in db.execute("SELECT name FROM pragma_table_info(?)", (table,))}
        if not actual.issuperset(columns.split()):
            raise RuntimeError(f"数据库结构不完整，检查 {table} 表及备份")

    index = db.execute(
        """SELECT 1 FROM pragma_index_list('turns')
           WHERE name='single_running_turn' AND "unique"=1 AND partial=1"""
    ).fetchone()
    if not index:
        raise RuntimeError("数据库结构不完整，缺少运行中轮次唯一索引")


def initialize(path: Path) -> None:
    """首次建库或顺序迁移，失败时不启动服务，也不回退到内存库。"""
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    if not path.exists():
        path.touch(mode=0o600, exist_ok=False)
    with closing(sqlite3.connect(path)) as db, db:
        db.execute("PRAGMA foreign_keys=ON")
        version = db.execute("PRAGMA user_version").fetchone()[0]
        identity = db.execute("PRAGMA application_id").fetchone()[0]
        if not 0 <= version <= len(MIGRATIONS):
            raise RuntimeError(f"不支持的数据库版本 {version}")
        if version == 0:
            if identity or db.execute("SELECT 1 FROM sqlite_master LIMIT 1").fetchone():
                raise RuntimeError("拒绝覆盖未识别的数据库")
        elif identity != APPLICATION_ID:
            raise RuntimeError("数据库应用标识不匹配")

        if version < len(MIGRATIONS):
            if version:
                _backup(db, path, version)
            # executescript 会先提交已有事务，因此 BEGIN 必须在脚本内部。
            sql = ["BEGIN IMMEDIATE;"]
            for number, file in enumerate(MIGRATIONS[version:], start=version + 1):
                sql.extend([file.read_text(encoding="utf-8"), f"PRAGMA user_version={number};"])
            db.executescript("\n".join(sql))
        else:
            db.execute("BEGIN IMMEDIATE")

        _check_schema(db)
        # 单进程启动时旧 running 不再有执行者，只允许由客户端显式重试。
        recovered = db.execute(
            """UPDATE turns SET status='interrupted', error_code='RESTART', finished_at=?
               WHERE status='running'""",
            (utc_now().isoformat(),),
        ).rowcount
    logger.info("SQLite 初始化完成 version=%d interrupted=%d", len(MIGRATIONS), recovered)


@contextmanager
def transaction(path: Path, *, write: bool = False) -> Iterator[sqlite3.Connection]:
    """每次操作独立连接。写事务在读取状态之前取得写锁，杜绝先查后写竞态。"""
    with closing(sqlite3.connect(path.as_uri() + "?mode=rw", uri=True, timeout=0.2)) as db, db:
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA foreign_keys=ON")
        db.execute("BEGIN IMMEDIATE" if write else "BEGIN")
        yield db
