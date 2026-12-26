"""只开放时区参数，时钟由服务端注入。"""

import json
import logging
import time
from collections.abc import Callable
from datetime import UTC, datetime
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from langchain_core.messages import ToolCall, ToolMessage
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from app.chat.tool_trace import ToolSummary, tool_trace

logger = logging.getLogger(__name__)
Clock = Callable[[], datetime]


class TimeArgs(BaseModel):
    model_config = ConfigDict(extra="forbid")
    timezone: str = Field(min_length=1, max_length=128, description="IANA 时区，如 Asia/Shanghai")


TIME_TOOL = {
    "name": "get_current_time",
    "description": "查询指定时区的当前日期和时间。回答当前时间问题时使用此工具。",
    "parameters": TimeArgs.model_json_schema(),
}


def utc_now() -> datetime:
    return datetime.now(UTC)


def get_current_time(timezone: str, clock: Clock = utc_now) -> dict[str, str]:
    """将带时区的时钟读数转换为指定地区的当地时间。"""
    zone = ZoneInfo(timezone)
    local = clock().astimezone(zone)
    return {"timezone": timezone, "time": local.isoformat(timespec="seconds")}


def execute_tool(call: ToolCall, clock: Clock, round_number: int) -> ToolMessage:
    """仅向模型返回可纠正的错误类别，日志不包含模型提供的名称和参数。"""
    started = time.perf_counter()
    known = call["name"] == TIME_TOOL["name"]
    if not known:
        result = {"error": "unknown_tool"}
    else:
        try:
            args = TimeArgs.model_validate(call["args"])
            result = get_current_time(args.timezone, clock)
        except ValidationError:
            result = {"error": "invalid_arguments"}
        except (ZoneInfoNotFoundError, ValueError, OSError):
            result = {"error": "invalid_timezone"}

    name = TIME_TOOL["name"] if known else "unknown"
    status = result.get("error", "ok")
    elapsed = (time.perf_counter() - started) * 1000
    trace = tool_trace.get()
    if trace is not None:
        trace.append(ToolSummary(call["id"] or "", round_number, name, status, elapsed))
    logger.info(
        "工具执行 tool=%s round=%d status=%s elapsed_ms=%.2f",
        name,
        round_number,
        status,
        elapsed,
    )
    return ToolMessage(
        content=json.dumps(result),
        tool_call_id=call["id"],
        status="error" if "error" in result else "success",
    )
