"""支持时间工具的真实大模型回复生成器实现（基于 LangChain OpenAI 兼容聊天模型抽象）。

负责按字符预算选取最近的完整历史问答轮次、组装系统提示与当前输入、调用远程模型接口、
提取 Token 用量写入请求关联日志，并将供应商超时、鉴权、限流与服务不可用统一映射为脱敏业务异常。
"""

from __future__ import annotations

import asyncio
import logging
import time
from collections.abc import Mapping, Sequence
from typing import Protocol

import httpx
import openai
from langchain_core.messages import AIMessage, BaseMessage, HumanMessage, SystemMessage
from langchain_openai import ChatOpenAI

from app.agent.time_tool import TIME_TOOL, Clock, utc_now
from app.agent.tool_graph import build_graph
from app.chat.models import Message
from app.config import Settings
from app.errors import ReplyFailedError, ReplyTimeoutError

logger = logging.getLogger(__name__)

PROVIDER_AUTH_ERROR_MESSAGE = "模型服务认证失败，请检查服务端模型配置"
PROVIDER_RATE_LIMIT_ERROR_MESSAGE = "模型服务请求过于频繁或额度不足，请稍后重试"


class ChatModelProtocol(Protocol):
    """最小化异步聊天模型协议，兼容 ``ChatOpenAI`` 与单元测试桩模型。"""

    async def ainvoke(self, input: list[BaseMessage]) -> BaseMessage:
        """异步传入消息序列并返回模型响应消息。"""
        ...


def _group_complete_turns(history: Sequence[Message]) -> list[tuple[Message, Message]]:
    """从按时间排序的已完成历史中提取成对的 ``(user, assistant)`` 完整轮次。"""
    turns: list[tuple[Message, Message]] = []
    idx = 0
    total = len(history)
    while idx + 1 < total:
        first = history[idx]
        second = history[idx + 1]
        if first.role == "user" and second.role == "assistant":
            turns.append((first, second))
            idx += 2
        else:
            idx += 1
    return turns


def build_prompt_messages(
    system_prompt: str,
    history: Sequence[Message],
    user_text: str,
    max_context_chars: int,
) -> tuple[list[BaseMessage], int, int]:
    """按字符预算由近及远选取完整历史轮次，组装发送给聊天模型的消息列表。

    始终完整保留系统提示词与本轮用户输入，且历史只按成对的 ``(user, assistant)`` 整轮纳入或丢弃，
    避免截断出半轮孤立消息导致模型上下文角色错位。

    :return: ``(消息列表, 实际纳入的历史轮次数, 历史总完整轮次数)``
    """
    complete_turns = _group_complete_turns(history)
    selected_reversed: list[tuple[Message, Message]] = []
    used_chars = 0

    for user_msg, assistant_msg in reversed(complete_turns):
        turn_chars = len(user_msg.content) + len(assistant_msg.content)
        if used_chars + turn_chars > max_context_chars:
            break
        selected_reversed.append((user_msg, assistant_msg))
        used_chars += turn_chars

    selected_turns = list(reversed(selected_reversed))
    prompt_messages: list[BaseMessage] = [SystemMessage(content=system_prompt)]
    for user_msg, assistant_msg in selected_turns:
        prompt_messages.append(HumanMessage(content=user_msg.content))
        prompt_messages.append(AIMessage(content=assistant_msg.content))
    prompt_messages.append(HumanMessage(content=user_text))

    return prompt_messages, len(selected_turns), len(complete_turns)


def _extract_reply_text(message: BaseMessage) -> str:
    """从 LangChain 返回的 ``BaseMessage`` 中提取纯文本内容（兼容字符串与内容分块列表）。"""
    content = message.content
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        parts: list[str] = []
        for block in content:
            if isinstance(block, str):
                parts.append(block)
            elif isinstance(block, Mapping):
                text_piece = block.get("text")
                if isinstance(text_piece, str):
                    parts.append(text_piece)
        return "".join(parts)
    return ""


def _extract_usage_tokens(message: BaseMessage) -> tuple[str, str, str]:
    """提取模型返回的输入、输出与总 Token 用量（无用量元数据时返回 ``-``）。"""
    usage = getattr(message, "usage_metadata", None)
    if isinstance(usage, Mapping):
        in_tok = usage.get("input_tokens")
        out_tok = usage.get("output_tokens")
        tot_tok = usage.get("total_tokens")
        return (
            str(in_tok) if in_tok is not None else "-",
            str(out_tok) if out_tok is not None else "-",
            str(tot_tok) if tot_tok is not None else "-",
        )
    return ("-", "-", "-")


