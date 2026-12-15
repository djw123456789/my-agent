"""HTTP 接口的请求与响应数据契约（用于数据校验与生成 OpenAPI 文档）。"""

from __future__ import annotations

from pydantic import BaseModel, Field


class HealthOut(BaseModel):
    """健康检查接口响应模型。"""

    status: str = Field(description="服务进程状态，正常时为 ok")
    version: str = Field(description="当前服务版本号")


class ErrorBody(BaseModel):
    """统一错误详情结构。"""

    code: str = Field(description="稳定的机器可读错误码，例如 REPLY_TIMEOUT")
    message: str = Field(description="面向用户的中文错误说明")
    request_id: str = Field(description="服务端生成的请求 ID，用于按 ID 检索日志")


class ErrorResponse(BaseModel):
    """所有非 2xx 接口响应统一采用的错误包裹模型。"""

    error: ErrorBody = Field(description="错误详情对象")
