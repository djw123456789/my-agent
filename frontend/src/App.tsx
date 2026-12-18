import { useEffect, useState } from 'react'
import { fetchHealth, type HealthResponse } from './api/health'

type HealthState =
  | { kind: 'loading' }
  | { kind: 'success'; health: HealthResponse }
  | { kind: 'error'; message: string }

/** 首页第一小步：检查后端 /health 并展示版本、失败原因与重试入口。 */
export default function App() {
  const [state, setState] = useState<HealthState>({ kind: 'loading' })
  const [attempt, setAttempt] = useState(0)

  useEffect(() => {
    const controller = new AbortController()

    fetchHealth(controller.signal)
      .then((health) => {
        if (!controller.signal.aborted) {
          setState({ kind: 'success', health })
        }
      })
      .catch((error: unknown) => {
        if (controller.signal.aborted) {
          return
        }
        const message =
          error instanceof Error ? error.message : '健康检查失败，请稍后重试。'
        setState({ kind: 'error', message })
      })

    return () => controller.abort()
  }, [attempt])

  const handleRetry = () => {
    setState({ kind: 'loading' })
    setAttempt((current) => current + 1)
  }

  return (
    <main className="page">
      <section className="card" aria-labelledby="page-title">
        <header className="hero">
          <p className="eyebrow">个人 AI 助手</p>
          <h1 id="page-title">My Agent</h1>
          <p className="subtitle">网页端 · 服务健康检查</p>
        </header>

        <div className="panel" aria-live="polite">
          {state.kind === 'loading' && (
            <div className="status" role="status">
              <span className="dot dot--loading" aria-hidden="true" />
              <div>
                <p className="status-title">正在检查服务状态…</p>
                <p className="status-detail">正在请求后端 /health 接口</p>
              </div>
            </div>
          )}

          {state.kind === 'success' && (
            <div className="status" role="status">
              <span className="dot dot--ok" aria-hidden="true" />
              <div className="status-body">
                <p className="status-title">服务运行正常</p>
                <dl className="meta">
                  <div className="meta-item">
                    <dt>状态</dt>
                    <dd>{state.health.status}</dd>
                  </div>
                  <div className="meta-item">
                    <dt>版本</dt>
                    <dd>{state.health.version}</dd>
                  </div>
                </dl>
              </div>
            </div>
          )}

          {state.kind === 'error' && (
            <div className="status status--error" role="alert">
              <span className="dot dot--error" aria-hidden="true" />
              <div className="status-body">
                <p className="status-title">无法连接服务</p>
                <p className="status-detail">{state.message}</p>
                <button type="button" className="retry-button" onClick={handleRetry}>
                  重试
                </button>
              </div>
            </div>
          )}
        </div>

        <footer className="footer">
          <span>开发环境下通过 Vite 代理访问 /health</span>
        </footer>
      </section>
    </main>
  )
}
