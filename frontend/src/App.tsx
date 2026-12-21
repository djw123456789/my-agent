import { useEffect, useRef, useState } from 'react'
import { createConversation, listConversations, type Conversation } from './api/conversations'
import { fetchHealth, type HealthResponse } from './api/health'
import { ApiError, formatApiError } from './api/http'
import { listMessages, newClientMessageId, sendMessage, type Message } from './api/messages'
import { BrandLogo } from './components/BrandLogo'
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

/** 记录从失败态退回编辑时的原始消息文本与幂等 ID，用于判断重发时是否复用 ID。 */
interface RetrySeed {
  clientMessageId: string
  text: string
}

/** 记录本页已创建会话的递增序号，用于防止在此之前发出的旧列表快照覆盖新会话。 */
interface CreatedConversationEntry {
  seq: number
  conversation: Conversation
}

const NEW_CONVERSATION_DRAFT_KEY = '__new__'

/**
 * 合并服务端返回的消息历史与本地已确认的新消息。
 *
 * 当较早发起的历史拉取晚于新消息发送响应返回时，以服务端历史顺序为前缀，
 * 追加尚未包含在该快照中的本地已确认消息并按 `message_id` 去重。
 */
function mergeConversationMessages(existing: Message[], fetched: Message[]): Message[] {
  if (existing.length === 0) {
    return fetched
  }
  const fetchedIds = new Set(fetched.map((item) => item.message_id))
  const localNewer = existing.filter((item) => !fetchedIds.has(item.message_id))
  return localNewer.length > 0 ? [...fetched, ...localNewer] : fetched
}

