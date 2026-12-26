"""请求内工具摘要。LangGraph 子任务继承当前上下文，列表仅归本轮调用所有。"""

from contextvars import ContextVar
from dataclasses import dataclass


@dataclass(frozen=True)
class ToolSummary:
    call_id: str
    round_number: int
    name: str
    status: str
    elapsed_ms: float


tool_trace: ContextVar[list[ToolSummary] | None] = ContextVar("tool_trace", default=None)
