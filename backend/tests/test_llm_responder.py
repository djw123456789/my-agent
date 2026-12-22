"""M2 真实模型接入测试：覆盖配置边界、完整轮次上下文裁剪、Token 用量日志、超时/下游错误分级与脱敏。

所有测试均使用桩模型或模拟异常，零外部网络请求、零真实大模型调用。
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Callable
from datetime import UTC, datetime

import httpx
import openai
import pytest
from langchain_core.messages import AIMessage, BaseMessage, HumanMessage, SystemMessage
from pydantic import ValidationError

from app.agent.llm_responder import LlmResponder, build_prompt_messages
from app.agent.responder import FixedResponder
from app.chat.models import Message
from app.config import Settings
from app.main import create_app
from tests.conftest import AUTH_HEADERS, TEST_ACCESS_TOKEN

TEST_LLM_API_KEY = "sk-test-deepseek-secret-key-987654321"
TEST_LLM_MODEL = "deepseek-flash"
TEST_LLM_BASE_URL = "https://api.deepseek.com/v1"


class StubChatModel:
    """可编程异步桩聊天模型：记录收到的消息序列并按预设行为返回 AIMessage 或抛出异常。"""

    def __init__(
        self,
        handler: Callable[[list[BaseMessage]], AIMessage | BaseMessage],
    ) -> None:
        """初始化桩模型处理回调与调用记录列表。"""
        self._handler = handler
        self.calls: list[list[BaseMessage]] = []

    async def ainvoke(self, messages: list[BaseMessage]) -> BaseMessage:
        """异步记录输入消息并调用预设回调。"""
        self.calls.append(list(messages))
        result = self._handler(messages)
        if asyncio.iscoroutine(result):
            return await result
        return result


def make_history_message(idx: int, role: str, content: str) -> Message:
    """构造测试用历史消息实体。"""
    return Message(
        id=f"msg_{idx}",
        conversation_id="conv_test",
        turn_id=f"turn_{(idx + 1) // 2}",
        seq=idx,
        role=role,  # type: ignore[arg-type]
        content=content,
        created_at=datetime.now(UTC),
    )


def make_openai_status_error(
    cls: type[openai.APIStatusError],
    status_code: int,
    message: str,
) -> openai.APIStatusError:
    """构造带状态码与敏感错误文本的 OpenAI SDK 状态异常。"""
    req = httpx.Request("POST", "https://api.deepseek.com/v1/chat/completions")
    resp = httpx.Response(status_code=status_code, request=req)
    return cls(message, response=resp, body={"error": {"message": message}})


def test_llm_mode_is_default_and_validates_key_model_and_base_url() -> None:
    """验证默认 responder_mode 为 llm，强校验密钥（含占位拦截）、模型名与 URL，且报错不泄密。"""
    # 1. 默认模式为 llm，缺少 llm_api_key 或 llm_model 必须拒绝启动
    with pytest.raises(ValidationError):
        Settings(
            _env_file=None,
            access_token=TEST_ACCESS_TOKEN,  # type: ignore[arg-type]
            llm_model=TEST_LLM_MODEL,
        )

    with pytest.raises(ValidationError):
        Settings(
            _env_file=None,
            access_token=TEST_ACCESS_TOKEN,  # type: ignore[arg-type]
            llm_api_key=TEST_LLM_API_KEY,  # type: ignore[arg-type]
            llm_model="   ",
        )

    # 2. 公开样例占位密钥、尖括号占位符、含空白或非 ASCII 密钥均被拒绝，且异常文本不回显明文
    for bad_key in (
        "replace-with-your-llm-api-key",
        "REPLACE-WITH-YOUR-LLM-API-KEY",
        "<paste-deepseek-key-here>",
        "sk-with space-secret-9999",
        "sk-中文密钥-secret-8888",
        "   ",
    ):
        with pytest.raises(ValidationError) as exc_info:
            Settings(
                _env_file=None,
                access_token=TEST_ACCESS_TOKEN,  # type: ignore[arg-type]
                llm_api_key=bad_key,  # type: ignore[arg-type]
                llm_model=TEST_LLM_MODEL,
            )
        if bad_key.strip() and "replace" not in bad_key.lower():
            assert bad_key not in str(exc_info.value)

    # 3. 非 http/https 的 Base URL 必须拒绝
    with pytest.raises(ValidationError):
        Settings(
            _env_file=None,
            access_token=TEST_ACCESS_TOKEN,  # type: ignore[arg-type]
            llm_api_key=TEST_LLM_API_KEY,  # type: ignore[arg-type]
            llm_model=TEST_LLM_MODEL,
            llm_base_url="ftp://api.deepseek.com/v1",
        )

    # 4. 合法 DeepSeek 配置通过校验，默认 responder_mode == "llm"
    valid = Settings(
        _env_file=None,
        access_token=TEST_ACCESS_TOKEN,  # type: ignore[arg-type]
        llm_api_key=TEST_LLM_API_KEY,  # type: ignore[arg-type]
        llm_model=TEST_LLM_MODEL,
        llm_base_url=TEST_LLM_BASE_URL,
    )
    assert valid.responder_mode == "llm"
    assert valid.llm_api_key is not None
    assert valid.llm_api_key.get_secret_value() == TEST_LLM_API_KEY
    assert valid.llm_model == TEST_LLM_MODEL
    assert valid.llm_base_url == TEST_LLM_BASE_URL


def test_fixed_mode_boots_without_llm_credentials_and_llm_mode_wires_llm_responder(
    capsys: pytest.CaptureFixture[str],
) -> None:
    """验证 fixed 模式无需模型密钥即可启动，llm 模式默认组装 LlmResponder 且启动日志不泄密。"""
    fixed_settings = Settings(
        _env_file=None,
        access_token=TEST_ACCESS_TOKEN,  # type: ignore[arg-type]
        responder_mode="fixed",
    )
    fixed_app = create_app(settings=fixed_settings)
    assert isinstance(fixed_app.state.chat_service._responder, FixedResponder)

    llm_settings = Settings(
        _env_file=None,
        access_token=TEST_ACCESS_TOKEN,  # type: ignore[arg-type]
        responder_mode="llm",
        llm_api_key=TEST_LLM_API_KEY,  # type: ignore[arg-type]
        llm_model=TEST_LLM_MODEL,
        llm_base_url=TEST_LLM_BASE_URL,
    )
    llm_app = create_app(settings=llm_settings)
    assert isinstance(llm_app.state.chat_service._responder, LlmResponder)

    logs = capsys.readouterr().out
    assert "responder=LlmResponder" in logs
    assert f"model={TEST_LLM_MODEL}" in logs
    assert TEST_LLM_API_KEY not in logs
    assert TEST_ACCESS_TOKEN not in logs


def test_build_prompt_messages_trims_oldest_complete_turns_by_budget() -> None:
    """验证上下文构造按最近完整问答轮次裁剪，不截出半轮孤立消息且始终保留系统提示与当前输入。"""
    history = [
        make_history_message(1, "user", "第一轮很长的历史提问-1234567890"),
        make_history_message(2, "assistant", "第一轮很长的历史回答-1234567890"),
        make_history_message(3, "user", "第二轮问题"),
        make_history_message(4, "assistant", "第二轮回答"),
        make_history_message(5, "user", "第三轮问题"),
        make_history_message(6, "assistant", "第三轮回答"),
    ]
    # 预算刚好容纳第二轮（10 字符）+ 第三轮（10 字符）= 20 字符，容纳不下第一轮
    messages, kept_turns, total_turns = build_prompt_messages(
        system_prompt="你是个人 AI 助手。",
        history=history,
        user_text="第四轮当前追问",
        max_context_chars=24,
    )

    assert total_turns == 3
    assert kept_turns == 2
    assert isinstance(messages[0], SystemMessage)
    assert [(type(m), m.content) for m in messages[1:]] == [
        (HumanMessage, "第二轮问题"),
        (AIMessage, "第二轮回答"),
        (HumanMessage, "第三轮问题"),
        (AIMessage, "第三轮回答"),
        (HumanMessage, "第四轮当前追问"),
    ]

    # 极端小预算下，丢弃全部旧历史，但仍完整保留系统提示与本轮用户输入
    minimal_messages, minimal_kept, _ = build_prompt_messages(
        system_prompt="系统提示",
        history=history,
        user_text="本轮输入",
        max_context_chars=3,
    )
    assert minimal_kept == 0
    assert [(type(m), m.content) for m in minimal_messages] == [
        (SystemMessage, "系统提示"),
        (HumanMessage, "本轮输入"),
    ]


async def test_multi_turn_llm_conversation_logs_token_usage_without_leaking_content(
    capsys: pytest.CaptureFixture[str],
) -> None:
    """验证多轮历史正确传入模型、提取 Token 用量写入请求日志，且不打印密钥或对话正文。"""

    def responder_fn(messages: list[BaseMessage]) -> AIMessage:
        last_user = str(messages[-1].content)
        reply = f"模型答复（共收到 {len(messages)} 条上下文消息）"
        if "名字" in last_user and any("小明" in str(m.content) for m in messages):
            reply = "根据上文，你叫小明。"
        return AIMessage(
            content=reply,
            usage_metadata={"input_tokens": 35, "output_tokens": 12, "total_tokens": 47},
        )

    stub_model = StubChatModel(responder_fn)
    responder = LlmResponder(
        chat_model=stub_model,
        model_name=TEST_LLM_MODEL,
        system_prompt="你是一个简洁可靠的中文助手。",
        max_context_chars=12000,
    )
    settings = Settings(
        _env_file=None,
        access_token=TEST_ACCESS_TOKEN,  # type: ignore[arg-type]
        responder_mode="llm",
        llm_api_key=TEST_LLM_API_KEY,  # type: ignore[arg-type]
        llm_model=TEST_LLM_MODEL,
    )
    app = create_app(settings=settings, responder=responder)

    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app),
        base_url="http://test",
    ) as client:
        conv_resp = await client.post("/api/conversations", headers=AUTH_HEADERS)
        conv_id = conv_resp.json()["conversation_id"]

        r1 = await client.post(
            f"/api/conversations/{conv_id}/messages",
            headers=AUTH_HEADERS,
            json={"client_message_id": "m_llm_1", "text": "你好，我叫小明_PRIVATE_TEXT"},
        )
        assert r1.status_code == 200
        req_id_1 = r1.json()["request_id"]

        r2 = await client.post(
            f"/api/conversations/{conv_id}/messages",
            headers=AUTH_HEADERS,
            json={"client_message_id": "m_llm_2", "text": "请问我叫什么名字？"},
        )
        assert r2.status_code == 200
        assert r2.json()["reply"]["content"] == "根据上文，你叫小明。"

    # 校验两轮传入模型的消息序列：[System, Human] -> [System, Human, AI, Human]
    assert len(stub_model.calls) == 2
    assert [type(m) for m in stub_model.calls[0]] == [SystemMessage, HumanMessage]
    assert [type(m) for m in stub_model.calls[1]] == [
        SystemMessage,
        HumanMessage,
        AIMessage,
        HumanMessage,
    ]

    logs = capsys.readouterr().out
    assert f"[{req_id_1}]" in logs
    assert f"model={TEST_LLM_MODEL}" in logs
    assert "input_tokens=35 output_tokens=12 total_tokens=47" in logs
    assert TEST_LLM_API_KEY not in logs
    assert "小明_PRIVATE_TEXT" not in logs
    assert "根据上文，你叫小明" not in logs


@pytest.mark.parametrize(
    ("raised_exc", "expected_status", "expected_code", "expected_msg", "expected_category"),
    [
        (
            openai.APITimeoutError(request=httpx.Request("POST", "https://api.deepseek.com/v1")),
            504,
            "REPLY_TIMEOUT",
            "助手响应超时，请稍后重试",
            "timeout",
        ),
        (
            httpx.ReadTimeout("timed out reading sk-SECRET-IN-ERR-111"),
            504,
            "REPLY_TIMEOUT",
            "助手响应超时，请稍后重试",
            "timeout",
        ),
        (
            make_openai_status_error(
                openai.AuthenticationError,
                401,
                "Invalid API key sk-SECRET-IN-ERR-111 provided",
            ),
            502,
            "REPLY_FAILED",
            "模型服务认证失败，请检查服务端模型配置",
            "provider_auth",
        ),
        (
            make_openai_status_error(
                openai.RateLimitError,
                429,
                "Account org-SECRET-IN-ERR-111 exceeded quota",
            ),
            502,
            "REPLY_FAILED",
            "模型服务请求过于频繁或额度不足，请稍后重试",
            "rate_limit",
        ),
        (
            make_openai_status_error(
                openai.InternalServerError,
                500,
                "Upstream gateway crash sk-SECRET-IN-ERR-111",
            ),
            502,
            "REPLY_FAILED",
            "助手暂时无法回复，请稍后重试",
            "provider_unavailable",
        ),
    ],
)
async def test_llm_errors_map_to_safe_app_errors_and_release_turn_lock(
    raised_exc: Exception,
    expected_status: int,
    expected_code: str,
    expected_msg: str,
    expected_category: str,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """验证超时、401、429 与 5xx 统一映射为脱敏错误，且失败后释放会话锁可重试。"""
    should_fail = True

    def flaky_handler(messages: list[BaseMessage]) -> AIMessage:
        if should_fail:
            raise raised_exc
        return AIMessage(content="故障恢复后的正常回复")

    responder = LlmResponder(
        chat_model=StubChatModel(flaky_handler),
        model_name=TEST_LLM_MODEL,
        system_prompt="系统提示",
        max_context_chars=12000,
    )
    settings = Settings(
        _env_file=None,
        access_token=TEST_ACCESS_TOKEN,  # type: ignore[arg-type]
        responder_mode="llm",
        llm_api_key=TEST_LLM_API_KEY,  # type: ignore[arg-type]
        llm_model=TEST_LLM_MODEL,
    )
    app = create_app(settings=settings, responder=responder)

    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app),
        base_url="http://test",
    ) as client:
        conv_id = (await client.post("/api/conversations", headers=AUTH_HEADERS)).json()[
            "conversation_id"
        ]
        failed = await client.post(
            f"/api/conversations/{conv_id}/messages",
            headers=AUTH_HEADERS,
            json={"client_message_id": "m_err_1", "text": "触发模型异常"},
        )
        assert failed.status_code == expected_status
        err_body = failed.json()["error"]
        assert err_body["code"] == expected_code
        assert err_body["message"] == expected_msg
        assert "SECRET-IN-ERR-111" not in failed.text

        # 验证失败未写入半截历史，且会话忙碌态已释放，同一 client_message_id 重试可正常成功
        history_after_fail = await client.get(
            f"/api/conversations/{conv_id}/messages",
            headers=AUTH_HEADERS,
        )
        assert history_after_fail.json()["items"] == []

        should_fail = False
        recovered = await client.post(
            f"/api/conversations/{conv_id}/messages",
            headers=AUTH_HEADERS,
            json={"client_message_id": "m_err_1", "text": "触发模型异常"},
        )
        assert recovered.status_code == 200
        assert recovered.json()["reply"]["content"] == "故障恢复后的正常回复"

    logs = capsys.readouterr().out
    assert f"error_category={expected_category}" in logs
    assert "SECRET-IN-ERR-111" not in logs


async def test_empty_llm_reply_is_rejected_as_reply_failed(
    capsys: pytest.CaptureFixture[str],
) -> None:
    """验证模型返回空字符串或纯空白时拒绝入库，返回 502 REPLY_FAILED 并记录 empty_reply。"""
    responder = LlmResponder(
        chat_model=StubChatModel(lambda _: AIMessage(content="   \n  ")),
        model_name=TEST_LLM_MODEL,
        system_prompt="系统提示",
        max_context_chars=12000,
    )
    settings = Settings(
        _env_file=None,
        access_token=TEST_ACCESS_TOKEN,  # type: ignore[arg-type]
        responder_mode="llm",
        llm_api_key=TEST_LLM_API_KEY,  # type: ignore[arg-type]
        llm_model=TEST_LLM_MODEL,
    )
    app = create_app(settings=settings, responder=responder)

    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app),
        base_url="http://test",
    ) as client:
        conv_id = (await client.post("/api/conversations", headers=AUTH_HEADERS)).json()[
            "conversation_id"
        ]
        resp = await client.post(
            f"/api/conversations/{conv_id}/messages",
            headers=AUTH_HEADERS,
            json={"client_message_id": "m_empty_1", "text": "测试空白回复"},
        )

    assert resp.status_code == 502
    assert resp.json()["error"]["code"] == "REPLY_FAILED"
    assert "error_category=empty_reply" in capsys.readouterr().out


def test_debug_log_level_clamps_third_party_http_and_sdk_loggers(
    capsys: pytest.CaptureFixture[str],
) -> None:
    """验证开启 DEBUG 级别时，openai/httpx 等底层日志器仍被钳制在 WARNING 以防泄露密钥和报文。"""
    settings = Settings(
        _env_file=None,
        access_token=TEST_ACCESS_TOKEN,  # type: ignore[arg-type]
        responder_mode="fixed",
        log_level="DEBUG",
    )
    create_app(settings=settings)
    capsys.readouterr()

    for logger_name in ("openai", "httpx", "httpcore", "httpx2", "httpcore2"):
        logging.getLogger(logger_name).debug("DEBUG Leak: Authorization: Bearer sk-RAW-999")
        logging.getLogger(logger_name).info("INFO Leak: request body secret_prompt_999")

    leaked_out = capsys.readouterr().out
    assert "sk-RAW-999" not in leaked_out
    assert "secret_prompt_999" not in leaked_out
