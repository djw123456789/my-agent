import { describe, expect, it } from 'vitest'
import type { Conversation } from '../api/conversations'
import { groupConversationsByDate } from './conversationGroups'

function conversation(id: string, updatedAt: Date): Conversation {
  return {
    conversation_id: id,
    title: id,
    created_at: updatedAt.toISOString(),
    updated_at: updatedAt.toISOString(),
  }
}

describe('会话列表时间分组', () => {
  it('按今天、昨天、7 天内与更早分组并保持组内顺序', () => {
    const now = new Date(2026, 11, 18, 12, 0, 0)
    const items = [
      conversation('today_b', new Date(2026, 11, 18, 9, 0, 0)),
      conversation('today_a', new Date(2026, 11, 18, 8, 0, 0)),
      conversation('yesterday', new Date(2026, 11, 17, 23, 0, 0)),
      conversation('week', new Date(2026, 11, 13, 10, 0, 0)),
      conversation('older', new Date(2026, 11, 10, 10, 0, 0)),
    ]

    const groups = groupConversationsByDate(items, now)

    expect(groups.map((group) => group.label)).toEqual(['今天', '昨天', '7 天内', '更早'])
    expect(groups[0].items.map((item) => item.conversation_id)).toEqual(['today_b', 'today_a'])
    expect(groups[1].items.map((item) => item.conversation_id)).toEqual(['yesterday'])
    expect(groups[2].items.map((item) => item.conversation_id)).toEqual(['week'])
    expect(groups[3].items.map((item) => item.conversation_id)).toEqual(['older'])
  })

  it('省略空分组并将非法时间归入更早', () => {
    const now = new Date(2026, 11, 18, 12, 0, 0)
    const groups = groupConversationsByDate(
      [
        {
          conversation_id: 'broken',
          title: 'broken',
          created_at: 'invalid',
          updated_at: 'invalid',
        },
      ],
      now,
    )

    expect(groups).toHaveLength(1)
    expect(groups[0].label).toBe('更早')
  })
})
