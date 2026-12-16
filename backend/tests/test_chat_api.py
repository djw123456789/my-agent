"""M1 会话管理与固定回复接口测试：覆盖契约、隔离、幂等重试、并发互斥、超时、取消与日志脱敏。"""

from __future__ import annotations

import asyncio
import re

import httpx
import pytest

from app.main import create_app
from tests.conftest import (
    AUTH_HEADERS,
    ClientFactory,
    FailingResponder,
    GatedResponder,
    make_settings,
)

REQUEST_ID_PATTERN = re.compile(r"^req_[0-9a-f]{16}$")


async def create_conversation(
    client: httpx.AsyncClient,
    title: str | None = None,
) -> dict[str, str]:
    """调用创建会话接口并返回响应 JSON。"""
    resp = (
        await client.post("/api/conversations", headers=AUTH_HEADERS)
        if title is None
        else await client.post("/api/conversations", headers=AUTH_HEADERS, json={"title": title})
    )
    assert resp.status_code == 201, resp.text
    return resp.json()


async def send_message(
    client: httpx.AsyncClient,
    conversation_id: str,
    client_message_id: str,
    text: str,
) -> httpx.Response:
    """调用发送消息接口并返回原始 HTTP 响应。"""
    return await client.post(
        f"/api/conversations/{conversation_id}/messages",
        headers=AUTH_HEADERS,
        json={"client_message_id": client_message_id, "text": text},
    )


def assert_api_error(resp: httpx.Response, expected_status: int, expected_code: str) -> str:
    """断言统一错误结构，返回该次报错的 request_id。"""
    assert resp.status_code == expected_status, resp.text
    error = resp.json()["error"]
    assert error["code"] == expected_code
    assert REQUEST_ID_PATTERN.match(error["request_id"])
    assert resp.headers["X-Request-ID"] == error["request_id"]
    return error["request_id"]


async def test_all_conversation_endpoints_require_access_token(
    client: httpx.AsyncClient,
) -> None:
    """验证 4 个会话与消息接口在未携带令牌时均被 401 UNAUTHORIZED 拦截。"""
    checks = [
        await client.post("/api/conversations"),
        await client.get("/api/conversations"),
        await client.get("/api/conversations/conv_any/messages"),
        await client.post(
            "/api/conversations/conv_any/messages",
            json={"client_message_id": "m1", "text": "你好"},
        ),
    ]
    for resp in checks:
        assert_api_error(resp, 401, "UNAUTHORIZED")
        assert resp.headers.get("WWW-Authenticate") == "Bearer"


async def test_multi_turn_fixed_reply_and_history_order(client: httpx.AsyncClient) -> None:
    """验证新建会话后连续两轮对话返回包含轮次计数的固定回复，且消息历史按序持久在会话内。"""
    created = await create_conversation(client)
    conv_id = created["conversation_id"]
    assert conv_id.startswith("conv_")
    assert created["title"] == "新会话"

    first_resp = await send_message(client, conv_id, "msg_1", "你好")
    assert first_resp.status_code == 200
    first = first_resp.json()
    assert first["request_id"] == first_resp.headers["X-Request-ID"]
    assert first["conversation_id"] == conv_id
    assert first["client_message_id"] == "msg_1"
    assert first["replayed"] is False
    assert first["user_message"]["role"] == "user"
    assert first["user_message"]["content"] == "你好"
    assert first["reply"]["role"] == "assistant"
    assert "1" in first["reply"]["content"] and "你好" in first["reply"]["content"]

    second_resp = await send_message(client, conv_id, "msg_2", "继续追问")
    assert second_resp.status_code == 200
    second = second_resp.json()
    assert "2" in second["reply"]["content"] and "继续追问" in second["reply"]["content"]

    history_resp = await client.get(f"/api/conversations/{conv_id}/messages", headers=AUTH_HEADERS)
    assert history_resp.status_code == 200
    items = history_resp.json()["items"]
    assert [(m["role"], m["content"]) for m in items] == [
        ("user", "你好"),
        ("assistant", first["reply"]["content"]),
        ("user", "继续追问"),
        ("assistant", second["reply"]["content"]),
    ]


