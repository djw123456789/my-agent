import type { Conversation } from '../api/conversations'

export interface ConversationGroup {
  label: string
  items: Conversation[]
}

const GROUP_LABELS = ['今天', '昨天', '7 天内', '更早'] as const
const DAY_MS = 24 * 60 * 60 * 1000

/** 按最近活动时间将会话列表分为今天、昨天、7 天内与更早，并保持组内原有顺序。 */
export function groupConversationsByDate(
  conversations: Conversation[],
  now: Date = new Date(),
): ConversationGroup[] {
  const startOfToday = new Date(now.getFullYear(), now.getMonth(), now.getDate()).getTime()
  const buckets = new Map<string, Conversation[]>(
    GROUP_LABELS.map((label) => [label, []]),
  )

  for (const conversation of conversations) {
    const updatedAt = new Date(conversation.updated_at).getTime()
    let label: (typeof GROUP_LABELS)[number] = '更早'
    if (Number.isNaN(updatedAt)) {
      label = '更早'
    } else if (updatedAt >= startOfToday) {
      label = '今天'
    } else if (updatedAt >= startOfToday - DAY_MS) {
      label = '昨天'
    } else if (updatedAt >= startOfToday - 7 * DAY_MS) {
      label = '7 天内'
    }
    buckets.get(label)?.push(conversation)
  }

  return GROUP_LABELS.map((label) => ({ label, items: buckets.get(label) ?? [] })).filter(
    (group) => group.items.length > 0,
  )
}
