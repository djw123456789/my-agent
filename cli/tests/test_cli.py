"""终端客户端单元测试：覆盖令牌安全读取、契约解析、URL 编码、交互式重试与脱敏日志。"""

from __future__ import annotations

import io
import json
from collections.abc import Callable

import httpx
import pytest

from my_agent_cli.client import ApiClient, ApiError
from my_agent_cli.main import (
    EXIT_API_ERROR,
    EXIT_CONNECTION,
    EXIT_OK,
    EXIT_USAGE,
    main,
    run_chat,
)

TEST_TOKEN = "cli-test-token-0123456789"


def make_reply_payload(
    text: str,
    reply_text: str,
    *,
    conversation_id: str = "conv_1",
    client_message_id: str = "cli_1",
    request_id: str = "req_0123456789abcdef",
    replayed: bool = False,
) -> dict[str, object]:
    """构造与后端 SendMessageResponse 一致的标准成功载荷。"""
    return {
        "request_id": request_id,
        "conversation_id": conversation_id,
        "client_message_id": client_message_id,
        "replayed": replayed,
        "user_message": {
            "message_id": "msg_u1",
            "role": "user",
            "content": text,
            "created_at": "2026-12-16T08:00:00Z",
        },
        "reply": {
            "message_id": "msg_a1",
            "role": "assistant",
            "content": reply_text,
            "created_at": "2026-12-16T08:00:01Z",
        },
    }


def make_client(
    handler: Callable[[httpx.Request], httpx.Response],
    token: str | None = TEST_TOKEN,
) -> ApiClient:
    """创建注入 MockTransport 的测试客户端。"""
    return ApiClient(
        base_url="http://127.0.0.1:8000",
        token=token,
        transport=httpx.MockTransport(handler),
    )


def test_health_command_succeeds_without_any_token(monkeypatch: pytest.MonkeyPatch) -> None:
    """验证 health 子命令无需设置访问令牌即可调用公开的 /health 接口。"""
    monkeypatch.delenv("MY_AGENT_ACCESS_TOKEN", raising=False)
    monkeypatch.delenv("MY_AGENT_TOKEN", raising=False)
    seen_auth: list[str | None] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen_auth.append(request.headers.get("Authorization"))
        return httpx.Response(
            200,
            json={"status": "ok", "version": "0.1.0"},
            headers={"X-Request-ID": "req_health01"},
        )

    out, err = io.StringIO(), io.StringIO()
    code = main(
        ["health"],
        out=out,
        err=err,
        transport=httpx.MockTransport(handler),
        is_tty=False,
    )

    assert code == EXIT_OK
    assert seen_auth == [None]
    assert "ok" in out.getvalue() and "0.1.0" in out.getvalue()


