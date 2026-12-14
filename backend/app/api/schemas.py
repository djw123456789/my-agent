"""HTTP 接口的请求与响应数据契约（用于数据校验与生成 OpenAPI 文档）。"""

from __future__ import annotations

from pydantic import BaseModel, Field


class HealthOut(BaseModel):
    """健康检查接口响应模型。"""

    status: str = Field(description="服务进程状态，正常时为 ok")
    version: str = Field(description="当前服务版本号")
