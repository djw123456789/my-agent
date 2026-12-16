"""HTTP 路由定义：健康检查、会话管理与消息收发接口。"""

from __future__ import annotations

import logging
from typing import Annotated, Any

from fastapi import APIRouter, Body, Depends, status

from app import __version__
from app.api.deps import get_chat_service, get_request_id, require_access_token
from app.api.schemas import (
    ConversationListOut,
    ConversationOut,
    CreateConversationRequest,
    ErrorResponse,
    HealthOut,
    MessageListOut,
    MessageOut,
    SendMessageRequest,
    SendMessageResponse,
)
from app.chat.service import ChatService

logger = logging.getLogger(__name__)

# 所有 /api 业务接口共享的错误响应契约声明
COMMON_API_RESPONSES: dict[int | str, dict[str, Any]] = {
    401: {"model": ErrorResponse, "description": "访问令牌缺失或无效"},
    422: {"model": ErrorResponse, "description": "请求参数或输入内容不合法"},
}


def create_api_router() -> APIRouter:
    """创建挂载于 ``/api`` 前缀下并统一启用个人访问令牌鉴权的业务路由器。"""
    return APIRouter(
        prefix="/api",
        dependencies=[Depends(require_access_token)],
        responses=COMMON_API_RESPONSES,
    )


api_router = create_api_router()
health_router = APIRouter()


@health_router.get("/health", response_model=HealthOut, tags=["system"])
async def health() -> HealthOut:
    """进程健康检查接口：确认应用进程能够正常响应 HTTP 请求（无需访问令牌）。"""
    logger.debug("健康检查通过 version=%s", __version__)
    return HealthOut(status="ok", version=__version__)


@api_router.post(
    "/conversations",
    response_model=ConversationOut,
    status_code=status.HTTP_201_CREATED,
    tags=["conversations"],
)
async def create_conversation(
    body: Annotated[CreateConversationRequest | None, Body()] = None,
    service: ChatService = Depends(get_chat_service),
) -> ConversationOut:
    """创建新会话；请求体可选，省略时使用默认标题。"""
    conversation = service.create_conversation(body.title if body is not None else None)
    return ConversationOut.from_domain(conversation)


@api_router.get(
    "/conversations",
    response_model=ConversationListOut,
    tags=["conversations"],
)
async def list_conversations(
    service: ChatService = Depends(get_chat_service),
) -> ConversationListOut:
    """按最近活动时间倒序返回会话列表。"""
    items = [ConversationOut.from_domain(conv) for conv in service.list_conversations()]
    logger.info("返回会话列表 count=%d", len(items))
    return ConversationListOut(items=items)


@api_router.get(
    "/conversations/{conversation_id}/messages",
    response_model=MessageListOut,
    responses={404: {"model": ErrorResponse, "description": "会话不存在"}},
    tags=["messages"],
)
async def list_messages(
    conversation_id: str,
    service: ChatService = Depends(get_chat_service),
) -> MessageListOut:
    """返回指定会话已完成轮次的消息历史，供页面刷新、切换及异常后核对。"""
    messages = service.list_messages(conversation_id)
    logger.info("返回会话消息历史 conversation_id=%s count=%d", conversation_id, len(messages))
    return MessageListOut(
        conversation_id=conversation_id,
        items=[MessageOut.from_domain(msg) for msg in messages],
    )


@api_router.post(
    "/conversations/{conversation_id}/messages",
    response_model=SendMessageResponse,
    responses={
        404: {"model": ErrorResponse, "description": "会话不存在"},
        409: {"model": ErrorResponse, "description": "同一消息正在处理中，或当前会话存在并发轮次"},
        502: {"model": ErrorResponse, "description": "助手生成回复失败"},
        504: {"model": ErrorResponse, "description": "助手生成回复超时"},
    },
    tags=["messages"],
)
async def send_message(
    conversation_id: str,
    body: SendMessageRequest,
    service: ChatService = Depends(get_chat_service),
    request_id: str = Depends(get_request_id),
) -> SendMessageResponse:
    """向指定会话发送一条用户消息并同步返回助手完整回复。"""
    result = await service.send_message(
        conversation_id=conversation_id,
        client_message_id=body.client_message_id,
        text=body.text,
        request_id=request_id,
    )
    return SendMessageResponse(
        request_id=result.turn.request_id,
        conversation_id=conversation_id,
        client_message_id=body.client_message_id,
        replayed=result.replayed,
        user_message=MessageOut.from_domain(result.user_message),
        reply=MessageOut.from_domain(result.reply_message),
    )
