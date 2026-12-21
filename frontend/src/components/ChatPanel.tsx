import type { Conversation } from '../api/conversations'
import type { Message } from '../api/messages'
import { BrandLogo } from './BrandLogo'
import { MessageComposer } from './MessageComposer'
import { MessageList, type PendingSend } from './MessageList'

export type HistoryStatus = 'idle' | 'loading' | 'success' | 'error'

interface ChatPanelProps {
  conversation: Conversation | null
  messages: Message[]
  historyStatus: HistoryStatus
  historyError: string | null
  pending: PendingSend | null
  draft: string
  creating: boolean
  createError: string | null
  onDraftChange: (value: string) => void
  onSubmitDraft: () => void
  onRetrySend: () => void
  onEditFailedSend: () => void
  onDiscardFailedSend: () => void
  onRetryHistory: () => void
}

/** 渲染右侧聊天主面板，协调历史加载态、空态、消息流与底部输入区。 */
export function ChatPanel({
  conversation,
  messages,
  historyStatus,
  historyError,
  pending,
  draft,
  creating,
  createError,
  onDraftChange,
  onSubmitDraft,
  onRetrySend,
  onEditFailedSend,
  onDiscardFailedSend,
  onRetryHistory,
}: ChatPanelProps) {
  const composerDisabled = creating || pending !== null
  const composer = (
    <div className="composer-wrap">
      {createError && (
        <p className="chat-error" role="alert">
          {createError}
        </p>
      )}
      {pending?.status === 'error' && (
        <p className="composer-note">
          上一条消息发送失败，可点击“重试发送”、“重新编辑”或“放弃”。
        </p>
      )}
      <MessageComposer
        value={draft}
        disabled={composerDisabled}
        onChange={onDraftChange}
        onSubmit={onSubmitDraft}
      />
    </div>
  )

  const loadingHistory =
    conversation !== null && (historyStatus === 'loading' || historyStatus === 'idle')
  const historyFailed = conversation !== null && historyStatus === 'error'
  const showEmptyState = !loadingHistory && !historyFailed && messages.length === 0 && pending === null

  return (
    <main className="chat-main" aria-label="聊天区">
      <header className="chat-header">
        <h1 className="chat-title">{conversation ? conversation.title : '新对话'}</h1>
      </header>

      {loadingHistory && (
        <div className="chat-state" role="status">
          <p>正在加载消息…</p>
        </div>
      )}

      {historyFailed && (
        <div className="chat-state" role="alert">
          <p className="chat-state-title">消息历史加载失败</p>
          <p className="chat-state-detail">{historyError}</p>
          <button type="button" className="retry-button" onClick={onRetryHistory}>
            重试
          </button>
        </div>
      )}

      {!loadingHistory && !historyFailed && (
        <div className={`chat-content${showEmptyState ? ' chat-content--empty' : ''}`}>
          {showEmptyState ? (
            <div className="empty-inner">
              <div className="greeting">
                <BrandLogo variant="hero" />
                <h2>你好，有什么我能帮你的吗？</h2>
              </div>
              <p className="chat-empty-hint">输入消息开始与 My Agent 对话</p>
            </div>
          ) : (
            <MessageList
              messages={messages}
              pending={pending}
              onRetrySend={onRetrySend}
              onEditFailedSend={onEditFailedSend}
              onDiscardFailedSend={onDiscardFailedSend}
            />
          )}
          {composer}
        </div>
      )}
    </main>
  )
}
