"""M4：使用独立文件验证服务重开、事务边界和版本迁移。"""

import sqlite3
from contextlib import closing

import httpx
import pytest

from app.chat.models import TurnStatus
from app.main import create_app
from tests.conftest import AUTH_HEADERS, make_settings


def client(path, responder=None):
    app = create_app(settings=make_settings(db_path=path), responder=responder)
    return httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://test", headers=AUTH_HEADERS
    )


async def test_restart_replays_without_model(tmp_path):
    path = tmp_path / "nested" / "chat.db"
    payload = {"client_message_id": "first", "text": " hello   world "}
    async with client(path) as first:
        created = await first.post("/api/conversations")
        cid = created.json()["conversation_id"]
        url = f"/api/conversations/{cid}/messages"
        original = (await first.post(url, json=payload)).json()

    class UnexpectedModel:
        async def reply(self, history, user_text):
            pytest.fail("重放不能再次调用模型")

    async with client(path, UnexpectedModel()) as restarted:
        result = await restarted.post(url, json=payload)
        assert result.status_code == 200
        assert result.json() == {**original, "replayed": True}
        items = (await restarted.get("/api/conversations")).json()["items"]
        assert items[0]["title"] == "hello world"
        assert len((await restarted.get(url)).json()["items"]) == 2
        conflict = await restarted.post(url, json={**payload, "text": "changed"})
        assert conflict.status_code == 422


def test_interrupted_retry_and_rollback(tmp_path):
    from app.chat.sqlite_store import SQLiteConversationStore

    path = tmp_path / "chat.db"
    store = SQLiteConversationStore(path)
    cid = store.create_conversation("保留标题").id
    turn = store.begin_turn(cid, "key", "req1", "hello").turn
    store = SQLiteConversationStore(path)
    with closing(sqlite3.connect(path)) as db:
        assert db.execute("SELECT status FROM turns").fetchone()[0] == "interrupted"
        db.execute("""
            CREATE TRIGGER reject_reply BEFORE INSERT ON messages
            WHEN NEW.role = 'assistant' BEGIN SELECT RAISE(ABORT, 'injected'); END
        """)
        retry = store.begin_turn(cid, "key", "req2", "hello")
        assert retry.turn.id == turn.id and retry.turn.request_id == "req2"
        with pytest.raises(sqlite3.IntegrityError):
            store.complete_turn(turn.id, "reply")
        assert store.list_messages(cid) == []
        assert store.fail_turn(turn.id, TurnStatus.FAILED, "TEST")
        db.execute("DROP TRIGGER reject_reply")

    store.begin_turn(cid, "key", "req3", "hello")
    pair = store.complete_turn(turn.id, "reply")
    assert not store.fail_turn(turn.id, TurnStatus.FAILED, "LATE")
    assert store.get_turn_messages(turn.id) == pair
    assert store.get_conversation(cid).title == "保留标题"


def test_upgrade_backup_and_refuse_newer_schema(tmp_path):
    from app.chat.database import MIGRATIONS
    from app.chat.sqlite_store import SQLiteConversationStore

    path = tmp_path / "old.db"
    with closing(sqlite3.connect(path)) as db:
        db.executescript(MIGRATIONS[0].read_text())
        db.execute("PRAGMA user_version=1")
        db.execute("""
            INSERT INTO conversations VALUES
            ('test', 'old', '2026-01-01T00:00:00+00:00', '2026-01-01T00:00:00+00:00', 1, 1)
        """)
        db.commit()
    store = SQLiteConversationStore(path)
    assert store.list_conversations()[0].title == "old"
    (backup,) = tmp_path.glob("*.bak")
    with closing(sqlite3.connect(backup)) as db:
        assert db.execute("PRAGMA user_version").fetchone()[0] == 1
        assert db.execute("SELECT title FROM conversations").fetchone()[0] == "old"
    with closing(sqlite3.connect(path)) as db:
        db.execute("PRAGMA user_version=999")
    with pytest.raises(RuntimeError, match="版本"):
        SQLiteConversationStore(path)


