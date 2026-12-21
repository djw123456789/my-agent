import { BrandLogo } from './components/BrandLogo'
import { ChatPanel } from './components/ChatPanel'
import { ConversationSidebar, type HealthStatus } from './components/ConversationSidebar'
import { TokenGate } from './components/TokenGate'
import { useChatSession } from './hooks/useChatSession'
import { useHealthCheck } from './hooks/useHealthCheck'

/** 网页端根组件，组合健康检查与聊天会话 Hooks，并渲染状态页、令牌页或两栏聊天工作区。 */
export default function App() {
  const { healthState, retryHealth } = useHealthCheck()
  const session = useChatSession()

  if (session.token === null) {
    if (healthState.kind === 'loading') {
      return (
        <main className="status-page">
          <section className="status-card">
            <div className="brand brand--gate">
              <BrandLogo />
              <span>My Agent</span>
            </div>
            <h1 className="gate-title">正在检查服务状态</h1>
            <p className="status-line" role="status">
              正在检查服务状态…
            </p>
          </section>
        </main>
      )
    }
    if (healthState.kind === 'error') {
      return (
        <main className="status-page">
          <section className="status-card">
            <div className="brand brand--gate">
              <BrandLogo />
              <span>My Agent</span>
            </div>
            <h1 className="gate-title">无法连接服务</h1>
            <div className="status-error" role="alert">
              <p>{healthState.message}</p>
              <button type="button" className="primary-button" onClick={retryHealth}>
                重试
              </button>
            </div>
          </section>
        </main>
      )
    }
    return (
      <TokenGate
        submitting={session.submittingToken}
        error={session.tokenError}
        onSubmit={session.handleTokenSubmit}
      />
    )
  }

  const healthStatus: HealthStatus =
    healthState.kind === 'loading'
      ? 'loading'
      : healthState.kind === 'success'
        ? 'success'
        : 'error'
  const healthVersion = healthState.kind === 'success' ? healthState.health.version : null
  const healthError = healthState.kind === 'error' ? healthState.message : null

  return (
    <div className="app-shell">
      <ConversationSidebar
        conversations={session.conversations}
        selectedConversationId={session.selectedConversationId}
        listLoading={session.listLoading}
        listError={session.listError}
        creating={session.creating}
        healthStatus={healthStatus}
        healthVersion={healthVersion}
        healthError={healthError}
        onNewConversation={session.handleCreate}
        onSelectConversation={session.handleSelectConversation}
        onRefresh={session.handleRefresh}
        onCheckHealth={retryHealth}
        onLogout={session.handleLogout}
      />
      <ChatPanel
        conversation={session.selectedConversation}
        messages={session.messages}
        historyStatus={session.historyStatus}
        historyError={session.historyError}
        pending={session.pending}
        draft={session.draft}
        creating={session.creating}
        createError={session.createError}
        onDraftChange={session.handleDraftChange}
        onSubmitDraft={session.handleSubmitDraft}
        onRetrySend={session.handleRetrySend}
        onEditFailedSend={session.handleEditFailedSend}
        onDiscardFailedSend={session.handleDiscardFailedSend}
        onRetryHistory={session.handleRetryHistory}
      />
    </div>
  )
}
