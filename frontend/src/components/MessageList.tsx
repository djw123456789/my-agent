import { useEffect, useRef } from 'react'
import type { Message } from '../api/messages'

export type PendingSend =
  | { status: 'sending'; clientMessageId: string; text: string }
  | { status: 'error'; clientMessageId: string; text: string; message: string }

interface MessageListProps {
  messages: Message[]
  pending: PendingSend | null
  onRetrySend: () => void
}

function formatMessageTime(value: string): string {
  const date = new Date(value)
  if (Number.isNaN(date.getTime())) {
    return ''
  }
  return date.toLocaleTimeString('zh-CN', {
    hour: '2-digit',
    minute: '2-digit',
    hour12: false,
  })
}

export function MessageList({ messages, pending, onRetrySend }: MessageListProps) {
  const endRef = useRef<HTMLDivElement | null>(null)

  useEffect(() => {
    endRef.current?.scrollIntoView?.({ block: 'end' })
  }, [messages.length, pending?.status])

  return (
    <div className="message-scroll">
      <ul className="message-list" aria-label="消息记录">
        {messages.map((item) => (
          <li key={item.message_id} className={`message-row message-row--${item.role}`}>
            <div className="message-bubble" data-role={item.role}>
              <p className="message-content">{item.content}</p>
              <time className="message-time" dateTime={item.created_at}>
                {formatMessageTime(item.created_at)}
              </time>
            </div>
          </li>
        ))}
        {pending && (
          <li className="message-row message-row--user message-row--pending">
            <div className="message-bubble" data-role="user">
              <p className="message-content">{pending.text}</p>
              <span className="message-state">
                {pending.status === 'sending' ? '发送中…' : '发送失败'}
              </span>
            </div>
          </li>
        )}
        {pending?.status === 'sending' && (
          <li className="message-row message-row--assistant">
            <div className="message-bubble" role="status">
              <p className="message-content">正在思考…</p>
            </div>
          </li>
        )}
      </ul>
      {pending?.status === 'error' && (
        <div className="message-error" role="alert">
          <p>{pending.message}</p>
          <button type="button" className="retry-button" onClick={onRetrySend}>
            重试发送
          </button>
        </div>
      )}
      <div ref={endRef} aria-hidden="true" />
    </div>
  )
}
