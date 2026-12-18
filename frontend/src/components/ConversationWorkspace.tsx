import type { Conversation } from '../api/conversations'

interface ConversationWorkspaceProps {
  conversations: Conversation[]
  selectedConversation: Conversation | null
  listStatus: 'idle' | 'loading' | 'success' | 'error'
  listError: string | null
  creating: boolean
  createError: string | null
  onSelect: (conversationId: string) => void
  onRefresh: () => void
  onRetry: () => void
  onCreate: () => void
  onLogout: () => void
}

function formatConversationTime(value: string): string {
  const date = new Date(value)
  if (Number.isNaN(date.getTime())) {
    return value
  }
  return date.toLocaleString('zh-CN', {
    month: '2-digit',
    day: '2-digit',
    hour: '2-digit',
    minute: '2-digit',
    hour12: false,
  })
}

/** 会话工作区：展示会话列表、新建与刷新入口，并保留消息区占位供下一小步接入。 */
export default function ConversationWorkspace({
  conversations,
  selectedConversation,
  listStatus,
  listError,
  creating,
  createError,
  onSelect,
  onRefresh,
  onRetry,
  onCreate,
  onLogout,
}: ConversationWorkspaceProps) {
  const listLoading = listStatus === 'loading'

  return (
    <section className="workspace" aria-label="会话工作区">
      <div className="workspace-toolbar">
        <div>
          <h2>我的会话</h2>
          <p className="workspace-hint">已通过令牌校验，令牌仅保存在当前页面内存。</p>
        </div>
        <div className="toolbar-actions">
          <button
            className="primary-button"
            type="button"
            disabled={creating || listLoading}
            onClick={onCreate}
          >
            {creating ? '创建中…' : '新建会话'}
          </button>
          <button
            className="secondary-button"
            type="button"
            disabled={listLoading}
            onClick={onRefresh}
          >
            刷新
          </button>
          <button className="ghost-button" type="button" onClick={onLogout}>
            退出令牌
          </button>
        </div>
      </div>

      {createError && (
        <p className="form-error" role="alert">
          {createError}
        </p>
      )}

      <div className="workspace-body">
        <div className="conversation-pane">
          {listLoading && conversations.length === 0 && (
            <p className="empty-state" role="status">
              正在加载会话…
            </p>
          )}

          {listStatus === 'error' && (
            <div className="form-error" role="alert">
              <p>{listError ?? '会话列表加载失败。'}</p>
              <button className="retry-button" type="button" onClick={onRetry}>
                重试
              </button>
            </div>
          )}

          {listStatus === 'success' && conversations.length === 0 && (
            <p className="empty-state">暂无会话，点击新建会话开始</p>
          )}

          {conversations.length > 0 && (
            <ul className="conversation-list" aria-label="会话列表">
              {conversations.map((conversation) => {
                const selected =
                  selectedConversation?.conversation_id === conversation.conversation_id
                return (
                  <li key={conversation.conversation_id}>
                    <button
                      className={`conversation-item${selected ? ' conversation-item--selected' : ''}`}
                      type="button"
                      aria-pressed={selected}
                      onClick={() => onSelect(conversation.conversation_id)}
                    >
                      <span className="conversation-title">{conversation.title}</span>
                      <time className="conversation-time" dateTime={conversation.updated_at}>
                        {formatConversationTime(conversation.updated_at)}
                      </time>
                    </button>
                  </li>
                )
              })}
            </ul>
          )}
        </div>

        <div className="detail-pane" aria-live="polite">
          {selectedConversation ? (
            <>
              <h3>{selectedConversation.title}</h3>
              <p className="workspace-hint">
                会话 ID：<code>{selectedConversation.conversation_id}</code>
              </p>
              <p className="detail-placeholder">发送消息与历史将在下一步接入。</p>
            </>
          ) : (
            <p className="empty-state">请选择或新建一个会话</p>
          )}
        </div>
      </div>
    </section>
  )
}
