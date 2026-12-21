import { useEffect, useRef, useState } from 'react'
import { ApiError, formatApiError } from '../api/http'
import { sendMessage, type SendMessageResponse } from '../api/messages'
import type { PendingSend } from '../components/MessageList'
import type { RetrySeed, TokenRef } from './chatState'

interface UseMessageComposerOptions {
  tokenRef: TokenRef
  onUnauthorized: (error: ApiError) => void
  onSendSuccess: (conversationId: string, result: SendMessageResponse) => void
  onSyncConversations: (tokenValue: string) => void
}

/** 管理按会话隔离的草稿、发送状态、失败重试种子与幂等发送请求。 */
export function useMessageComposer({
  tokenRef,
  onUnauthorized,
  onSendSuccess,
  onSyncConversations,
}: UseMessageComposerOptions) {
  const [draftsByConversation, setDraftsByConversation] = useState<Record<string, string>>({})
  const [sendStates, setSendStates] = useState<Record<string, PendingSend>>({})
  const [retrySeeds, setRetrySeeds] = useState<Record<string, RetrySeed>>({})
  const sendControllersRef = useRef<Record<string, AbortController>>({})

  useEffect(() => {
    return () => {
      Object.values(sendControllersRef.current).forEach((controller) => controller.abort())
    }
  }, [])

  /** 按会话键更新输入框草稿，保持不同会话之间的草稿隔离。 */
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

  /** 发送一条消息并维护发送中与失败状态；成功后写入消息并触发后台列表同步。 */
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
      onSendSuccess(conversationId, result)
      setSendStates((prev) => {
        if (!(conversationId in prev)) {
          return prev
        }
        const next = { ...prev }
        delete next[conversationId]
        return next
      })
      onSyncConversations(tokenValue)
    } catch (error) {
      if (controller.signal.aborted || tokenRef.current !== tokenValue) {
        return
      }
      if (error instanceof ApiError && error.status === 401) {
        onUnauthorized(error)
        return
      }
      if (error instanceof ApiError && error.status === 404) {
        onSyncConversations(tokenValue)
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

  /** 原地重试当前失败消息，保持原文与原 client_message_id 以命中后端幂等语义。 */
  const retrySend = (conversationId: string | null) => {
    const tokenValue = tokenRef.current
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
  const editFailedSend = (conversationId: string | null) => {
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
  const discardFailedSend = (conversationId: string | null) => {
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

  /** 清空草稿、发送状态与重试种子并中止在途发送请求（用于退出、401 与重新登录）。 */
  const resetComposer = () => {
    Object.values(sendControllersRef.current).forEach((controller) => controller.abort())
    sendControllersRef.current = {}
    setDraftsByConversation({})
    setSendStates({})
    setRetrySeeds({})
  }

  return {
    draftsByConversation,
    sendStates,
    retrySeeds,
    setConversationDraft,
    clearRetrySeed,
    submitMessage,
    retrySend,
    editFailedSend,
    discardFailedSend,
    resetComposer,
  }
}
