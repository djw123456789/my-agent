"""短生命周期的工具循环。图可共享，每次请求独立传入消息和轮数。"""

import logging
from collections.abc import Awaitable, Callable
from typing import TypedDict

from langchain_core.messages import AIMessage, BaseMessage
from langgraph.graph import END, START, StateGraph

from app.agent.time_tool import Clock, execute_tool
from app.errors import ReplyFailedError

logger = logging.getLogger(__name__)
MAX_TOOL_ROUNDS = 2
MAX_CALLS_PER_ROUND = 4


class GraphState(TypedDict):
    messages: list[BaseMessage]
    rounds: int


def build_graph(invoke: Callable[[list[BaseMessage]], Awaitable[BaseMessage]], clock: Clock):
    async def model(state: GraphState) -> dict:
        response = await invoke(state["messages"])
        if isinstance(response, AIMessage):
            # 在执行前拒绝整批，避免部分执行后缺少对应的工具结果。
            count = len(response.tool_calls)
            if count > MAX_CALLS_PER_ROUND:
                logger.warning(
                    "单轮工具调用超限 error_category=tool_batch_limit count=%d limit=%d",
                    count,
                    MAX_CALLS_PER_ROUND,
                )
                raise ReplyFailedError()
            ids = [call["id"] for call in response.tool_calls]
            if (
                response.invalid_tool_calls
                or any(not value or not value.strip() for value in ids)
                or len(set(ids)) != len(ids)
            ):
                logger.warning("工具调用格式异常 error_category=invalid_tool_call")
                raise ReplyFailedError()
        return {"messages": [*state["messages"], response]}

    def route(state: GraphState) -> str:
        last = state["messages"][-1]
        if not isinstance(last, AIMessage) or not last.tool_calls:
            return END
        if state["rounds"] >= MAX_TOOL_ROUNDS:
            logger.warning("工具调用超限 error_category=tool_limit rounds=%d", state["rounds"])
            raise ReplyFailedError()
        return "tools"

    async def tools(state: GraphState) -> GraphState:
        messages = state["messages"]
        last = messages[-1]
        assert isinstance(last, AIMessage)
        number = state["rounds"] + 1
        results = [execute_tool(call, clock, number) for call in last.tool_calls]
        return {"messages": [*messages, *results], "rounds": number}

    graph = StateGraph(GraphState)
    graph.add_node("model", model)
    graph.add_node("tools", tools)
    graph.add_edge(START, "model")
    graph.add_conditional_edges("model", route, ["tools", END])
    graph.add_edge("tools", "model")
    return graph.compile()