def test_token_loading_from_env_or_tty_and_rejects_unsafe_cli_flag_or_bad_chars(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """验证令牌支持环境变量与 TTY 无回显输入，拒绝明文 --token 参数及非法空白/非 ASCII 令牌。"""
    monkeypatch.delenv("MY_AGENT_ACCESS_TOKEN", raising=False)
    monkeypatch.delenv("MY_AGENT_TOKEN", raising=False)

    # 1. 非交互环境下未配置环境变量 -> 返回 EXIT_USAGE，不阻塞等待输入
    out, err = io.StringIO(), io.StringIO()
    code = main(["list"], out=out, err=err, is_tty=False)
    assert code == EXIT_USAGE
    assert "MY_AGENT_ACCESS_TOKEN" in err.getvalue()

    # 2. 交互式 TTY 下通过无回显回调读取令牌
    seen_headers: list[str] = []

    def ok_list(request: httpx.Request) -> httpx.Response:
        seen_headers.append(request.headers["Authorization"])
        return httpx.Response(200, json={"items": []})

    out, err = io.StringIO(), io.StringIO()
    code = main(
        ["list"],
        out=out,
        err=err,
        transport=httpx.MockTransport(ok_list),
        is_tty=True,
        prompt_token=lambda _: TEST_TOKEN,
    )
    assert code == EXIT_OK
    assert seen_headers == [f"Bearer {TEST_TOKEN}"]

    # 3. 环境变量含空白或非 ASCII 字符 -> 返回 EXIT_USAGE 且错误输出不回显令牌原文
    bad_secret = "非法中文令牌_BAD_SECRET_999"
    monkeypatch.setenv("MY_AGENT_ACCESS_TOKEN", bad_secret)
    out, err = io.StringIO(), io.StringIO()
    code = main(["list"], out=out, err=err, is_tty=False)
    assert code == EXIT_USAGE
    assert bad_secret not in err.getvalue()
    assert "BAD_SECRET_999" not in err.getvalue()

    # 4. 不提供 --token 明文命令行选项（避免暴露在 ps 进程列表中）
    with pytest.raises(SystemExit) as exc_info:
        main(["--token", "leaked", "list"], out=io.StringIO(), err=io.StringIO())
    assert exc_info.value.code == EXIT_USAGE


def test_subcommands_new_list_history_and_send(monkeypatch: pytest.MonkeyPatch) -> None:
    """验证 new、list、history、send 四个业务子命令的数据展示与请求载荷契约。"""
    monkeypatch.setenv("MY_AGENT_ACCESS_TOKEN", TEST_TOKEN)
    captured_send: dict[str, object] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        if request.method == "POST" and request.url.path == "/api/conversations":
            body = json.loads(request.content) if request.content else {}
            return httpx.Response(
                201,
                json={
                    "conversation_id": "conv_abc",
                    "title": body.get("title") or "新会话",
                    "created_at": "2026-12-16T08:00:00Z",
                    "updated_at": "2026-12-16T08:00:00Z",
                },
            )
        if request.method == "GET" and request.url.path == "/api/conversations":
            return httpx.Response(
                200,
                json={
                    "items": [
                        {
                            "conversation_id": "conv_abc",
                            "title": "项目讨论",
                            "created_at": "2026-12-16T08:00:00Z",
                            "updated_at": "2026-12-16T08:01:00Z",
                        }
                    ]
                },
            )
        if request.method == "GET" and request.url.path == "/api/conversations/conv_abc/messages":
            return httpx.Response(
                200,
                json={
                    "conversation_id": "conv_abc",
                    "items": [
                        {
                            "message_id": "m1",
                            "role": "user",
                            "content": "你好",
                            "created_at": "t1",
                        },
                        {
                            "message_id": "m2",
                            "role": "assistant",
                            "content": "固定回复：你好",
                            "created_at": "t2",
                        },
                    ],
                },
            )
        if request.method == "POST" and request.url.path == "/api/conversations/conv_abc/messages":
            captured_send.update(json.loads(request.content))
            return httpx.Response(
                200,
                json=make_reply_payload(
                    "你好",
                    "【固定回复】已收到你的第 1 条消息：你好",
                    conversation_id="conv_abc",
                    client_message_id=str(captured_send["client_message_id"]),
                    request_id="req_send_888",
                ),
            )
        raise AssertionError(f"Unexpected request: {request.method} {request.url.path}")

    transport = httpx.MockTransport(handler)

    out_new = io.StringIO()
    assert (
        main(["new", "--title", "项目讨论"], out=out_new, err=io.StringIO(), transport=transport)
        == EXIT_OK
    )
    assert out_new.getvalue().strip() == "conv_abc"

    out_list = io.StringIO()
    assert main(["list"], out=out_list, err=io.StringIO(), transport=transport) == EXIT_OK
    assert "conv_abc" in out_list.getvalue() and "项目讨论" in out_list.getvalue()

    out_hist = io.StringIO()
    assert (
        main(["history", "conv_abc"], out=out_hist, err=io.StringIO(), transport=transport)
        == EXIT_OK
    )
    assert "你：你好" in out_hist.getvalue()
    assert "助手：固定回复：你好" in out_hist.getvalue()

    out_send, err_send = io.StringIO(), io.StringIO()
    code = main(
        ["send", "conv_abc", "你好", "--client-message-id", "cli_fixed_01"],
        out=out_send,
        err=err_send,
        transport=transport,
    )
    assert code == EXIT_OK
    assert captured_send == {"client_message_id": "cli_fixed_01", "text": "你好"}
    assert "助手：【固定回复】已收到你的第 1 条消息：你好" in out_send.getvalue()
    assert "req_send_888" in err_send.getvalue()


def test_error_responses_non_json_and_network_failures(monkeypatch: pytest.MonkeyPatch) -> None:
    """验证服务端超时错误、网关 HTML 错误、2xx 非法 JSON 与网络断连的退出码、请求 ID 与重试提示。"""
    monkeypatch.setenv("MY_AGENT_ACCESS_TOKEN", TEST_TOKEN)

    # 1. 服务端 504 REPLY_TIMEOUT 统一错误 -> EXIT_API_ERROR，
    #    输出 request_id 与重试 client_message_id
    def timeout_handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            504,
            json={
                "error": {
                    "code": "REPLY_TIMEOUT",
                    "message": "助手响应超时，请稍后重试",
                    "request_id": "req_timeout_01",
                }
            },
            headers={"X-Request-ID": "req_timeout_01"},
        )

    err_timeout = io.StringIO()
    code = main(
        ["send", "conv_1", "慢问题", "--client-message-id", "cli_retry_me"],
        out=io.StringIO(),
        err=err_timeout,
        transport=httpx.MockTransport(timeout_handler),
    )
    assert code == EXIT_API_ERROR
    assert "REPLY_TIMEOUT" in err_timeout.getvalue()
    assert "req_timeout_01" in err_timeout.getvalue()
    assert "--client-message-id cli_retry_me" in err_timeout.getvalue()

    # 2. 反向代理返回非 JSON 502 HTML -> 退化为 HTTP_502 且绝不把原始 HTML 打到终端
    def html_502(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            502,
            text="<html><body>secret_nginx_upstream_host</body></html>",
            headers={"Content-Type": "text/html", "X-Request-ID": "req_gw_502"},
        )

    with pytest.raises(ApiError) as exc_502:
        make_client(html_502).list_conversations()
    assert exc_502.value.code == "HTTP_502"
    assert exc_502.value.request_id == "req_gw_502"
    assert "secret_nginx_upstream_host" not in str(exc_502.value)

    # 3. 错误地址返回 200 HTML（非 JSON） -> 抛 INVALID_RESPONSE 而非 JSONDecodeError 崩溃
    def html_200(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, text="<html>hello</html>")

    with pytest.raises(ApiError) as exc_200:
        make_client(html_200).list_conversations()
    assert exc_200.value.code == "INVALID_RESPONSE"

    # 4. 网络连接失败 -> EXIT_CONNECTION 并提示重试 ID
    def net_fail(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("connection refused", request=request)

    err_net = io.StringIO()
    code_net = main(
        ["send", "conv_1", "你好", "--client-message-id", "cli_net_01"],
        out=io.StringIO(),
        err=err_net,
        transport=httpx.MockTransport(net_fail),
    )
    assert code_net == EXIT_CONNECTION
    assert "--client-message-id cli_net_01" in err_net.getvalue()


def test_conversation_id_encoding_prevents_url_path_traversal() -> None:
    """验证会话 ID 中的斜杠、问号与相对路径符均被安全编码或拦截，防止客户端 URL 越界。"""
    seen_paths: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen_paths.append(str(request.url.raw_path, "ascii"))
        return httpx.Response(200, json={"conversation_id": "x", "items": []})

    client = make_client(handler)
    client.list_messages("conv/with/slash?x=1#frag")
    assert seen_paths == ["/api/conversations/conv%2Fwith%2Fslash%3Fx%3D1%23frag/messages"]

    for bad_id in ("", "   ", ".", ".."):
        with pytest.raises(ValueError):
            client.list_messages(bad_id)


def test_interactive_chat_retry_reuses_id_and_clears_on_conversation_switch() -> None:
    """验证交互式 chat 中 /retry 复用原 client_message_id，且切换会话后不会跨会话误重放。"""
    sent_records: list[tuple[str, str, str]] = []
    fail_next_send = True

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal fail_next_send
        if request.method == "POST" and request.url.path == "/api/conversations":
            return httpx.Response(
                201,
                json={
                    "conversation_id": "conv_1",
                    "title": "新会话",
                    "created_at": "t",
                    "updated_at": "t",
                },
            )
        if request.method == "GET" and request.url.path == "/api/conversations/conv_2/messages":
            return httpx.Response(200, json={"conversation_id": "conv_2", "items": []})
        if request.method == "GET" and request.url.path == "/api/conversations/conv_404/messages":
            return httpx.Response(
                404,
                json={
                    "error": {
                        "code": "CONVERSATION_NOT_FOUND",
                        "message": "会话不存在",
                        "request_id": "req_404",
                    }
                },
            )
        if request.method == "POST" and request.url.path.endswith("/messages"):
            conv_id = request.url.path.split("/")[3]
            payload = json.loads(request.content)
            sent_records.append((conv_id, payload["client_message_id"], payload["text"]))
            if fail_next_send:
                fail_next_send = False
                return httpx.Response(
                    504,
                    json={
                        "error": {
                            "code": "REPLY_TIMEOUT",
                            "message": "超时",
                            "request_id": "req_t1",
                        }
                    },
                )
            return httpx.Response(
                200,
                json=make_reply_payload(
                    payload["text"],
                    f"已回复：{payload['text']}",
                    conversation_id=conv_id,
                    client_message_id=payload["client_message_id"],
                ),
            )
        raise AssertionError(f"Unexpected request: {request.method} {request.url.path}")

    client = make_client(handler)
    out = io.StringIO()

    # 流程：
    # 1) 发送“第一句”（504 失败） -> 2) /retry（复用同 ID 成功）
    # 3) 再构造一次失败“待切换失败消息” -> 4) /switch 缺参数提示用法（不发给服务端）
    # 5) /switch conv_404 失败（保持在 conv_1，失败记录仍在）
    # 6) /switch conv_2 成功（自动清空旧会话失败记录） -> 7) /retry 提示无待重试消息 -> 8) /quit
    script_step = 0

    def next_input(_: str) -> str:
        nonlocal fail_next_send, script_step
        script_step += 1
        if script_step == 1:
            return "第一句"
        if script_step == 2:
            return "/retry"
        if script_step == 3:
            fail_next_send = True
            return "待切换失败消息"
        if script_step == 4:
            return "/switch"
        if script_step == 5:
            return "/switch conv_404"
        if script_step == 6:
            return "/switch conv_2"
        if script_step == 7:
            return "/retry"
        return "/quit"

    code = run_chat(client, None, out, read_line=next_input)
    assert code == EXIT_OK

    # 断言第 1 次与第 2 次（/retry）发送到 conv_1 的 client_message_id 完全一致，
    # 且后续未向 conv_2 误重放
    assert len(sent_records) == 3
    assert sent_records[0][0] == "conv_1" and sent_records[1][0] == "conv_1"
    assert sent_records[0][1] == sent_records[1][1]
    assert sent_records[0][2] == "第一句"
    assert sent_records[2][0] == "conv_1" and sent_records[2][2] == "待切换失败消息"

    rendered = out.getvalue()
    assert "req_t1" in rendered
    assert "已回复：第一句" in rendered
    assert "用法：/switch <conversation_id>" in rendered
    assert "已切换到会话 conv_2" in rendered
    assert "当前会话没有需要重试的消息" in rendered


def test_verbose_logs_correlate_request_id_without_leaking_token_or_message(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """验证开启 -vv 详细日志时，stderr 包含请求元数据与 request_id，绝不泄露令牌或对话原文。"""
    secret_token = "tok_CLI_SUPER_SECRET_123456"
    secret_text = "终端私密提问正文_DO_NOT_LOG_CLI"
    monkeypatch.setenv("MY_AGENT_ACCESS_TOKEN", secret_token)

    def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        return httpx.Response(
            200,
            json=make_reply_payload(
                secret_text,
                "私密回复_DO_NOT_LOG_REPLY",
                client_message_id=body["client_message_id"],
                request_id="req_log_check_01",
            ),
            headers={"X-Request-ID": "req_log_check_01"},
        )

    out, err = io.StringIO(), io.StringIO()
    code = main(
        ["-vv", "send", "conv_1", secret_text],
        out=out,
        err=err,
        transport=httpx.MockTransport(handler),
    )

    assert code == EXIT_OK
    err_output = err.getvalue()
    assert "request_id=req_log_check_01" in err_output
    assert "POST /api/conversations/conv_1/messages" in err_output
    assert secret_token not in err_output
    assert secret_text not in err_output
    assert "DO_NOT_LOG_REPLY" not in err_output


def test_client_ignores_proxy_env_by_default(monkeypatch: pytest.MonkeyPatch) -> None:
    """验证 ApiClient 构造 httpx.Client 时禁用系统/环境代理，避免代理改写请求或转发令牌。"""
    captured: dict[str, object] = {}
    real_client = httpx.Client

    def spy_client(*args: object, **kwargs: object) -> httpx.Client:
        captured.update(kwargs)
        return real_client(*args, **kwargs)

    monkeypatch.setattr(httpx, "Client", spy_client)
    monkeypatch.setenv("HTTP_PROXY", "http://127.0.0.1:7897")
    monkeypatch.setenv("ALL_PROXY", "http://127.0.0.1:7897")

    with make_client(lambda request: httpx.Response(200, json={"items": []})) as client:
        assert captured.get("trust_env") is False
        assert client.list_conversations() == []


def test_2xx_missing_fields_raise_invalid_response(monkeypatch: pytest.MonkeyPatch) -> None:
    """验证 2xx 响应缺必填字段或列表项非对象时转为 INVALID_RESPONSE，而非未捕获 KeyError。"""
    monkeypatch.setenv("MY_AGENT_ACCESS_TOKEN", TEST_TOKEN)

    def empty_object(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={})

    def malformed_payloads(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/health":
            return httpx.Response(200, json={"status": "ok"})
        if request.method == "GET" and request.url.path == "/api/conversations":
            return httpx.Response(200, json={"items": ["not-an-object"]})
        if request.method == "GET" and request.url.path.endswith("/messages"):
            return httpx.Response(200, json={"items": "not-a-list"})
        return httpx.Response(200, json={"conversation_id": "conv_1", "reply": "not-an-object"})

    with make_client(empty_object) as client:
        for call in (client.health, lambda: client.create_conversation("标题")):
            with pytest.raises(ApiError) as exc_info:
                call()
            assert exc_info.value.code == "INVALID_RESPONSE"
        with pytest.raises(ApiError) as exc_send:
            client.send_message("conv_1", "你好", client_message_id="cli_1")
        assert exc_send.value.code == "INVALID_RESPONSE"

    with make_client(malformed_payloads) as client:
        for call in (
            client.health,
            client.list_conversations,
            lambda: client.list_messages("conv_1"),
        ):
            with pytest.raises(ApiError) as exc_info:
                call()
            assert exc_info.value.code == "INVALID_RESPONSE"
        with pytest.raises(ApiError) as exc_reply:
            client.send_message("conv_1", "你好", client_message_id="cli_1")
        assert exc_reply.value.code == "INVALID_RESPONSE"

    # CLI 入口应输出友好错误信息和统一退出码，不泄露 Python 堆栈
    for argv in (["new"], ["send", "conv_1", "你好", "--client-message-id", "cli_1"]):
        out, err = io.StringIO(), io.StringIO()
        code = main(
            argv,
            out=out,
            err=err,
            transport=httpx.MockTransport(empty_object),
            is_tty=False,
        )
        assert code == EXIT_API_ERROR
        assert "INVALID_RESPONSE" in err.getvalue()
        assert "KeyError" not in err.getvalue()
        assert "Traceback" not in err.getvalue()
