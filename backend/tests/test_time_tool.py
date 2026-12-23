"""M3 使用脚本模型驱动真实工具与 HTTP 接口，全程离线。"""

import asyncio
import json
from datetime import UTC, datetime

import httpx
import httpx2
import pytest
from langchain_core.messages import AIMessage, ToolMessage

from app.agent.llm_responder import LlmResponder
from app.agent.time_tool import get_current_time
from app.config import Settings
from app.errors import ReplyFailedError
from app.main import create_app
from tests.conftest import AUTH_HEADERS, TEST_ACCESS_TOKEN

SHANGHAI = "Asia/Shanghai"


def fixed_clock():
    return datetime(2026, 12, 23, tzinfo=UTC)


def test_shanghai_time():
    assert get_current_time(SHANGHAI, fixed_clock) == {
        "timezone": SHANGHAI,
        "time": "2026-12-23T08:00:00+08:00",
    }


def request_time(zone=SHANGHAI, name="get_current_time", call_id="call_1"):
    return AIMessage(
        content="",
        tool_calls=[{"name": name, "args": {"timezone": zone}, "id": call_id}],
    )


class TimeModel:
    def __init__(self):
        self.calls = []

    async def ainvoke(self, messages):
        self.calls.append(messages)
        last = messages[-1]
        if not isinstance(last, ToolMessage):
            return request_time()
        result = json.loads(last.content)
        return AIMessage(content=f"{result['timezone']} {result['time']}")


def responder(model):
    return LlmResponder(model, "stub", "助手", 1000, clock=fixed_clock)


async def test_http_tool_replay_and_history(capsys):
    model = TimeModel()
    settings = Settings(_env_file=None, access_token=TEST_ACCESS_TOKEN, responder_mode="fixed")
    app = create_app(settings=settings, responder=responder(model))
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://test", headers=AUTH_HEADERS
    ) as client:
        conv = await client.post("/api/conversations")
        path = f"/api/conversations/{conv.json()['conversation_id']}/messages"
        payload = {"client_message_id": "time_1", "text": "上海现在几点？PRIVATE"}
        response = await client.post(path, json=payload)
        assert response.status_code == 200
        data = response.json()
        assert data["reply"]["content"] == "Asia/Shanghai 2026-12-23T08:00:00+08:00"
        replay = await client.post(path, json=payload)
        assert replay.json()["reply"] == data["reply"]
        assert len((await client.get(path)).json()["items"]) == 2

    assert len(model.calls) == 2
    assistant, tool = model.calls[1][-2:]
    assert tool.tool_call_id == assistant.tool_calls[0]["id"] == "call_1"
    logs = capsys.readouterr().out
    records = [line for line in logs.splitlines() if "tool=get_current_time" in line]
    assert len(records) == 1
    assert data["request_id"] in records[0] and "status=ok" in records[0]
    assert "PRIVATE" not in logs and SHANGHAI not in logs


@pytest.mark.parametrize(
    ("call", "error"),
    [
        (request_time("../PRIVATE"), "invalid_timezone"),
        (request_time("Invalid/City"), "invalid_timezone"),
        (request_time(42), "invalid_arguments"),
        (request_time(name="PRIVATE"), "unknown_tool"),
    ],
)
async def test_correctable_tool_error(call, error, caplog):
    class CorrectingModel(TimeModel):
        async def ainvoke(self, messages):
            if len(messages) == 2:
                return call
            if len(messages) == 4:
                assert json.loads(messages[-1].content) == {"error": error}
                return request_time(call_id="corrected")
            return await super().ainvoke(messages)

    caplog.set_level("INFO", logger="app.agent.time_tool")
    assert SHANGHAI in await responder(CorrectingModel()).reply([], "几点")
    assert f"round=1 status={error}" in caplog.text
    assert "round=2 status=ok" in caplog.text
    assert "PRIVATE" not in caplog.text
    assert "Invalid/City" not in caplog.text
    assert SHANGHAI not in caplog.text


@pytest.mark.parametrize(("call_id", "count"), [(None, 1), ("loop", 3)])
async def test_invalid_id_or_loop_stops(call_id, count):
    class LoopModel(TimeModel):
        async def ainvoke(self, messages):
            self.calls.append(messages)
            return request_time(call_id=call_id)

    model = LoopModel()
    with pytest.raises(ReplyFailedError):
        await responder(model).reply([], "几点")
    assert len(model.calls) == count


async def test_graph_state_is_per_request():
    model = TimeModel()
    agent = responder(model)
    await asyncio.gather(agent.reply([], "first"), agent.reply([], "second"))
    assert sorted(len(messages) for messages in model.calls) == [2, 2, 4, 4]
    assert {messages[1].content for messages in model.calls if len(messages) == 4} == {
        "first",
        "second",
    }