async def test_tool_summary_is_private_and_not_repeated(tmp_path):
    from tests.test_time_tool import TimeModel, responder

    path = tmp_path / "tools.db"
    async with client(path, responder(TimeModel())) as app:
        cid = (await app.post("/api/conversations")).json()["conversation_id"]
        url = f"/api/conversations/{cid}/messages"
        payload = {"client_message_id": "t1", "text": "几点"}
        data = (await app.post(url, json=payload)).json()
        assert (await app.post(url, json=payload)).json()["replayed"]
        assert len((await app.get(url)).json()["items"]) == 2
    with closing(sqlite3.connect(path)) as db:
        rows = db.execute("SELECT request_id,call_id,name,status FROM tool_calls").fetchall()
        assert rows == [(data["request_id"], "call_1", "get_current_time", "ok")]
        assert "Asia/Shanghai" not in str(db.execute("SELECT * FROM tool_calls").fetchall())


def test_failed_migration_rolls_back(tmp_path, monkeypatch):
    from app.chat import database

    path = tmp_path / "broken.db"
    invalid = tmp_path / "invalid.sql"
    invalid.write_text("CREATE TABLE partial(id TEXT); SELECT * FROM missing;")
    monkeypatch.setattr(database, "MIGRATIONS", (*database.MIGRATIONS, invalid))
    with pytest.raises(sqlite3.OperationalError):
        database.initialize(path)
    with closing(sqlite3.connect(path)) as db:
        assert db.execute("PRAGMA user_version").fetchone()[0] == 0
        assert not db.execute("SELECT name FROM sqlite_master").fetchall()


def test_unknown_database_untouched(tmp_path):
    from app.chat.database import initialize

    path = tmp_path / "other.db"
    with closing(sqlite3.connect(path)) as db:
        db.execute("CREATE TABLE existing(id INTEGER)")
    with pytest.raises(RuntimeError, match="未识别"):
        initialize(path)
    with closing(sqlite3.connect(path)) as db:
        assert db.execute("SELECT name FROM sqlite_master").fetchall() == [("existing",)]


async def test_tool_failure_and_retry_keep_attempts_separate(tmp_path):
    from tests.test_time_tool import TimeModel, request_time, responder

    class RetryModel(TimeModel):
        async def ainvoke(self, messages):
            if not self.calls:
                self.calls.append(messages)
                return request_time("Invalid/PRIVATE")
            if len(self.calls) == 1:
                self.calls.append(messages)
                raise RuntimeError("provider failed")
            return await super().ainvoke(messages)

    path = tmp_path / "retry.db"
    async with client(path, responder(RetryModel())) as app:
        cid = (await app.post("/api/conversations")).json()["conversation_id"]
        url = f"/api/conversations/{cid}/messages"
        payload = {"client_message_id": "t1", "text": "几点"}
        failure = await app.post(url, json=payload)
        assert failure.status_code == 502
        assert not (await app.get(url)).json()["items"]
        retry = await app.post(url, json=payload)
        assert retry.status_code == 200
    with closing(sqlite3.connect(path)) as db:
        rows = db.execute("SELECT request_id,status FROM tool_calls ORDER BY rowid").fetchall()
        assert rows == [
            (failure.json()["error"]["request_id"], "invalid_timezone"),
            (retry.json()["request_id"], "ok"),
        ]
        assert "PRIVATE" not in str(db.execute("SELECT * FROM tool_calls").fetchall())


async def test_tool_write_failure_releases_turn(tmp_path):
    """即使工具摘要写入失败，也不能让会话永久处于运行中。"""
    from tests.test_time_tool import TimeModel, responder

    path = tmp_path / "fault.db"
    async with client(path, responder(TimeModel())) as app:
        cid = (await app.post("/api/conversations")).json()["conversation_id"]
        url = f"/api/conversations/{cid}/messages"
        payload = {"client_message_id": "tool_write", "text": "几点"}
        with closing(sqlite3.connect(path)) as db:
            db.execute("""
                CREATE TRIGGER reject_tool BEFORE INSERT ON tool_calls
                BEGIN SELECT RAISE(ABORT, 'injected'); END
            """)
            assert (await app.post(url, json=payload)).status_code == 500
            assert (await app.get(url)).json()["items"] == []
            db.execute("DROP TRIGGER reject_tool")
        assert (await app.post(url, json=payload)).status_code == 200
        assert len((await app.get(url)).json()["items"]) == 2


