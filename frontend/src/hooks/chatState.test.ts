import { describe, expect, it } from 'vitest'
import type { Conversation } from '../api/conversations'
import type { Message } from '../api/messages'
import {
  mergeConversationMessages,
  mergeConversationSnapshot,
  type CreatedConversationEntry,
} from './chatState'

const createdAt = '2026-12-21T00:00:00Z'

function message(messageId: string, content = messageId): Message {
  return { message_id: messageId, role: 'assistant', content, created_at: createdAt }
}

function conversation(conversationId: string): Conversation {
  return {
    conversation_id: conversationId,
    title: conversationId,
    created_at: createdAt,
    updated_at: createdAt,
  }
}

describe('mergeConversationMessages', () => {
  it('本地没有消息时直接使用服务端历史', () => {
    const fetched = [message('m1'), message('m2')]
    expect(mergeConversationMessages([], fetched)).toEqual(fetched)
  })

  it('服务端历史已包含本地消息时不重复追加', () => {
    const fetched = [message('m1'), message('m2')]
    const existing = [message('m1'), message('m2')]
    expect(mergeConversationMessages(existing, fetched)).toEqual(fetched)
  })

  it('服务端快照较旧时保留本地已确认的新消息并按顺序去重', () => {
    const fetched = [message('m1'), message('m2')]
    const existing = [message('m1'), message('m2'), message('m3'), message('m4')]
    expect(mergeConversationMessages(existing, fetched)).toEqual([
      message('m1'),
      message('m2'),
      message('m3'),
      message('m4'),
    ])
  })
})

describe('mergeConversationSnapshot', () => {
  it('没有晚于请求开始的新建会话时直接使用服务端快照', () => {
    const fetched = [conversation('conv_a'), conversation('conv_b')]
    const created: CreatedConversationEntry[] = [
      { seq: 1, conversation: conversation('conv_c') },
    ]
    expect(mergeConversationSnapshot(created, fetched, 1)).toEqual(fetched)
  })

  it('请求开始后新建且不在快照中的会话按登记顺序前置合并', () => {
    const fetched = [conversation('conv_a')]
    const created: CreatedConversationEntry[] = [
      { seq: 3, conversation: conversation('conv_c') },
      { seq: 2, conversation: conversation('conv_b') },
    ]
    expect(mergeConversationSnapshot(created, fetched, 1)).toEqual([
      conversation('conv_c'),
      conversation('conv_b'),
      conversation('conv_a'),
    ])
  })

  it('快照中已包含的新建会话不重复插入', () => {
    const fetched = [conversation('conv_c'), conversation('conv_a')]
    const created: CreatedConversationEntry[] = [
      { seq: 2, conversation: conversation('conv_c') },
    ]
    expect(mergeConversationSnapshot(created, fetched, 1)).toEqual(fetched)
  })
})
