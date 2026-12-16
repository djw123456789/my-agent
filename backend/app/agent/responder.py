"""回复生成器抽象协议与 M1 固定回复实现。

对话服务仅依赖 ``Responder`` 协议：M1 用 ``FixedResponder`` 打通端到端接口与状态流转，
M2 接入真实大模型、M3 切换为 LangGraph 状态图时只需注入对应实现类。
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Sequence
from typing import Protocol

from app.chat.models import Message

logger = logging.getLogger(__name__)


class Responder(Protocol):
    """根据会话已完成历史与本轮用户输入生成助手回复的统一协议。"""

    async def reply(self, history: Sequence[Message], user_text: str) -> str:
        """生成本轮助手回复文本。

        :param history: 当前会话此前已完成轮次的消息序列（按时间顺序）。
        :param user_text: 本轮用户输入文本。
        :return: 助手完整回复文本。
        """
        ...


class FixedResponder:
    """M1 阶段使用的固定回复生成器：不访问外部模型，按轮次序号构造确定性回复。

    :param delay_seconds: 可选的模拟处理耗时（秒），用于本地联调等待态与超时行为。
    """

    def __init__(self, delay_seconds: float = 0.0) -> None:
        """初始化固定回复生成器与模拟延迟参数。"""
        self._delay_seconds = delay_seconds

    async def reply(self, history: Sequence[Message], user_text: str) -> str:
        """按需等待模拟延迟后返回带轮次序号的固定格式回复（日志不打印消息原文）。"""
        turn_number = len(history) // 2 + 1
        logger.info(
            "固定回复生成开始 turn_number=%d history_count=%d input_chars=%d delay_s=%.2f",
            turn_number,
            len(history),
            len(user_text),
            self._delay_seconds,
        )
        if self._delay_seconds > 0:
            await asyncio.sleep(self._delay_seconds)

        reply_text = f"【固定回复】已收到你的第 {turn_number} 条消息：{user_text}"
        logger.info(
            "固定回复生成完成 turn_number=%d reply_chars=%d",
            turn_number,
            len(reply_text),
        )
        return reply_text
