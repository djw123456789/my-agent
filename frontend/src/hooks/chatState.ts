import type { Conversation } from '../api/conversations'
import type { Message } from '../api/messages'

export type ListStatus = 'idle' | 'loading' | 'success' | 'error'

/** 仅保存字符串令牌的可变引用，供异步回调按发起时令牌过滤过期结果。 */
export interface TokenRef {
  current: string | null
}

export interface HistoryEntry {
  status: 'idle' | 'loading' | 'success' | 'error'
  error: string | null
}

/** 记录从失败态退回编辑时的原始消息文本与幂等 ID，用于判断重发时是否复用 ID。 */
export interface RetrySeed {
  clientMessageId: string
  text: string
}

/** 记录本页已创建会话的递增序号，用于防止在此之前发出的旧列表快照覆盖新会话。 */
export interface CreatedConversationEntry {
  seq: number
  conversation: Conversation
}

/** 尚未创建会话时的草稿键，保证空白新会话与具体会话的草稿隔离。 */
export const NEW_CONVERSATION_DRAFT_KEY = '__new__'

/**
 * 合并服务端返回的消息历史与本地已确认的新消息。
 *
 * 当较早发起的历史拉取晚于新消息发送响应返回时，以服务端历史顺序为前缀，
 * 追加尚未包含在该快照中的本地已确认消息并按 `message_id` 去重。
 */
export function mergeConversationMessages(existing: Message[], fetched: Message[]): Message[] {
  if (existing.length === 0) {
    return fetched
  }
  const fetchedIds = new Set(fetched.map((item) => item.message_id))
  const localNewer = existing.filter((item) => !fetchedIds.has(item.message_id))
  return localNewer.length > 0 ? [...fetched, ...localNewer] : fetched
}

/** 将服务端列表快照与该请求发起后本地新建的会话合并，防止迟到的旧列表覆盖新会话。 */
export function mergeConversationSnapshot(
  createdEntries: CreatedConversationEntry[],
  fetched: Conversation[],
  fetchStartCreateSeq: number,
): Conversation[] {
  const fetchedIds = new Set(fetched.map((item) => item.conversation_id))
  const newerCreated = createdEntries
    .filter(
      (entry) =>
        entry.seq > fetchStartCreateSeq &&
        !fetchedIds.has(entry.conversation.conversation_id),
    )
    .map((entry) => entry.conversation)
  return newerCreated.length > 0 ? [...newerCreated, ...fetched] : fetched
}
