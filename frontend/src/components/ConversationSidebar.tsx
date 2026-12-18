import type { Conversation } from '../api/conversations'
import { groupConversationsByDate } from './conversationGroups'

export type HealthStatus = 'loading' | 'success' | 'error'

interface ConversationSidebarProps {
  conversations: Conversation[]
  selectedConversationId: string | null
  listLoading: boolean
  listError: string | null
  creating: boolean
  healthStatus: HealthStatus
  healthVersion: string | null
  healthError: string | null
  onNewConversation: () => void
  onSelectConversation: (conversationId: string) => void
  onRefresh: () => void
  onCheckHealth: () => void
  onLogout: () => void
}

export function ConversationSidebar({
  conversations,
  selectedConversationId,
  listLoading,
  listError,
  creating,
  healthStatus,
  healthVersion,
  healthError,
  onNewConversation,
  onSelectConversation,
  onRefresh,
  onCheckHealth,
  onLogout,
}: ConversationSidebarProps) {
  const groups = groupConversationsByDate(conversations)

  return (
    <aside className="sidebar" aria-label="会话栏">
      <div className="sidebar-top">
        <div className="brand">
          <span className="brand-logo" aria-hidden="true">
            M
          </span>
          <span>My Agent</span>
        </div>
        <button
          type="button"
          className="icon-button"
          aria-label="刷新会话"
          title="刷新会话"
          disabled={listLoading}
          onClick={onRefresh}
        >
          <svg viewBox="0 0 24 24" width="18" height="18" aria-hidden="true">
            <path
              d="M20 11a8 8 0 1 0-2.34 5.66M20 4v7h-7"
              fill="none"
              stroke="currentColor"
              strokeWidth="1.8"
              strokeLinecap="round"
              strokeLinejoin="round"
            />
          </svg>
        </button>
      </div>

      <button
        type="button"
        className="new-chat-button"
        disabled={creating}
        onClick={onNewConversation}
      >
        <span className="new-chat-icon" aria-hidden="true">
          +
        </span>
        {creating ? '创建中…' : '开启新对话'}
      </button>

      <div className="conversation-groups">
        {listError && (
          <div className="sidebar-error" role="alert">
            <span>{listError}</span>
            <button type="button" className="retry-button" onClick={onRefresh}>
              重试
            </button>
          </div>
        )}
        {listLoading && conversations.length === 0 && (
          <p className="sidebar-empty">正在加载会话…</p>
        )}
        {!listLoading && !listError && conversations.length === 0 && (
          <p className="sidebar-empty">暂无会话，点击“开启新对话”开始</p>
        )}
        {groups.map((group) => (
          <section key={group.label} className="conversation-group" aria-label={group.label}>
            <h2 className="group-title">{group.label}</h2>
            <ul className="conversation-list">
              {group.items.map((conversation) => {
                const selected = conversation.conversation_id === selectedConversationId
                return (
                  <li key={conversation.conversation_id}>
                    <button
                      type="button"
                      className={`conversation-item${selected ? ' conversation-item--selected' : ''}`}
                      aria-pressed={selected}
                      title={conversation.title}
                      onClick={() => onSelectConversation(conversation.conversation_id)}
                    >
                      {conversation.title}
                    </button>
                  </li>
                )
              })}
            </ul>
          </section>
        ))}
      </div>

      <footer className="sidebar-footer">
        <button
          type="button"
          className={`health-indicator health-indicator--${healthStatus}`}
          title={
            healthStatus === 'error'
              ? (healthError ?? '服务异常')
              : '点击重新检查健康状态'
          }
          disabled={healthStatus === 'loading'}
          onClick={onCheckHealth}
        >
          <span className="status-dot" aria-hidden="true" />
          {healthStatus === 'loading' && '检查服务中…'}
          {healthStatus === 'success' && `服务正常 v${healthVersion ?? ''}`}
          {healthStatus === 'error' && '服务异常，点击重试'}
        </button>
        {healthStatus === 'error' && healthError && (
          <p className="health-detail">{healthError}</p>
        )}
        <button type="button" className="logout-button" onClick={onLogout}>
          退出令牌
        </button>
        <p className="sidebar-note">令牌仅保存在本页内存</p>
      </footer>
    </aside>
  )
}
