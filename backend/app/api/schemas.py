"""HTTP 接口的请求与响应数据契约（用于参数校验与自动生成 OpenAPI 文档）。"""

from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field

from app.chat.models import Conversation, Message, Role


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


class CreateConversationRequest(BaseModel):
    """创建会话请求模型（整个请求体可省略）。"""

    model_config = ConfigDict(extra="forbid")

    title: str | None = Field(
        default=None,
        max_length=100,
        description="可选会话标题；省略或空白时首轮回复后自动取首条消息摘要",
    )


class ConversationOut(BaseModel):
    """对外返回的会话元数据契约。"""

    conversation_id: str = Field(description="会话唯一标识")
    title: str = Field(description="会话标题")
    created_at: datetime = Field(description="创建时间（UTC）")
    updated_at: datetime = Field(description="最近活动时间（UTC）")

    @classmethod
    def from_domain(cls, conversation: Conversation) -> ConversationOut:
        """将领域层 ``Conversation`` 实体转换为接口响应模型。"""
        return cls(
            conversation_id=conversation.id,
            title=conversation.title,
            created_at=conversation.created_at,
            updated_at=conversation.updated_at,
        )


class ConversationListOut(BaseModel):
    """按最近活动倒序排列的会话列表响应模型。"""

    items: list[ConversationOut] = Field(description="会话列表")


class MessageOut(BaseModel):
    """对外返回的用户可读消息契约。"""

    message_id: str = Field(description="消息唯一标识")
    role: Role = Field(description="消息角色：user 或 assistant")
    content: str = Field(description="消息文本内容")
    created_at: datetime = Field(description="消息创建时间（UTC）")

    @classmethod
    def from_domain(cls, message: Message) -> MessageOut:
        """将领域层 ``Message`` 实体转换为接口响应模型。"""
        return cls(
            message_id=message.id,
            role=message.role,
            content=message.content,
            created_at=message.created_at,
        )


class MessageListOut(BaseModel):
    """指定会话的消息历史响应模型。"""

    conversation_id: str = Field(description="所属会话标识")
    items: list[MessageOut] = Field(description="按序号排列的已完成轮次消息列表")


class SendMessageRequest(BaseModel):
    """发送消息请求模型。

    ``client_message_id`` 由客户端在首次发送前生成，超时或失败后重试同一条消息时须原样复用。
    """

    model_config = ConfigDict(extra="forbid")

    client_message_id: str = Field(
        min_length=1,
        max_length=64,
        pattern=r"^[A-Za-z0-9_-]+$",
        description="客户端生成的幂等消息标识",
    )
    text: str = Field(description="用户输入的消息文本；非空与最大字符数由对话服务按运行配置校验")


class SendMessageResponse(BaseModel):
    """发送消息成功后的同步响应模型。"""

    request_id: str = Field(description="生成该回复的服务端请求 ID；幂等重放时为原执行请求 ID")
    conversation_id: str = Field(description="会话唯一标识")
    client_message_id: str = Field(description="回显客户端消息标识")
    replayed: bool = Field(description="是否为已完成重复请求的幂等重放")
    user_message: MessageOut = Field(description="已入库的用户消息")
    reply: MessageOut = Field(description="已入库的助手完整回复")
