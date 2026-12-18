import { useState, type FormEvent } from 'react'

interface TokenGateProps {
  submitting: boolean
  error: string | null
  onSubmit: (token: string) => void
}

export function TokenGate({ submitting, error, onSubmit }: TokenGateProps) {
  const [value, setValue] = useState('')

  const handleSubmit = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault()
    onSubmit(value.trim())
  }

  return (
    <main className="gate-page">
      <section className="gate-card" aria-labelledby="token-title">
        <div className="brand brand--gate">
          <span className="brand-logo" aria-hidden="true">
            M
          </span>
          <span>My Agent</span>
        </div>
        <h1 id="token-title" className="gate-title">
          欢迎使用 My Agent
        </h1>
        <p className="gate-subtitle">请输入个人访问令牌以开始对话。</p>
        <form className="token-form" onSubmit={handleSubmit}>
          <label className="sr-only" htmlFor="token-input">
            个人访问令牌
          </label>
          <input
            id="token-input"
            className="gate-input"
            type="password"
            autoComplete="off"
            spellCheck={false}
            placeholder="输入与后端一致的访问令牌"
            value={value}
            disabled={submitting}
            onChange={(event) => setValue(event.target.value)}
          />
          <button className="primary-button" type="submit" disabled={submitting}>
            {submitting ? '验证中…' : '进入会话'}
          </button>
        </form>
        <p className="gate-hint">
          令牌仅保存在当前页面内存，刷新后需重新输入，不会写入浏览器存储。
        </p>
        {error && (
          <p className="form-error" role="alert">
            {error}
          </p>
        )}
      </section>
    </main>
  )
}
