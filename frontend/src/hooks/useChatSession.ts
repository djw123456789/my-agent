import { useRef, useState } from 'react'
import { listConversations } from '../api/conversations'
import { ApiError, formatApiError } from '../api/http'
import { newClientMessageId } from '../api/messages'
import { NEW_CONVERSATION_DRAFT_KEY } from './chatState'
import { useConversationList } from './useConversationList'
import { useConversationMessages } from './useConversationMessages'
import { useMessageComposer } from './useMessageComposer'

/** 串联内存令牌门禁、会话列表、消息历史与草稿发送，向根组件提供视图字段与事件处理器。 */
export function useChatSession() {
  const [token, setToken] = useState<string | null>(null)
  const tokenRef = useRef<string | null>(null)
  const [tokenError, setTokenError] = useState<string | null>(null)
  const [submittingToken, setSubmittingToken] = useState(false)

  const messages = useConversationMessages({
    tokenRef,
    onUnauthorized: (error) => handleUnauthorized(error),
  })
  const list = useConversationList({
    tokenRef,
    onUnauthorized: (error) => handleUnauthorized(error),
    onNeedHistory: (conversationId, tokenValue) => {
      void messages.loadHistory(conversationId, tokenValue)
    },
    onConversationCreated: (conversationId) => {
      handleConversationCreated(conversationId)
    },
  })
  const composer = useMessageComposer({
    tokenRef,
    onUnauthorized: (error) => handleUnauthorized(error),
    onSendSuccess: (conversationId, result) => {
      messages.recordSendSuccess(conversationId, result)
    },
    onSyncConversations: (tokenValue) => {
      void list.syncConversations(tokenValue)
    },
  })

  /** 清空令牌与会话工作区状态，并中止所有在途会话、历史与发送请求。 */
  function resetSession() {
    list.resetConversations()
    messages.resetMessages()
    composer.resetComposer()
    tokenRef.current = null
    setToken(null)
  }

  /** 任意业务请求返回 401 时统一退出工作区并提示重新输入令牌。 */
  function handleUnauthorized(error: ApiError) {
    resetSession()
    setTokenError(`登录状态已失效：${formatApiError(error)}。请重新输入令牌。`)
  }

  /** 新建会话后初始化其消息与草稿状态，保持空白新会话输入框清空。 */
  function handleConversationCreated(conversationId: string) {
    messages.initializeConversation(conversationId)
    composer.setConversationDraft(conversationId, '')
  }

  /** 校验令牌并加载会话列表，成功后选中最近会话加载历史。 */
  async function handleTokenSubmit(candidate: string) {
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
      list.initializeAfterLogin(items)
      messages.resetMessages()
      composer.resetComposer()
      const firstId = items[0]?.conversation_id ?? null
      if (firstId) {
        void messages.loadHistory(firstId, candidate)
      }
    } catch (error) {
      setTokenError(formatApiError(error, '令牌校验失败，请稍后重试。'))
    } finally {
      setSubmittingToken(false)
    }
  }

  /** 侧栏触发创建新会话，失败提示与 401 处理由会话列表 Hook 统一维护。 */
  function handleCreate() {
    void list.createConversation()
  }

  /** 侧栏触发手动刷新会话列表。 */
  function handleRefresh() {
    void list.refresh()
  }

  /** 更新当前选中会话（或空白新会话）的输入框草稿。 */
  function handleDraftChange(value: string) {
    composer.setConversationDraft(list.selectedIdRef.current ?? NEW_CONVERSATION_DRAFT_KEY, value)
  }

  /** 提交当前草稿：若来自重新编辑且文本未变则复用原 client_message_id，修改后使用新 ID。 */
  function handleSubmitDraft() {
    const tokenValue = tokenRef.current
    const activeId = list.selectedIdRef.current
    const draftKey = activeId ?? NEW_CONVERSATION_DRAFT_KEY
    const text = (composer.draftsByConversation[draftKey] ?? '').trim()
    if (!tokenValue || !text || list.creating) {
      return
    }
    if (activeId) {
      if (composer.sendStates[activeId]) {
        return
      }
      const seed = composer.retrySeeds[activeId]
      const clientMessageId =
        seed && seed.text === text ? seed.clientMessageId : newClientMessageId()
      composer.setConversationDraft(activeId, '')
      composer.clearRetrySeed(activeId)
      void composer.submitMessage(activeId, text, clientMessageId, tokenValue)
      return
    }

    composer.setConversationDraft(NEW_CONVERSATION_DRAFT_KEY, '')
    void (async () => {
      const outcome = await list.createConversation()
      if (outcome.kind === 'created') {
        void composer.submitMessage(
          outcome.conversation.conversation_id,
          text,
          newClientMessageId(),
          tokenValue,
        )
      } else if (outcome.kind === 'failed') {
        composer.setConversationDraft(NEW_CONVERSATION_DRAFT_KEY, text)
      }
    })()
  }

  /** 原地重试当前会话的失败消息。 */
  function handleRetrySend() {
    composer.retrySend(list.selectedIdRef.current)
  }

  /** 将当前会话的失败消息退回输入框重新编辑。 */
  function handleEditFailedSend() {
    composer.editFailedSend(list.selectedIdRef.current)
  }

  /** 放弃当前会话的失败消息并解锁输入。 */
  function handleDiscardFailedSend() {
    composer.discardFailedSend(list.selectedIdRef.current)
  }

  /** 重试加载当前选中会话的消息历史。 */
  function handleRetryHistory() {
    const tokenValue = tokenRef.current
    const conversationId = list.selectedIdRef.current
    if (tokenValue && conversationId) {
      void messages.loadHistory(conversationId, tokenValue)
    }
  }

  /** 退出令牌：清空工作区与令牌错误并回到输入页。 */
  function handleLogout() {
    resetSession()
    setTokenError(null)
  }

  const selectedConversation =
    list.conversations.find((item) => item.conversation_id === list.selectedId) ?? null
  const activeMessages = list.selectedId
    ? (messages.messagesByConversation[list.selectedId] ?? [])
    : []
  const historyEntry = list.selectedId ? messages.historyStates[list.selectedId] : undefined
  const activePending = list.selectedId ? (composer.sendStates[list.selectedId] ?? null) : null
  const activeDraftKey = list.selectedId ?? NEW_CONVERSATION_DRAFT_KEY
  const activeDraft = composer.draftsByConversation[activeDraftKey] ?? ''

  return {
    token,
    tokenError,
    submittingToken,
    handleTokenSubmit,
    conversations: list.conversations,
    selectedConversation,
    selectedConversationId: list.selectedId,
    listLoading: list.listStatus === 'loading',
    listError: list.listError,
    creating: list.creating,
    createError: list.createError,
    messages: activeMessages,
    historyStatus: historyEntry?.status ?? 'idle',
    historyError: historyEntry?.error ?? null,
    pending: activePending,
    draft: activeDraft,
    handleCreate,
    handleSelectConversation: list.selectConversation,
    handleRefresh,
    handleDraftChange,
    handleSubmitDraft,
    handleRetrySend,
    handleEditFailedSend,
    handleDiscardFailedSend,
    handleRetryHistory,
    handleLogout,
  }
}
