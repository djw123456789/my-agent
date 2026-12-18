import { useEffect, useRef, useState } from 'react'
import {
  createConversation,
  listConversations,
  type Conversation,
} from './api/conversations'
import { fetchHealth, type HealthResponse } from './api/health'
import { ApiError, formatApiError } from './api/http'
import ConversationWorkspace from './components/ConversationWorkspace'
import TokenGate from './components/TokenGate'

type HealthState =
  | { kind: 'loading' }
  | { kind: 'success'; health: HealthResponse }
  | { kind: 'error'; message: string }

type ListStatus = 'idle' | 'loading' | 'success' | 'error'

/** 首页：先确认服务健康，再通过内存令牌进入会话列表与新建会话工作区。 */
export default function App() {
  const [healthState, setHealthState] = useState<HealthState>({ kind: 'loading' })
  const [healthAttempt, setHealthAttempt] = useState(0)

  const [token, setToken] = useState<string | null>(null)
  const [tokenError, setTokenError] = useState<string | null>(null)
  const [submittingToken, setSubmittingToken] = useState(false)

  const [conversations, setConversations] = useState<Conversation[]>([])
  const [selectedId, setSelectedId] = useState<string | null>(null)
  const [listStatus, setListStatus] = useState<ListStatus>('idle')
  const [listError, setListError] = useState<string | null>(null)
  const [creating, setCreating] = useState(false)
  const [createError, setCreateError] = useState<string | null>(null)

  const listControllerRef = useRef<AbortController | null>(null)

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
        const message =
          error instanceof Error ? error.message : '健康检查失败，请稍后重试。'
        setHealthState({ kind: 'error', message })
      })

    return () => controller.abort()
  }, [healthAttempt])

  useEffect(() => {
    return () => {
      listControllerRef.current?.abort()
    }
  }, [])

  const handleHealthRetry = () => {
    setHealthState({ kind: 'loading' })
    setHealthAttempt((current) => current + 1)
  }

  const handleUnauthorized = (error: ApiError) => {
    listControllerRef.current?.abort()
    listControllerRef.current = null
    setToken(null)
    setConversations([])
    setSelectedId(null)
    setListStatus('idle')
    setListError(null)
    setCreateError(null)
    setTokenError(`登录状态已失效：${formatApiError(error)}。请重新输入令牌。`)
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
      setToken(candidate)
      setConversations(items)
      setSelectedId(items[0]?.conversation_id ?? null)
      setListStatus('success')
      setListError(null)
      setCreateError(null)
    } catch (error) {
      setTokenError(formatApiError(error, '令牌校验失败，请稍后重试。'))
    } finally {
      setSubmittingToken(false)
    }
  }

  const handleRefresh = async () => {
    if (!token) {
      return
    }
    const controller = new AbortController()
    listControllerRef.current?.abort()
    listControllerRef.current = controller
    setListStatus('loading')
    setListError(null)
    try {
      const items = await listConversations(token, controller.signal)
      if (controller.signal.aborted) {
        return
      }
      setConversations(items)
      setSelectedId((current) =>
        items.some((item) => item.conversation_id === current)
          ? current
          : (items[0]?.conversation_id ?? null),
      )
      setListStatus('success')
    } catch (error) {
      if (controller.signal.aborted) {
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

  const handleCreate = async () => {
    if (!token || creating) {
      return
    }
    setCreating(true)
    setCreateError(null)
    try {
      const created = await createConversation(token)
      setConversations((current) => [
        created,
        ...current.filter((item) => item.conversation_id !== created.conversation_id),
      ])
      setSelectedId(created.conversation_id)
      setListStatus('success')
      setListError(null)
    } catch (error) {
      if (error instanceof ApiError && error.status === 401) {
        handleUnauthorized(error)
        return
      }
      setCreateError(formatApiError(error, '创建会话失败，请稍后重试。'))
    } finally {
      setCreating(false)
    }
  }

  const handleLogout = () => {
    listControllerRef.current?.abort()
    listControllerRef.current = null
    setToken(null)
    setConversations([])
    setSelectedId(null)
    setListStatus('idle')
    setListError(null)
    setCreateError(null)
    setTokenError(null)
  }

  const selectedConversation =
    conversations.find((item) => item.conversation_id === selectedId) ?? null

  return (
    <main className="page">
      <section
        className={`card${token ? ' card--workspace' : ''}`}
        aria-labelledby="page-title"
      >
        <header className="hero">
          <p className="eyebrow">个人 AI 助手</p>
          <h1 id="page-title">My Agent</h1>
          <p className="subtitle">网页端 · 服务健康检查与会话列表</p>
        </header>

        <div className="panel" aria-live="polite">
          {healthState.kind === 'loading' && (
            <div className="status" role="status">
              <span className="dot dot--loading" aria-hidden="true" />
              <div>
                <p className="status-title">正在检查服务状态…</p>
                <p className="status-detail">正在请求后端 /health 接口</p>
              </div>
            </div>
          )}

          {healthState.kind === 'success' && (
            <>
              <div className="status" role="status">
                <span className="dot dot--ok" aria-hidden="true" />
                <div className="status-body">
                  <p className="status-title">服务运行正常</p>
                  <dl className="meta">
                    <div className="meta-item">
                      <dt>状态</dt>
                      <dd>{healthState.health.status}</dd>
                    </div>
                    <div className="meta-item">
                      <dt>版本</dt>
                      <dd>{healthState.health.version}</dd>
                    </div>
                  </dl>
                </div>
              </div>

              <div className="section-divider" aria-hidden="true" />

              {token === null ? (
                <TokenGate
                  submitting={submittingToken}
                  error={tokenError}
                  onSubmit={handleTokenSubmit}
                />
              ) : (
                <ConversationWorkspace
                  conversations={conversations}
                  selectedConversation={selectedConversation}
                  listStatus={listStatus}
                  listError={listError}
                  creating={creating}
                  createError={createError}
                  onSelect={setSelectedId}
                  onRefresh={handleRefresh}
                  onRetry={handleRefresh}
                  onCreate={handleCreate}
                  onLogout={handleLogout}
                />
              )}
            </>
          )}

          {healthState.kind === 'error' && (
            <div className="status status--error" role="alert">
              <span className="dot dot--error" aria-hidden="true" />
              <div className="status-body">
                <p className="status-title">无法连接服务</p>
                <p className="status-detail">{healthState.message}</p>
                <button
                  type="button"
                  className="retry-button"
                  onClick={handleHealthRetry}
                >
                  重试
                </button>
              </div>
            </div>
          )}
        </div>

        <footer className="footer">
          <span>开发环境下通过 Vite 代理访问 /health 与 /api</span>
        </footer>
      </section>
    </main>
  )
}