async def test_conversation_isolation_activity_ordering_and_title_generation(
    client: httpx.AsyncClient,
) -> None:
    """验证会话之间历史严格隔离、列表按最近活动倒序排列，且显式标题不会被自动覆盖。"""
    conv_default = (await create_conversation(client))["conversation_id"]
    conv_custom = (await create_conversation(client, title="学习计划"))["conversation_id"]
    conv_explicit_default_name = (await create_conversation(client, title="新会话"))[
        "conversation_id"
    ]

    # 刚创建时按创建顺序倒序排列
    initial_list = (await client.get("/api/conversations", headers=AUTH_HEADERS)).json()["items"]
    assert [c["conversation_id"] for c in initial_list] == [
        conv_explicit_default_name,
        conv_custom,
        conv_default,
    ]

    # 向默认标题会话发送带换行的消息：活动顺序跃升至首位，标题折叠换行为单行
    await send_message(client, conv_default, "a1", "项目名叫\nmy-agent")

    other_history = (
        await client.get(f"/api/conversations/{conv_custom}/messages", headers=AUTH_HEADERS)
    ).json()
    assert other_history["items"] == []

    # 向显式命名（包括显式命名为“新会话”）的会话发消息：原显式标题保持不变
    await send_message(client, conv_custom, "b1", "第一阶段任务")
    await send_message(client, conv_explicit_default_name, "c1", "不应覆盖显式标题")

    # 再次在 conv_default 发第二轮消息：标题维持首轮生成的标题，活动位置再次置顶
    await send_message(client, conv_default, "a2", "第二轮追问")

    updated_list = (await client.get("/api/conversations", headers=AUTH_HEADERS)).json()["items"]
    assert [c["conversation_id"] for c in updated_list] == [
        conv_default,
        conv_explicit_default_name,
        conv_custom,
    ]
    titles_by_id = {c["conversation_id"]: c["title"] for c in updated_list}
    assert titles_by_id[conv_default] == "项目名叫 my-agent"
    assert titles_by_id[conv_custom] == "学习计划"
    assert titles_by_id[conv_explicit_default_name] == "新会话"


async def test_completed_duplicate_replays_and_mismatched_payload_is_rejected(
    client: httpx.AsyncClient,
) -> None:
    """验证已完成的同 client_message_id 重试幂等返回原结果，篡改消息文本则以 422 拒绝。"""
    conv_id = (await create_conversation(client))["conversation_id"]
    first = (await send_message(client, conv_id, "dup_1", "你好")).json()

    replay_resp = await send_message(client, conv_id, "dup_1", "你好")
    assert replay_resp.status_code == 200
    replay = replay_resp.json()
    assert replay["replayed"] is True
    assert replay["request_id"] == first["request_id"]
    assert replay["user_message"]["message_id"] == first["user_message"]["message_id"]
    assert replay["reply"]["message_id"] == first["reply"]["message_id"]

    # 复用同一 client_message_id 但发送不同文本：必须拒绝，防止静默串消息
    mismatch = await send_message(client, conv_id, "dup_1", "另一条完全不同的话")
    assert_api_error(mismatch, 422, "INPUT_INVALID")

    history = (
        await client.get(f"/api/conversations/{conv_id}/messages", headers=AUTH_HEADERS)
    ).json()["items"]
    assert len(history) == 2


async def test_unknown_conversation_and_input_validation(client: httpx.AsyncClient) -> None:
    """验证不存在的会话返回 404，空消息与超长消息返回 422 INPUT_INVALID，非法 ID 返回 422。"""
    assert_api_error(
        await client.get("/api/conversations/conv_not_found/messages", headers=AUTH_HEADERS),
        404,
        "CONVERSATION_NOT_FOUND",
    )
    assert_api_error(
        await send_message(client, "conv_not_found", "m1", "你好"),
        404,
        "CONVERSATION_NOT_FOUND",
    )

    conv_id = (await create_conversation(client))["conversation_id"]
    assert_api_error(await send_message(client, conv_id, "m1", ""), 422, "INPUT_INVALID")
    assert_api_error(await send_message(client, conv_id, "m2", "   \n\t "), 422, "INPUT_INVALID")
    assert_api_error(await send_message(client, conv_id, "m3", "字" * 51), 422, "INPUT_INVALID")
    assert_api_error(
        await send_message(client, conv_id, "invalid id!", "你好"),
        422,
        "VALIDATION_ERROR",
    )