async def test_openai_wire_format(monkeypatch):
    """在 HTTP 发送边界截获 SDK 请求，验证生产绑定、序列化和多调用关联。"""
    requests = []

    async def send(self, request, **kwargs):
        body = json.loads(request.content)
        requests.append(body)
        if len(requests) == 1:
            message = {
                "role": "assistant",
                "content": None,
                "tool_calls": [
                    {
                        "id": f"call_{index}",
                        "type": "function",
                        "function": {
                            "name": "get_current_time",
                            "arguments": json.dumps({"timezone": zone}),
                        },
                    }
                    for index, zone in enumerate([SHANGHAI, "UTC"])
                ],
            }
        else:
            message = {"role": "assistant", "content": "完成"}
        return httpx2.Response(
            200,
            request=request,
            json={
                "id": "test",
                "model": "stub",
                "created": 1,
                "object": "chat.completion",
                "choices": [
                    {
                        "index": 0,
                        "message": message,
                        "finish_reason": "tool_calls" if len(requests) == 1 else "stop",
                    }
                ],
            },
        )

    monkeypatch.setattr(httpx2.AsyncClient, "send", send)
    settings = Settings(
        _env_file=None,
        access_token=TEST_ACCESS_TOKEN,
        llm_model="stub",
        llm_api_key="offline-stub-key",
        llm_base_url="https://stub.invalid/v1",
    )
    assert await LlmResponder.from_settings(settings).reply([], "几点") == "完成"
    assert len(requests) == 2
    tool = requests[0]["tools"][0]["function"]
    assert tool["name"] == "get_current_time"
    assert tool["parameters"]["required"] == ["timezone"]
    results = requests[1]["messages"][-2:]
    assert [item["tool_call_id"] for item in results] == ["call_0", "call_1"]
    assert [json.loads(item["content"])["timezone"] for item in results] == [SHANGHAI, "UTC"]


async def test_timeout_after_tool_allows_retry():
    class SlowModel(TimeModel):
        async def ainvoke(self, messages):
            if len(self.calls) == 1:
                self.calls.append(messages)
                await asyncio.Event().wait()
            return await super().ainvoke(messages)

    model = SlowModel()
    settings = Settings(
        _env_file=None,
        access_token=TEST_ACCESS_TOKEN,
        responder_mode="fixed",
        reply_timeout_seconds=0.25,
    )
    app = create_app(settings=settings, responder=responder(model))
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://test", headers=AUTH_HEADERS
    ) as client:
        conv = await client.post("/api/conversations")
        path = f"/api/conversations/{conv.json()['conversation_id']}/messages"
        payload = {"client_message_id": "retry_time", "text": "几点"}
        assert (await client.post(path, json=payload)).status_code == 504
        assert isinstance(model.calls[-1][-1], ToolMessage)
        assert (await client.get(path)).json()["items"] == []
        assert (await client.post(path, json=payload)).status_code == 200
        assert len((await client.get(path)).json()["items"]) == 2


async def test_tool_batch_limit_and_retry(caplog):
    """超限整批拒绝，重试时允许恰好达到上限，不能留下半轮历史。"""

    class BatchModel(TimeModel):
        async def ainvoke(self, messages):
            if isinstance(messages[-1], ToolMessage):
                return await super().ainvoke(messages)
            count = 5 if not self.calls else 4
            self.calls.append(messages)
            return AIMessage(
                content="",
                tool_calls=[request_time(call_id=f"call_{i}").tool_calls[0] for i in range(count)],
            )

    model = BatchModel()
    settings = Settings(_env_file=None, access_token=TEST_ACCESS_TOKEN, responder_mode="fixed")
    app = create_app(settings=settings, responder=responder(model))
    caplog.set_level("INFO", logger="app.agent.time_tool")
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://test", headers=AUTH_HEADERS
    ) as client:
        conv = await client.post("/api/conversations")
        path = f"/api/conversations/{conv.json()['conversation_id']}/messages"
        payload = {"client_message_id": "batch_time", "text": "几点"}
        failed = await client.post(path, json=payload)
        assert failed.status_code == 502
        assert failed.json()["error"]["code"] == "REPLY_FAILED"
        assert "error_category=tool_batch_limit" in caplog.text
        assert "tool=get_current_time" not in caplog.text
        assert (await client.get(path)).json()["items"] == []

        retry = await client.post(path, json=payload)
        assert retry.status_code == 200
        assert len((await client.get(path)).json()["items"]) == 2

    assert caplog.text.count("tool=get_current_time") == 4
    results = [m for m in model.calls[-1] if isinstance(m, ToolMessage)]
    assert [m.tool_call_id for m in results] == [f"call_{i}" for i in range(4)]
