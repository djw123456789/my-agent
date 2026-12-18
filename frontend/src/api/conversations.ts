import { apiRequest } from './http'

export interface Conversation {
  conversation_id: string
  title: string
  created_at: string
  updated_at: string
}

function isNonEmptyString(value: unknown): value is string {
  return typeof value === 'string' && value.trim().length > 0
}

function isConversation(value: unknown): value is Conversation {
  if (typeof value !== 'object' || value === null) {
    return false
  }
  const record = value as Record<string, unknown>
  return (
    isNonEmptyString(record.conversation_id) &&
    isNonEmptyString(record.title) &&
    isNonEmptyString(record.created_at) &&
    isNonEmptyString(record.updated_at)
  )
}

/** 获取按最近活动排序的会话列表，并在渲染前校验响应字段。 */
export async function listConversations(
  token: string,
  signal?: AbortSignal,
): Promise<Conversation[]> {
  const payload = await apiRequest('/api/conversations', {
    method: 'GET',
    token,
    signal,
  })

  if (typeof payload !== 'object' || payload === null) {
    throw new Error('服务端响应格式不符合会话列表接口约定。')
  }
  const items = (payload as Record<string, unknown>).items
  if (!Array.isArray(items) || !items.every(isConversation)) {
    throw new Error('服务端响应格式不符合会话列表接口约定。')
  }
  return items
}

/** 创建默认标题的新会话，并在渲染前校验响应字段。 */
export async function createConversation(
  token: string,
  signal?: AbortSignal,
): Promise<Conversation> {
  const payload = await apiRequest('/api/conversations', {
    method: 'POST',
    token,
    signal,
  })

  if (!isConversation(payload)) {
    throw new Error('服务端响应格式不符合创建会话接口约定。')
  }
  return payload
}