async def test_single_conversation_concurrency_and_cross_conversation_parallelism(
    client_factory: ClientFactory,
) -> None:
    """验证单会话重复提交返回 TURN_IN_PROGRESS、新轮次返回 CONVERSATION_BUSY，跨会话可并行。"""
    responder = GatedResponder()
    client = client_factory(responder=responder)
    conv_a = (await create_conversation(client))["conversation_id"]
    conv_b = (await create_conversation(client))["conversation_id"]

    first_task = asyncio.create_task(send_message(client, conv_a, "m1", "慢请求"))
    await asyncio.wait_for(responder.started.wait(), timeout=1.0)

    # 同一会话同 ID 同文本重复提交 -> TURN_IN_PROGRESS
    assert_api_error(await send_message(client, conv_a, "m1", "慢请求"), 409, "TURN_IN_PROGRESS")
    # 同一会话同 ID 不同文本 -> INPUT_INVALID
    assert_api_error(await send_message(client, conv_a, "m1", "篡改文本"), 422, "INPUT_INVALID")
    # 同一会话不同 ID 开启新轮次 -> CONVERSATION_BUSY
    assert_api_error(await send_message(client, conv_a, "m2", "抢占请求"), 409, "CONVERSATION_BUSY")

    # 跨会话 conv_b 可并行进入 responder（证明调用外部生成器期间未持有全局存储锁）
    second_task = asyncio.create_task(send_message(client, conv_b, "b1", "并行会话消息"))
    await asyncio.wait_for(responder.second_started.wait(), timeout=1.0)

    responder.release.set()
    assert (await first_task).status_code == 200
    assert (await second_task).status_code == 200


async def test_timeout_and_failure_keep_history_clean_and_support_explicit_retry(
    client_factory: ClientFactory,
) -> None:
    """验证超时返回 504 且不留半截历史，放行后同 ID 重试可成功；故障返回 502 且隐藏内部信息。"""
    responder = GatedResponder()
    client = client_factory(responder=responder, reply_timeout_seconds=0.05)
    conv_id = (await create_conversation(client))["conversation_id"]

    timeout_resp = await send_message(client, conv_id, "m_slow", "会超时的消息")
    assert_api_error(timeout_resp, 504, "REPLY_TIMEOUT")

    # 超时未完成轮次绝不能污染消息历史
    empty_history = (
        await client.get(f"/api/conversations/{conv_id}/messages", headers=AUTH_HEADERS)
    ).json()["items"]
    assert empty_history == []

    # 失败后若用原 client_message_id 但篡改文本，仍应拦截
    assert_api_error(
        await send_message(client, conv_id, "m_slow", "借用失败ID发别的内容"),
        422,
        "INPUT_INVALID",
    )

    # 放行门控后使用原 client_message_id 与原文本显式重试 -> 成功入库
    responder.release.set()
    retry_resp = await send_message(client, conv_id, "m_slow", "会超时的消息")
    assert retry_resp.status_code == 200
    assert retry_resp.json()["replayed"] is False
    assert responder.calls == 2

    # 下游非超时异常 -> 502 REPLY_FAILED，且绝不泄露内部异常中的密钥文本
    fail_client = client_factory(responder=FailingResponder())
    fail_conv = (await create_conversation(fail_client))["conversation_id"]
    fail_resp = await send_message(fail_client, fail_conv, "m_err", "触发下游异常")
    assert_api_error(fail_resp, 502, "REPLY_FAILED")
    assert "SK_PROVIDER_SECRET_000" not in fail_resp.text


async def test_cancelled_turn_is_marked_interrupted_and_can_be_retried() -> None:
    """验证生成回复期间协程被取消时，轮次标记为 interrupted 并释放会话锁，后续可正常重试。"""
    responder = GatedResponder()
    app = create_app(settings=make_settings(), responder=responder)
    chat_service = app.state.chat_service
    conv = chat_service.create_conversation()

    task = asyncio.create_task(chat_service.send_message(conv.id, "m_cancel", "取消我", "req_c1"))
    await asyncio.wait_for(responder.started.wait(), timeout=1.0)
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task

    assert chat_service.list_messages(conv.id) == []

    responder.release.set()
    recovered = await chat_service.send_message(conv.id, "m_cancel", "取消我", "req_c2")
    assert recovered.replayed is False
    assert len(chat_service.list_messages(conv.id)) == 2


async def test_chat_logs_correlate_request_id_without_leaking_conversation_content(
    capsys: pytest.CaptureFixture[str],
    client_factory: ClientFactory,
) -> None:
    """验证服务端按 request_id 串联记录会话、轮次与耗时元数据，且绝不记录用户对话原文或标题原文。"""
    client = client_factory()
    secret_title = "私密会话标题_DO_NOT_LOG_TITLE"
    secret_message = "我的私密提问正文_DO_NOT_LOG_MSG"

    conv = await create_conversation(client, title=secret_title)
    conv_id = conv["conversation_id"]
    resp = await send_message(client, conv_id, "m_priv", secret_message)
    assert resp.status_code == 200
    req_id = resp.json()["request_id"]

    logs = capsys.readouterr().out
    assert f"[{req_id}] app.chat.service: 收到发送消息请求" in logs
    assert f"conversation_id={conv_id}" in logs
    assert "elapsed_ms=" in logs
    assert secret_title not in logs
    assert secret_message not in logs