@pytest.mark.parametrize("lock", ["BEGIN", "BEGIN IMMEDIATE"])
async def test_database_unlock_allows_retry_without_restart(tmp_path, lock):
    """另一连接阻止提交和失败清理后，原服务应能接着处理请求。"""
    import asyncio

    from tests.conftest import GatedResponder

    path = tmp_path / "locked.db"
    model = GatedResponder()
    payload = {"client_message_id": "retry", "text": "测试锁释放"}
    async with client(path, model) as app:
        cid = (await app.post("/api/conversations")).json()["conversation_id"]
        url = f"/api/conversations/{cid}/messages"
        request = asyncio.create_task(app.post(url, json=payload))
        await asyncio.wait_for(model.started.wait(), timeout=2)
        with closing(sqlite3.connect(path)) as db:
            db.execute(lock)
            db.execute("SELECT status FROM turns").fetchall()
            model.release.set()
            assert (await request).status_code == 500
            db.rollback()
            assert db.execute("SELECT status FROM turns").fetchone()[0] == "running"

        assert not (await app.get(url)).json()["items"]
        assert (await app.post(url, json=payload)).status_code == 200
        assert (await app.post(url, json=payload)).json()["replayed"]
        assert model.calls == 2
        assert len((await app.get(url)).json()["items"]) == 2
        fresh = {**payload, "client_message_id": "next"}
        assert (await app.post(url, json=fresh)).status_code == 200


def test_late_failure_cannot_cancel_new_attempt(tmp_path):
    from app.chat.sqlite_store import SQLiteConversationStore

    store = SQLiteConversationStore(tmp_path / "late.db")
    cid = store.create_conversation().id
    turn = store.begin_turn(cid, "key", "first", "hello").turn
    store.fail_turn(turn.id, TurnStatus.FAILED, "TEST")
    store.begin_turn(cid, "key", "second", "hello")
    assert not store.fail_turn(turn.id, TurnStatus.FAILED, "LATE", request_id="first")
    assert store.complete_turn(turn.id, "reply")[1].content == "reply"


@pytest.mark.parametrize(
    "damage",
    [
        "DROP TABLE messages",
        "ALTER TABLE tool_calls RENAME COLUMN call_id TO old_id",
        "DROP INDEX single_running_turn",
    ],
)
def test_incomplete_schema_fails_before_recovery(tmp_path, damage):
    """版本号正确但结构异常时不应宣告可用或修改旧轮次。"""
    from app.chat.sqlite_store import SQLiteConversationStore

    path = tmp_path / "incomplete.db"
    store = SQLiteConversationStore(path)
    cid = store.create_conversation().id
    store.begin_turn(cid, "key", "req", "hello")
    with closing(sqlite3.connect(path)) as db:
        db.execute(damage)
        with pytest.raises(RuntimeError, match="数据库结构"):
            SQLiteConversationStore(path)
        assert db.execute("SELECT status FROM turns").fetchone()[0] == "running"


async def test_deferred_tool_summary_keeps_original_request(tmp_path):
    """工具执行后锁库，解锁前重试不得调用模型，解锁后旧摘要归入第一次尝试。"""
    from tests.test_time_tool import TimeModel, responder

    path = tmp_path / "deferred.db"

    class LockingModel(TimeModel):
        async def ainvoke(self, messages):
            result = await super().ainvoke(messages)
            if len(self.calls) == 2:
                db.execute("BEGIN IMMEDIATE")
            return result

    model = LockingModel()
    async with client(path, responder(model)) as app:
        cid = (await app.post("/api/conversations")).json()["conversation_id"]
        url = f"/api/conversations/{cid}/messages"
        payload = {"client_message_id": "one", "text": "几点"}
        with closing(sqlite3.connect(path)) as db:
            first = await app.post(url, json=payload)
            assert first.status_code == 500
            assert (await app.post(url, json=payload)).status_code == 500
            assert len(model.calls) == 2
            db.rollback()

            second = await app.post(url, json={**payload, "client_message_id": "two"})
            assert second.status_code == 200
            rows = db.execute(
                """SELECT t.status, c.request_id FROM turns t JOIN tool_calls c ON c.turn_id=t.id
                   ORDER BY c.rowid"""
            ).fetchall()
            assert rows == [
                ("failed", first.json()["error"]["request_id"]),
                ("completed", second.json()["request_id"]),
            ]
            assert len((await app.get(url)).json()["items"]) == 2