/** 网页端根组件，串联健康检查、内存令牌门禁、会话侧栏与消息收发。 */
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
  const [draftsByConversation, setDraftsByConversation] = useState<Record<string, string>>({})

  const [messagesByConversation, setMessagesByConversation] = useState<Record<string, Message[]>>({})
  const [historyStates, setHistoryStates] = useState<Record<string, HistoryEntry>>({})
  const [sendStates, setSendStates] = useState<Record<string, PendingSend>>({})
  const [retrySeeds, setRetrySeeds] = useState<Record<string, RetrySeed>>({})

  const listControllerRef = useRef<AbortController | null>(null)
  const listRequestSeqRef = useRef(0)
  const appliedListRequestSeqRef = useRef(0)
  const conversationCreateSeqRef = useRef(0)
  const createdConversationsRef = useRef<CreatedConversationEntry[]>([])
  const historyControllersRef = useRef<Record<string, AbortController>>({})
  const sendControllersRef = useRef<Record<string, AbortController>>({})
  const messageMutationSeqRef = useRef<Record<string, number>>({})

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
    listRequestSeqRef.current = 0
    appliedListRequestSeqRef.current = 0
    conversationCreateSeqRef.current = 0
    createdConversationsRef.current = []
    Object.values(historyControllersRef.current).forEach((controller) => controller.abort())
    historyControllersRef.current = {}
    Object.values(sendControllersRef.current).forEach((controller) => controller.abort())
    sendControllersRef.current = {}
    messageMutationSeqRef.current = {}

    tokenRef.current = null
    selectedIdRef.current = null
    setToken(null)
    setConversations([])
    setSelectedId(null)
    setListStatus('idle')
    setListError(null)
    setCreating(false)
    setCreateError(null)
    setDraftsByConversation({})
    setMessagesByConversation({})
    setHistoryStates({})
    setSendStates({})
    setRetrySeeds({})
  }

  /** 按当前选中会话或空白新会话键更新输入框草稿，保持会话间草稿隔离。 */
  const setConversationDraft = (conversationKey: string, value: string) => {
    setDraftsByConversation((prev) => ({
      ...prev,
      [conversationKey]: value,
    }))
  }

  /** 清除指定会话已消费或已放弃的重试种子，避免后续普通消息误复用旧 ID。 */
  const clearRetrySeed = (conversationId: string) => {
    setRetrySeeds((prev) => {
      if (!(conversationId in prev)) {
        return prev
      }
      const next = { ...prev }
      delete next[conversationId]
      return next
    })
  }

  const handleUnauthorized = (error: ApiError) => {
    resetSessionState()
    setTokenError(`登录状态已失效：${formatApiError(error)}。请重新输入令牌。`)
  }

  /** 拉取指定会话的消息历史，并与在途已确认的新消息做去重合并以防旧快照回滚新回复。 */
  const loadHistory = async (conversationId: string, tokenValue: string) => {
    if (tokenRef.current !== tokenValue) {
      return
    }
    historyControllersRef.current[conversationId]?.abort()
    const controller = new AbortController()
    historyControllersRef.current[conversationId] = controller
    const startMutationSeq = messageMutationSeqRef.current[conversationId] ?? 0
    setHistoryStates((prev) => ({
      ...prev,
      [conversationId]: { status: 'loading', error: null },
    }))

    try {
      const items = await listMessages(conversationId, tokenValue, controller.signal)
      if (
        controller.signal.aborted ||
        historyControllersRef.current[conversationId] !== controller ||
        tokenRef.current !== tokenValue
      ) {
        return
      }
      setMessagesByConversation((prev) => ({
        ...prev,
        [conversationId]: mergeConversationMessages(prev[conversationId] ?? [], items),
      }))
      setHistoryStates((prev) => ({
        ...prev,
        [conversationId]: { status: 'success', error: null },
      }))
    } catch (error) {
      if (
        controller.signal.aborted ||
        historyControllersRef.current[conversationId] !== controller ||
        tokenRef.current !== tokenValue
      ) {
        return
      }
      if (error instanceof ApiError && error.status === 401) {
        handleUnauthorized(error)
        return
      }
      if ((messageMutationSeqRef.current[conversationId] ?? 0) > startMutationSeq) {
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

  /** 将服务端列表快照与该请求发起后本地新建的会话合并，防止迟到的旧列表覆盖新会话。 */
  const mergeConversationSnapshot = (
    fetched: Conversation[],
    fetchStartCreateSeq: number,
  ): Conversation[] => {
    const fetchedIds = new Set(fetched.map((item) => item.conversation_id))
    const newerCreated = createdConversationsRef.current
      .filter(
        (entry) =>
          entry.seq > fetchStartCreateSeq &&
          !fetchedIds.has(entry.conversation.conversation_id),
      )
      .map((entry) => entry.conversation)
    return newerCreated.length > 0 ? [...newerCreated, ...fetched] : fetched
  }

  /** 登记本页新建会话并立即切换选中，同时写入递增创建序号供并发列表请求对账。 */
  const registerCreatedConversation = (created: Conversation) => {
    const seq = ++conversationCreateSeqRef.current
    createdConversationsRef.current = [
      { seq, conversation: created },
      ...createdConversationsRef.current.filter(
        (entry) => entry.conversation.conversation_id !== created.conversation_id,
      ),
    ]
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
  }

  /** 后台静默同步会话列表（如发送消息更新标题与活动排序后），保留期间新建会话。 */
  const syncConversations = async (tokenValue: string) => {
    if (tokenRef.current !== tokenValue) {
      return
    }
    listControllerRef.current?.abort()
    const controller = new AbortController()
    listControllerRef.current = controller
    const requestSeq = ++listRequestSeqRef.current
    const fetchStartCreateSeq = conversationCreateSeqRef.current
    try {
      const items = await listConversations(tokenValue, controller.signal)
      if (
        controller.signal.aborted ||
        listControllerRef.current !== controller ||
        requestSeq < appliedListRequestSeqRef.current ||
        tokenRef.current !== tokenValue
      ) {
        return
      }
      appliedListRequestSeqRef.current = requestSeq
      setConversations(mergeConversationSnapshot(items, fetchStartCreateSeq))
      setListStatus('success')
      setListError(null)
    } catch (error) {
      if (
        controller.signal.aborted ||
        listControllerRef.current !== controller ||
        tokenRef.current !== tokenValue
      ) {
        return
      }
      if (error instanceof ApiError && error.status === 401) {
        handleUnauthorized(error)
      }
    } finally {
      if (listControllerRef.current === controller) {
        listControllerRef.current = null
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
      messageMutationSeqRef.current[conversationId] =
        (messageMutationSeqRef.current[conversationId] ?? 0) + 1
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
      setDraftsByConversation({})
      setMessagesByConversation({})
      setHistoryStates({})
      setSendStates({})
      setRetrySeeds({})
      listRequestSeqRef.current = 0
      appliedListRequestSeqRef.current = 0
      conversationCreateSeqRef.current = 0
      createdConversationsRef.current = []
      messageMutationSeqRef.current = {}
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

  /** 手动刷新会话列表，合并刷新期间新建的会话并保持有效选中项不被旧快照回退。 */
  const handleRefresh = async () => {
    const tokenValue = tokenRef.current
    if (!tokenValue) {
      return
    }
    listControllerRef.current?.abort()
    const controller = new AbortController()
    listControllerRef.current = controller
    const requestSeq = ++listRequestSeqRef.current
    const fetchStartCreateSeq = conversationCreateSeqRef.current
    setListStatus('loading')
    setListError(null)

    try {
      const items = await listConversations(tokenValue, controller.signal)
      if (
        controller.signal.aborted ||
        listControllerRef.current !== controller ||
        requestSeq < appliedListRequestSeqRef.current ||
        tokenRef.current !== tokenValue
      ) {
        return
      }
      appliedListRequestSeqRef.current = requestSeq
      const mergedItems = mergeConversationSnapshot(items, fetchStartCreateSeq)
      setConversations(mergedItems)
      setListStatus('success')
      setListError(null)
      const current = selectedIdRef.current
      const next =
        current && mergedItems.some((item) => item.conversation_id === current)
          ? current
          : (mergedItems[0]?.conversation_id ?? null)
      if (next !== current) {
        selectedIdRef.current = next
        setSelectedId(next)
        if (next) {
          void loadHistory(next, tokenValue)
        }
      }
    } catch (error) {
      if (
        controller.signal.aborted ||
        listControllerRef.current !== controller ||
        tokenRef.current !== tokenValue
      ) {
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
      registerCreatedConversation(created)
      setConversationDraft(created.conversation_id, '')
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

  /** 提交当前草稿：若来自重新编辑且文本未变则复用原 client_message_id，修改后使用新 ID。 */
  const handleSubmitDraft = () => {
    const tokenValue = tokenRef.current
    const activeId = selectedIdRef.current
    const draftKey = activeId ?? NEW_CONVERSATION_DRAFT_KEY
    const text = (draftsByConversation[draftKey] ?? '').trim()
    if (!tokenValue || !text || creating) {
      return
    }
    if (activeId) {
      if (sendStates[activeId]) {
        return
      }
      const seed = retrySeeds[activeId]
      const clientMessageId =
        seed && seed.text === text ? seed.clientMessageId : newClientMessageId()
      setConversationDraft(activeId, '')
      clearRetrySeed(activeId)
      void submitMessage(activeId, text, clientMessageId, tokenValue)
      return
    }

    setCreating(true)
    setCreateError(null)
    setConversationDraft(NEW_CONVERSATION_DRAFT_KEY, '')
    void (async () => {
      try {
        const created = await createConversation(tokenValue)
        if (tokenRef.current !== tokenValue) {
          return
        }
        registerCreatedConversation(created)
        void submitMessage(created.conversation_id, text, newClientMessageId(), tokenValue)
      } catch (error) {
        if (tokenRef.current !== tokenValue) {
          return
        }
        if (error instanceof ApiError && error.status === 401) {
          handleUnauthorized(error)
          return
        }
        setConversationDraft(NEW_CONVERSATION_DRAFT_KEY, text)
        setCreateError(formatApiError(error, '创建会话失败，请稍后重试。'))
      } finally {
        setCreating(false)
      }
    })()
  }

  /** 原地重试当前失败消息，保持原文与原 client_message_id 以命中后端幂等语义。 */
  const handleRetrySend = () => {
    const tokenValue = tokenRef.current
    const conversationId = selectedIdRef.current
    if (!tokenValue || !conversationId) {
      return
    }
    const pending = sendStates[conversationId]
    if (pending?.status === 'error') {
      clearRetrySeed(conversationId)
      void submitMessage(conversationId, pending.text, pending.clientMessageId, tokenValue)
    }
  }

  /** 将失败消息退回输入框允许修改，并记录原始文本与 ID 供后续重发比对。 */
  const handleEditFailedSend = () => {
    const conversationId = selectedIdRef.current
    if (!conversationId) {
      return
    }
    const pending = sendStates[conversationId]
    if (pending?.status !== 'error') {
      return
    }
    setConversationDraft(conversationId, pending.text)
    setRetrySeeds((prev) => ({
      ...prev,
      [conversationId]: {
        clientMessageId: pending.clientMessageId,
        text: pending.text,
      },
    }))
    setSendStates((prev) => {
      const next = { ...prev }
      delete next[conversationId]
      return next
    })
  }

  /** 放弃当前失败消息，清除失败阻塞态与重试种子并解锁输入框。 */
  const handleDiscardFailedSend = () => {
    const conversationId = selectedIdRef.current
    if (!conversationId) {
      return
    }
    const pending = sendStates[conversationId]
    if (pending?.status !== 'error') {
      return
    }
    setConversationDraft(conversationId, '')
    clearRetrySeed(conversationId)
    setSendStates((prev) => {
      const next = { ...prev }
      delete next[conversationId]
      return next
    })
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
  const activeDraftKey = selectedId ?? NEW_CONVERSATION_DRAFT_KEY
  const activeDraft = draftsByConversation[activeDraftKey] ?? ''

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
        draft={activeDraft}
        creating={creating}
        createError={createError}
        onDraftChange={(value) => {
          setConversationDraft(selectedIdRef.current ?? NEW_CONVERSATION_DRAFT_KEY, value)
        }}
        onSubmitDraft={handleSubmitDraft}
        onRetrySend={handleRetrySend}
        onEditFailedSend={handleEditFailedSend}
        onDiscardFailedSend={handleDiscardFailedSend}
        onRetryHistory={handleRetryHistory}
      />
    </div>
  )
}
