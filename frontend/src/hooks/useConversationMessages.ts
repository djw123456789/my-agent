import { useEffect, useRef, useState } from 'react'
import { ApiError, formatApiError } from '../api/http'
import { listMessages, type Message, type SendMessageResponse } from '../api/messages'
import { mergeConversationMessages, type HistoryEntry, type TokenRef } from './chatState'

interface UseConversationMessagesOptions {
  tokenRef: TokenRef
  onUnauthorized: (error: ApiError) => void
}

/** 管理各会话的消息历史、发送成功后的消息写入与迟到历史合并防护。 */
export function useConversationMessages({
  tokenRef,
  onUnauthorized,
}: UseConversationMessagesOptions) {
  const [messagesByConversation, setMessagesByConversation] = useState<Record<string, Message[]>>({})
  const [historyStates, setHistoryStates] = useState<Record<string, HistoryEntry>>({})
  const historyControllersRef = useRef<Record<string, AbortController>>({})
  const messageMutationSeqRef = useRef<Record<string, number>>({})

  useEffect(() => {
    return () => {
      Object.values(historyControllersRef.current).forEach((controller) => controller.abort())
    }
  }, [])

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
        onUnauthorized(error)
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

  /** 将发送成功的用户消息与回复去重追加到对应会话，并标记该会话历史为成功态。 */
  const recordSendSuccess = (conversationId: string, result: SendMessageResponse) => {
    messageMutationSeqRef.current[conversationId] =
      (messageMutationSeqRef.current[conversationId] ?? 0) + 1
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
  }

  /** 为新会话初始化空消息列表与成功历史态，避免首次进入时闪现加载界面。 */
  const initializeConversation = (conversationId: string) => {
    setMessagesByConversation((prev) => ({ ...prev, [conversationId]: [] }))
    setHistoryStates((prev) => ({
      ...prev,
      [conversationId]: { status: 'success', error: null },
    }))
  }

  /** 清空全部消息历史状态并中止在途历史请求（用于退出、401 与重新登录）。 */
  const resetMessages = () => {
    Object.values(historyControllersRef.current).forEach((controller) => controller.abort())
    historyControllersRef.current = {}
    messageMutationSeqRef.current = {}
    setMessagesByConversation({})
    setHistoryStates({})
  }

  return {
    messagesByConversation,
    historyStates,
    loadHistory,
    recordSendSuccess,
    initializeConversation,
    resetMessages,
  }
}
