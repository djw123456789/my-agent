import { useEffect, useRef, useState } from 'react'
import { createConversation, listConversations, type Conversation } from './api/conversations'
import { fetchHealth, type HealthResponse } from './api/health'
import { ApiError, formatApiError } from './api/http'
import { listMessages, newClientMessageId, sendMessage, type Message } from './api/messages'
import { ChatPanel, type HistoryStatus } from './components/ChatPanel'
import { ConversationSidebar, type HealthStatus } from './components/ConversationSidebar'
import type { PendingSend } from './components/MessageList'
import { TokenGate } from './components/TokenGate'

type HealthState =
  | { kind: 'loading' }
  | { kind: 'success'; health: HealthResponse }
  | { kind: 'error'; message: string }

type ListStatus = 'idle' | 'loading' | 'success' | 'error'

interface HistoryEntry {
  status: HistoryStatus
  error: string | null
}

export default function App() {
  const [healthState, setHealthState] = useState<HealthState>({ kind: 'loading' })
  const [healthAttempt, setHealthAttempt] = useState(0)

  const [token, setToken] = useState<string | null>(null)
  const tokenRef = useRef<string | null>(null)
  const [tokenError, setTokenError] = useState<string | null>(null)
  const [submittingToken, setSubmittingToken] = useState(false)

  const [conversations, setConversations] = useState<Conversation[]>([])
  const [selectedId, setSelectedId] = useState<string | null>(null)
  const selectedIdRef = useRef<string | null>(null)
  const [listStatus, setListStatus] = useState<ListStatus>('idle')
  const [listError, setListError] = useState<string | null>(null)
  const [creating, setCreating] = useState(false)
  const [createError, setCreateError] = useState<string | null>(null)
  const [draft, setDraft] = useState('')

  const [messagesByConversation, setMessagesByConversation] = useState<Record<string, Message[]>>({})
  const [historyStates, setHistoryStates] = useState<Record<string, HistoryEntry>>({})
  const [sendStates, setSendStates] = useState<Record<string, PendingSend>>({})

  const listControllerRef = useRef<AbortController | null>(null)
  const historyControllersRef = useRef<Record<string, AbortController>>({})
  const sendControllersRef = useRef<Record<string, AbortController>>({})

  useEffect(() => {
    const controller = new AbortController()
    fetchHealth(controller.signal)
      .then((health) => {
        if (!controller.signal.aborted) {
          setHealthState({ kind: 'success', health })
        }
      })
      .catch((error: unknown) => {
        if (controller.signal.aborted) {
          return
        }
        setHealthState({
          kind: 'error',
          message: formatApiError(error, '健康检查失败，请稍后重试。'),
        })
      })
    return () => controller.abort()
  }, [healthAttempt])

  useEffect(() => {
    return () => {
      listControllerRef.current?.abort()
      Object.values(historyControllersRef.current).forEach((controller) => controller.abort())
      Object.values(sendControllersRef.current).forEach((controller) => controller.abort())
    }
  }, [])

  const handleHealthRetry = () => {
    setHealthState({ kind: 'loading' })
    setHealthAttempt((attempt) => attempt + 1)
  }

  const resetSessionState = () => {
    listControllerRef.current?.abort()
    listControllerRef.current = null
    Object.values(historyControllersRef.current).forEach((controller) => controller.abort())
    historyControllersRef.current = {}
    Object.values(sendControllersRef.current).forEach((controller) => controller.abort())
    sendControllersRef.current = {}

    tokenRef.current = null
    selectedIdRef.current = null
    setToken(null)
    setConversations([])
    setSelectedId(null)
    setListStatus('idle')
    setListError(null)
    setCreating(false)
    setCreateError(null)
    setDraft('')
    setMessagesByConversation({})
    setHistoryStates({})
    setSendStates({})
  }

  const handleUnauthorized = (error: ApiError) => {
    resetSessionState()
    setTokenError(`登录状态已失效：${formatApiError(error)}。请重新输入令牌。`)
  }

  const loadHistory = async (conversationId: string, tokenValue: string) => {
    if (tokenRef.current !== tokenValue) {
      return
    }
    historyControllersRef.current[conversationId]?.abort()
    const controller = new AbortController()
    historyControllersRef.current[conversationId] = controller
    setHistoryStates((prev) => ({
      ...prev,
      [conversationId]: { status: 'loading', error: null },
    }))

    try {
      const items = await listMessages(conversationId, tokenValue, controller.signal)
      if (controller.signal.aborted || tokenRef.current !== tokenValue) {
        return
      }
      setMessagesByConversation((prev) => ({ ...prev, [conversationId]: items }))
      setHistoryStates((prev) => ({
        ...prev,
        [conversationId]: { status: 'success', error: null },
      }))
    } catch (error) {
      if (controller.signal.aborted || tokenRef.current !== tokenValue) {
        return
      }
      if (error instanceof ApiError && error.status === 401) {
        handleUnauthorized(error)
        return
      }
      setHistoryStates((prev) => ({
        ...prev,
        [conversationId]: {
          status: 'error',
          error: formatApiError(error, '消息历史加载失败，请稍后重试。'),
        },
      }))
    } finally {
      if (historyControllersRef.current[conversationId] === controller) {
        delete historyControllersRef.current[conversationId]
      }
    }
  }

  const syncConversations = async (tokenValue: string) => {
    if (tokenRef.current !== tokenValue) {
      return
    }
    try {
      const items = await listConversations(tokenValue)
      if (tokenRef.current !== tokenValue) {
        return
      }
      setConversations(items)
      setListStatus('success')
      setListError(null)
    } catch (error) {
      if (tokenRef.current !== tokenValue) {
        return
      }
      if (error instanceof ApiError && error.status === 401) {
        handleUnauthorized(error)
      }
    }
  }

  const submitMessage = async (
    conversationId: string,
    text: string,
    clientMessageId: string,
    tokenValue: string,
  ) => {
    if (tokenRef.current !== tokenValue) {
      return
    }
    sendControllersRef.current[conversationId]?.abort()
    const controller = new AbortController()
    sendControllersRef.current[conversationId] = controller
    setSendStates((prev) => ({
      ...prev,
      [conversationId]: { status: 'sending', clientMessageId, text },
    }))

    try {
      const result = await sendMessage(
        conversationId,
        { clientMessageId, text },
        tokenValue,
        controller.signal,
      )
      if (controller.signal.aborted || tokenRef.current !== tokenValue) {
        return
      }
      setSendStates((prev) => {
        if (!(conversationId in prev)) {
          return prev
        }
        const next = { ...prev }
        delete next[conversationId]
        return next
      })
      setMessagesByConversation((prev) => {
        const current = prev[conversationId] ?? []
        const existingIds = new Set(current.map((item) => item.message_id))
        const additions = [result.user_message, result.reply].filter(
          (item) => !existingIds.has(item.message_id),
        )
        return { ...prev, [conversationId]: [...current, ...additions] }
      })
      setHistoryStates((prev) => ({
        ...prev,
        [conversationId]: { status: 'success', error: null },
      }))
      void syncConversations(tokenValue)
    } catch (error) {
      if (controller.signal.aborted || tokenRef.current !== tokenValue) {
        return
      }
      if (error instanceof ApiError && error.status === 401) {
        handleUnauthorized(error)
        return
      }
      if (error instanceof ApiError && error.status === 404) {
        void syncConversations(tokenValue)
      }
      setSendStates((prev) => ({
        ...prev,
        [conversationId]: {
          status: 'error',
          clientMessageId,
          text,
          message: formatApiError(error, '发送失败，请稍后重试。'),
        },
      }))
    } finally {
      if (sendControllersRef.current[conversationId] === controller) {
        delete sendControllersRef.current[conversationId]
      }
    }
  }

  const handleTokenSubmit = async (candidate: string) => {
    if (!candidate) {
      setTokenError('请输入个人访问令牌。')
      return
    }
    setSubmittingToken(true)
    setTokenError(null)
    try {
      const items = await listConversations(candidate)
      tokenRef.current = candidate
      setToken(candidate)
      setConversations(items)
      setListStatus('success')
      setListError(null)
      setCreateError(null)
      setDraft('')
      setMessagesByConversation({})
      setHistoryStates({})
      setSendStates({})
      const firstId = items[0]?.conversation_id ?? null
      selectedIdRef.current = firstId
      setSelectedId(firstId)
      if (firstId) {
        void loadHistory(firstId, candidate)
      }
    } catch (error) {
      setTokenError(formatApiError(error, '令牌校验失败，请稍后重试。'))
    } finally {
      setSubmittingToken(false)
    }
  }

  const handleRefresh = async () => {
    const tokenValue = tokenRef.current
    if (!tokenValue) {
      return
    }
    listControllerRef.current?.abort()
    const controller = new AbortController()
    listControllerRef.current = controller
    setListStatus('loading')
    setListError(null)

    try {
      const items = await listConversations(tokenValue, controller.signal)
      if (controller.signal.aborted || tokenRef.current !== tokenValue) {
        return
      }
      setConversations(items)
      setListStatus('success')
      setListError(null)
      const current = selectedIdRef.current
      const next =
        current && items.some((item) => item.conversation_id === current)
          ? current
          : (items[0]?.conversation_id ?? null)
      if (next !== current) {
        selectedIdRef.current = next
        setSelectedId(next)
        setDraft('')
        if (next) {
          void loadHistory(next, tokenValue)
        }
      }
    } catch (error) {
      if (controller.signal.aborted || tokenRef.current !== tokenValue) {
        return
      }
      if (error instanceof ApiError && error.status === 401) {
        handleUnauthorized(error)
        return
      }
      setListStatus('error')
      setListError(formatApiError(error, '会话列表加载失败，请稍后重试。'))
    } finally {
      if (listControllerRef.current === controller) {
        listControllerRef.current = null
      }
    }
  }

  const handleSelectConversation = (conversationId: string) => {
    const tokenValue = tokenRef.current
    if (!tokenValue || conversationId === selectedIdRef.current) {
      return
    }
    selectedIdRef.current = conversationId
    setSelectedId(conversationId)
    setDraft('')
    setCreateError(null)
    void loadHistory(conversationId, tokenValue)
  }

  const handleCreate = async () => {
    const tokenValue = tokenRef.current
    if (!tokenValue || creating) {
      return
    }
    setCreating(true)
    setCreateError(null)
    try {
      const created = await createConversation(tokenValue)
      if (tokenRef.current !== tokenValue) {
        return
      }
      setConversations((prev) => [
        created,
        ...prev.filter((item) => item.conversation_id !== created.conversation_id),
      ])
      selectedIdRef.current = created.conversation_id
      setSelectedId(created.conversation_id)
      setListStatus('success')
      setListError(null)
      setMessagesByConversation((prev) => ({ ...prev, [created.conversation_id]: [] }))
      setHistoryStates((prev) => ({
        ...prev,
        [created.conversation_id]: { status: 'success', error: null },
      }))
      setDraft('')
    } catch (error) {
      if (tokenRef.current !== tokenValue) {
        return
      }
      if (error instanceof ApiError && error.status === 401) {
        handleUnauthorized(error)
        return
      }
      setCreateError(formatApiError(error, '创建会话失败，请稍后重试。'))
    } finally {
      setCreating(false)
    }
  }

  const handleSubmitDraft = () => {
    const tokenValue = tokenRef.current
    const text = draft.trim()
    if (!tokenValue || !text || creating) {
      return
    }
    const activeId = selectedIdRef.current
    if (activeId) {
      if (sendStates[activeId]) {
        return
      }
      setDraft('')
      void submitMessage(activeId, text, newClientMessageId(), tokenValue)
      return
    }

    setCreating(true)
    setCreateError(null)
    setDraft('')
    void (async () => {
      try {
        const created = await createConversation(tokenValue)
        if (tokenRef.current !== tokenValue) {
          return
        }
        setConversations((prev) => [
          created,
          ...prev.filter((item) => item.conversation_id !== created.conversation_id),
        ])
        selectedIdRef.current = created.conversation_id
        setSelectedId(created.conversation_id)
        setListStatus('success')
        setListError(null)
        setMessagesByConversation((prev) => ({ ...prev, [created.conversation_id]: [] }))
        setHistoryStates((prev) => ({
          ...prev,
          [created.conversation_id]: { status: 'success', error: null },
        }))
        void submitMessage(created.conversation_id, text, newClientMessageId(), tokenValue)
      } catch (error) {
        if (tokenRef.current !== tokenValue) {
          return
        }
        if (error instanceof ApiError && error.status === 401) {
          handleUnauthorized(error)
          return
        }
        setDraft(text)
        setCreateError(formatApiError(error, '创建会话失败，请稍后重试。'))
      } finally {
        setCreating(false)
      }
    })()
  }

  const handleRetrySend = () => {
    const tokenValue = tokenRef.current
    const conversationId = selectedIdRef.current
    if (!tokenValue || !conversationId) {
      return
    }
    const pending = sendStates[conversationId]
    if (pending?.status === 'error') {
      void submitMessage(conversationId, pending.text, pending.clientMessageId, tokenValue)
    }
  }

  const handleRetryHistory = () => {
    const tokenValue = tokenRef.current
    const conversationId = selectedIdRef.current
    if (tokenValue && conversationId) {
      void loadHistory(conversationId, tokenValue)
    }
  }

  const handleLogout = () => {
    resetSessionState()
    setTokenError(null)
  }

  if (token === null) {
    if (healthState.kind === 'loading') {
      return (
        <main className="status-page">
          <section className="status-card">
            <div className="brand brand--gate">
              <span className="brand-logo" aria-hidden="true">
                M
              </span>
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
              <span className="brand-logo" aria-hidden="true">
                M
              </span>
              <span>My Agent</span>
            </div>
            <h1 className="gate-title">无法连接服务</h1>
            <div className="status-error" role="alert">
              <p>{healthState.message}</p>
              <button type="button" className="primary-button" onClick={handleHealthRetry}>
                重试
              </button>
            </div>
          </section>
        </main>
      )
    }
    return (
      <TokenGate submitting={submittingToken} error={tokenError} onSubmit={handleTokenSubmit} />
    )
  }

  const selectedConversation =
    conversations.find((item) => item.conversation_id === selectedId) ?? null
  const activeMessages = selectedId ? (messagesByConversation[selectedId] ?? []) : []
  const historyEntry = selectedId ? historyStates[selectedId] : undefined
  const activePending = selectedId ? (sendStates[selectedId] ?? null) : null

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
        conversations={conversations}
        selectedConversationId={selectedId}
        listLoading={listStatus === 'loading'}
        listError={listError}
        creating={creating}
        healthStatus={healthStatus}
        healthVersion={healthVersion}
        healthError={healthError}
        onNewConversation={() => {
          void handleCreate()
        }}
        onSelectConversation={handleSelectConversation}
        onRefresh={() => {
          void handleRefresh()
        }}
        onCheckHealth={handleHealthRetry}
        onLogout={handleLogout}
      />
      <ChatPanel
        conversation={selectedConversation}
        messages={activeMessages}
        historyStatus={historyEntry?.status ?? 'idle'}
        historyError={historyEntry?.error ?? null}
        pending={activePending}
        draft={draft}
        creating={creating}
        createError={createError}
        onDraftChange={setDraft}
        onSubmitDraft={handleSubmitDraft}
        onRetrySend={handleRetrySend}
        onRetryHistory={handleRetryHistory}
      />
    </div>
  )
}
