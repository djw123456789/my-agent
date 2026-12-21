import { useEffect, useRef, useState } from 'react'
import {
  createConversation as createConversationRequest,
  listConversations,
  type Conversation,
} from '../api/conversations'
import { ApiError, formatApiError } from '../api/http'
import {
  mergeConversationSnapshot,
  type CreatedConversationEntry,
  type ListStatus,
  type TokenRef,
} from './chatState'

interface UseConversationListOptions {
  tokenRef: TokenRef
  onUnauthorized: (error: ApiError) => void
  onNeedHistory: (conversationId: string, tokenValue: string) => void
  onConversationCreated: (conversationId: string) => void
}

/** 创建会话请求的结果，供调用方区分是否恢复空白新会话草稿。 */
export type CreateConversationOutcome =
  | { kind: 'created'; conversation: Conversation }
  | { kind: 'unauthorized' }
  | { kind: 'failed' }
  | { kind: 'skipped' }

/** 管理会话列表、选中会话、创建/刷新/后台同步与旧快照对账保护。 */
export function useConversationList({
  tokenRef,
  onUnauthorized,
  onNeedHistory,
  onConversationCreated,
}: UseConversationListOptions) {
  const [conversations, setConversations] = useState<Conversation[]>([])
  const [selectedId, setSelectedId] = useState<string | null>(null)
  const selectedIdRef = useRef<string | null>(null)
  const [listStatus, setListStatus] = useState<ListStatus>('idle')
  const [listError, setListError] = useState<string | null>(null)
  const [creating, setCreating] = useState(false)
  const [createError, setCreateError] = useState<string | null>(null)

  const listControllerRef = useRef<AbortController | null>(null)
  const listRequestSeqRef = useRef(0)
  const appliedListRequestSeqRef = useRef(0)
  const conversationCreateSeqRef = useRef(0)
  const createdConversationsRef = useRef<CreatedConversationEntry[]>([])

  useEffect(() => {
    return () => {
      listControllerRef.current?.abort()
    }
  }, [])

  /** 登录成功后写入会话列表、重置列表对账序号并选中最近会话。 */
  const initializeAfterLogin = (items: Conversation[]) => {
    setConversations(items)
    setListStatus('success')
    setListError(null)
    setCreateError(null)
    listRequestSeqRef.current = 0
    appliedListRequestSeqRef.current = 0
    conversationCreateSeqRef.current = 0
    createdConversationsRef.current = []
    const firstId = items[0]?.conversation_id ?? null
    selectedIdRef.current = firstId
    setSelectedId(firstId)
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
    onConversationCreated(created.conversation_id)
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
      setConversations(
        mergeConversationSnapshot(createdConversationsRef.current, items, fetchStartCreateSeq),
      )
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
        onUnauthorized(error)
      }
    } finally {
      if (listControllerRef.current === controller) {
        listControllerRef.current = null
      }
    }
  }

  /** 手动刷新会话列表，合并刷新期间新建的会话并保持有效选中项不被旧快照回退。 */
  const refresh = async () => {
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
      const mergedItems = mergeConversationSnapshot(
        createdConversationsRef.current,
        items,
        fetchStartCreateSeq,
      )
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
          onNeedHistory(next, tokenValue)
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
        onUnauthorized(error)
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

  /** 切换选中会话并加载对应历史，重复选中当前会话时不重复请求。 */
  const selectConversation = (conversationId: string) => {
    const tokenValue = tokenRef.current
    if (!tokenValue || conversationId === selectedIdRef.current) {
      return
    }
    selectedIdRef.current = conversationId
    setSelectedId(conversationId)
    setCreateError(null)
    onNeedHistory(conversationId, tokenValue)
  }

  /** 创建新会话并登记选中；结果返回给调用方决定空列表首发失败时是否恢复草稿。 */
  const createConversation = async (): Promise<CreateConversationOutcome> => {
    const tokenValue = tokenRef.current
    if (!tokenValue || creating) {
      return { kind: 'skipped' }
    }
    setCreating(true)
    setCreateError(null)
    try {
      const created = await createConversationRequest(tokenValue)
      if (tokenRef.current !== tokenValue) {
        return { kind: 'skipped' }
      }
      registerCreatedConversation(created)
      return { kind: 'created', conversation: created }
    } catch (error) {
      if (tokenRef.current !== tokenValue) {
        return { kind: 'skipped' }
      }
      if (error instanceof ApiError && error.status === 401) {
        onUnauthorized(error)
        return { kind: 'unauthorized' }
      }
      setCreateError(formatApiError(error, '创建会话失败，请稍后重试。'))
      return { kind: 'failed' }
    } finally {
      setCreating(false)
    }
  }

  /** 清空会话列表、选中项与对账序号并中止在途列表请求（用于退出与 401）。 */
  const resetConversations = () => {
    listControllerRef.current?.abort()
    listControllerRef.current = null
    listRequestSeqRef.current = 0
    appliedListRequestSeqRef.current = 0
    conversationCreateSeqRef.current = 0
    createdConversationsRef.current = []
    selectedIdRef.current = null
    setConversations([])
    setSelectedId(null)
    setListStatus('idle')
    setListError(null)
    setCreating(false)
    setCreateError(null)
  }

  return {
    conversations,
    selectedId,
    selectedIdRef,
    listStatus,
    listError,
    creating,
    createError,
    initializeAfterLogin,
    refresh,
    selectConversation,
    createConversation,
    syncConversations,
    resetConversations,
  }
}
