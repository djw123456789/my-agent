import { useState, type FormEvent } from 'react'

interface TokenGateProps {
  submitting: boolean
  error: string | null
  onSubmit: (token: string) => void
}

/** 令牌输入表单：仅在页面内存中暂时保存用户输入，认证成功后由父组件接管令牌。 */
export default function TokenGate({ submitting, error, onSubmit }: TokenGateProps) {
  const [value, setValue] = useState('')

  const handleSubmit = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault()
    onSubmit(value.trim())
  }

  return (
    <section className="token-gate" aria-labelledby="token-title">
      <h2 id="token-title">输入个人访问令牌</h2>
      <p className="workspace-hint">
        令牌仅保存在当前页面内存，刷新后需重新输入，不会写入浏览器存储。
      </p>
      <form className="token-form" onSubmit={handleSubmit}>
        <label className="token-label" htmlFor="token-input">
          个人访问令牌
        </label>
        <input
          id="token-input"
          className="token-input"
          type="password"
          autoComplete="off"
          spellCheck={false}
          value={value}
          disabled={submitting}
          placeholder="输入与后端一致的访问令牌"
          onChange={(event) => setValue(event.target.value)}
        />
        <button className="primary-button" type="submit" disabled={submitting}>
          {submitting ? '验证中…' : '进入会话'}
        </button>
      </form>
      {error && (
        <p className="form-error" role="alert">
          {error}
        </p>
      )}
    </section>
  )
}
