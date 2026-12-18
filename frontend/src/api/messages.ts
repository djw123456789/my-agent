import { apiRequest } from './http'

export type MessageRole = 'user' | 'assistant'

export interface Message {
  message_id: string
  role: MessageRole
  content: string
  created_at: string
}

export interface SendMessageInput {
  clientMessageId: string
  text: string
}

export interface SendMessageResponse {
  request_id: string
  conversation_id: string
  client_message_id: string
  replayed: boolean
  user_message: Message
  reply: Message
}

function isNonEmptyString(value: unknown): value is string {
  return typeof value === 'string' && value.trim().length > 0
}

function isMessage(value: unknown): value is Message {
  if (typeof value !== 'object' || value === null) {
    return false
  }
  const record = value as Record<string, unknown>
  return (
    isNonEmptyString(record.message_id) &&
    (record.role === 'user' || record.role === 'assistant') &&
    isNonEmptyString(record.content) &&
    isNonEmptyString(record.created_at)
  )
}

function isSendMessageResponse(value: unknown): value is SendMessageResponse {
  if (typeof value !== 'object' || value === null) {
    return false
  }
  const record = value as Record<string, unknown>
  return (
    isNonEmptyString(record.request_id) &&
    isNonEmptyString(record.conversation_id) &&
    isNonEmptyString(record.client_message_id) &&
    typeof record.replayed === 'boolean' &&
    isMessage(record.user_message) &&
    record.user_message.role === 'user' &&
    isMessage(record.reply) &&
    record.reply.role === 'assistant'
  )
}

/** 获取指定会话已完成轮次的消息历史。 */
export async function listMessages(
  conversationId: string,
  token: string,
  signal?: AbortSignal,
): Promise<Message[]> {
  const payload = await apiRequest(
    `/api/conversations/${encodeURIComponent(conversationId)}/messages`,
    { method: 'GET', token, signal },
  )
  if (typeof payload !== 'object' || payload === null) {
    throw new Error('服务端响应格式不符合消息列表接口约定。')
  }
  const items = (payload as Record<string, unknown>).items
  if (!Array.isArray(items) || !items.every(isMessage)) {
    throw new Error('服务端响应格式不符合消息列表接口约定。')
  }
  return items
}

/** 向指定会话发送一条用户消息并同步接收完整回复；重试时须复用同一个 clientMessageId。 */
export async function sendMessage(
  conversationId: string,
  input: SendMessageInput,
  token: string,
  signal?: AbortSignal,
): Promise<SendMessageResponse> {
  const payload = await apiRequest(
    `/api/conversations/${encodeURIComponent(conversationId)}/messages`,
    {
      method: 'POST',
      token,
      signal,
      body: {
        client_message_id: input.clientMessageId,
        text: input.text,
      },
    },
  )
  if (!isSendMessageResponse(payload)) {
    throw new Error('服务端响应格式不符合发送消息接口约定。')
  }
  return payload
}

/** 生成满足后端幂等约束的客户端消息 ID，用于首次发送与失败重试。 */
export function newClientMessageId(): string {
  const bytes = new Uint8Array(16)
  crypto.getRandomValues(bytes)
  const hex = Array.from(bytes, (byte) => byte.toString(16).padStart(2, '0')).join('')
  return `web_${hex}`
}