class LlmResponder:
    """调用真实大模型的回复生成器，遵循 ``Responder`` 协议。

    日志仅记录模型名、轮次统计、字符数、耗时、Token 用量与错误分类，绝不输出密钥或对话原文。
    """

    def __init__(
        self,
        chat_model: ChatModelProtocol,
        model_name: str,
        system_prompt: str,
        max_context_chars: int,
        *,
        clock: Clock = utc_now,
    ) -> None:
        """初始化真实大模型回复生成器。"""
        self._chat_model = chat_model
        self._model_name = model_name
        self._system_prompt = system_prompt
        self._max_context_chars = max_context_chars
        self._graph = build_graph(self._invoke_model, clock)

    @property
    def model_name(self) -> str:
        """返回当前绑定的模型名称。"""
        return self._model_name

    @classmethod
    def from_settings(cls, settings: Settings) -> LlmResponder:
        """根据已通过启动校验的全局配置构建 OpenAI 兼容聊天模型回复生成器。"""
        if settings.llm_api_key is None:
            raise ValueError("缺少 MY_AGENT_LLM_API_KEY，无法初始化 LlmResponder")

        # 关闭 SDK 隐式后台重试（max_retries=0），保证超时预算可控，重试统一由客户端幂等触发
        chat_model = ChatOpenAI(
            model=settings.llm_model,
            api_key=settings.llm_api_key,
            base_url=settings.llm_base_url,
            timeout=settings.reply_timeout_seconds,
            max_retries=0,
        )
        return cls(
            chat_model=chat_model.bind_tools([TIME_TOOL]),
            model_name=settings.llm_model,
            system_prompt=settings.llm_system_prompt,
            max_context_chars=settings.llm_max_context_chars,
        )

    async def _invoke_model(self, messages: list[BaseMessage]) -> BaseMessage:
        """单独统计每次模型调用，包含只返回工具指令的响应。"""
        started = time.perf_counter()
        message = await self._chat_model.ainvoke(messages)
        logger.info(
            "模型调用完成 model=%s elapsed_ms=%.2f "
            "input_tokens=%s output_tokens=%s total_tokens=%s",
            self._model_name,
            (time.perf_counter() - started) * 1000,
            *_extract_usage_tokens(message),
        )
        return message

    async def reply(self, history: Sequence[Message], user_text: str) -> str:
        """构造上下文并调用大模型生成完整回复，统一捕获并脱敏转换下游异常。"""
        messages, kept_turns, total_turns = build_prompt_messages(
            system_prompt=self._system_prompt,
            history=history,
            user_text=user_text,
            max_context_chars=self._max_context_chars,
        )
        logger.info(
            "模型请求开始 model=%s kept_turns=%d total_turns=%d prompt_messages=%d input_chars=%d",
            self._model_name,
            kept_turns,
            total_turns,
            len(messages),
            len(user_text),
        )

        started_at = time.perf_counter()
        try:
            state = await self._graph.ainvoke({"messages": messages, "rounds": 0})
            ai_message = state["messages"][-1]
        except ReplyFailedError:
            raise
        except asyncio.CancelledError:
            raise
        except (TimeoutError, httpx.TimeoutException, openai.APITimeoutError) as exc:
            elapsed_ms = (time.perf_counter() - started_at) * 1000
            logger.warning(
                "模型请求超时 error_category=timeout model=%s elapsed_ms=%.2f exc_type=%s",
                self._model_name,
                elapsed_ms,
                type(exc).__name__,
            )
            raise ReplyTimeoutError() from None
        except (openai.AuthenticationError, openai.PermissionDeniedError) as exc:
            elapsed_ms = (time.perf_counter() - started_at) * 1000
            logger.warning(
                "模型服务鉴权失败 error_category=provider_auth "
                "model=%s elapsed_ms=%.2f exc_type=%s",
                self._model_name,
                elapsed_ms,
                type(exc).__name__,
            )
            raise ReplyFailedError(PROVIDER_AUTH_ERROR_MESSAGE) from None
        except openai.RateLimitError as exc:
            elapsed_ms = (time.perf_counter() - started_at) * 1000
            logger.warning(
                "模型服务限流或额度不足 error_category=rate_limit "
                "model=%s elapsed_ms=%.2f exc_type=%s",
                self._model_name,
                elapsed_ms,
                type(exc).__name__,
            )
            raise ReplyFailedError(PROVIDER_RATE_LIMIT_ERROR_MESSAGE) from None
        except Exception as exc:
            elapsed_ms = (time.perf_counter() - started_at) * 1000
            logger.error(
                "模型服务调用失败 error_category=provider_unavailable "
                "model=%s elapsed_ms=%.2f exc_type=%s",
                self._model_name,
                elapsed_ms,
                type(exc).__name__,
            )
            raise ReplyFailedError() from None

        elapsed_ms = (time.perf_counter() - started_at) * 1000
        reply_text = _extract_reply_text(ai_message).strip()
        if not reply_text:
            logger.warning(
                "模型返回空白回复 error_category=empty_reply model=%s elapsed_ms=%.2f",
                self._model_name,
                elapsed_ms,
            )
            raise ReplyFailedError()

        logger.info(
            "回复生成完成 model=%s reply_chars=%d elapsed_ms=%.2f rounds=%d",
            self._model_name,
            len(reply_text),
            elapsed_ms,
            state["rounds"],
        )
        return reply_text
