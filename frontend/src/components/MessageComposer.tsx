import { useEffect, useRef, type FormEvent, type KeyboardEvent } from 'react'

interface MessageComposerProps {
  value: string
  disabled: boolean
  onChange: (value: string) => void
  onSubmit: () => void
}

export function MessageComposer({
  value,
  disabled,
  onChange,
  onSubmit,
}: MessageComposerProps) {
  const textareaRef = useRef<HTMLTextAreaElement | null>(null)
  const canSubmit = !disabled && value.trim().length > 0

  useEffect(() => {
    const textarea = textareaRef.current
    if (!textarea) {
      return
    }
    textarea.style.height = 'auto'
    if (textarea.scrollHeight > 0) {
      textarea.style.height = `${Math.min(textarea.scrollHeight, 200)}px`
    }
  }, [value])

  const submit = () => {
    if (canSubmit) {
      onSubmit()
    }
  }

  const handleSubmit = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault()
    submit()
  }

  const handleKeyDown = (event: KeyboardEvent<HTMLTextAreaElement>) => {
    if (event.key === 'Enter' && !event.shiftKey) {
      if (event.nativeEvent.isComposing) {
        return
      }
      event.preventDefault()
      submit()
    }
  }

  return (
    <form className="composer" aria-label="发送消息表单" onSubmit={handleSubmit}>
      <label className="sr-only" htmlFor="message-input">
        消息输入框
      </label>
      <textarea
        id="message-input"
        ref={textareaRef}
        className="composer-input"
        rows={1}
        placeholder="给 My Agent 发送消息"
        value={value}
        disabled={disabled}
        onChange={(event) => onChange(event.target.value)}
        onKeyDown={handleKeyDown}
      />
      <div className="composer-actions">
        <span className="composer-hint">Enter 发送 · Shift+Enter 换行</span>
        <button
          type="submit"
          className="send-button"
          aria-label="发送消息"
          disabled={!canSubmit}
        >
          <svg viewBox="0 0 24 24" width="18" height="18" aria-hidden="true">
            <path
              d="M12 19V5M6 11l6-6 6 6"
              fill="none"
              stroke="currentColor"
              strokeWidth="2"
              strokeLinecap="round"
              strokeLinejoin="round"
            />
          </svg>
        </button>
      </div>
    </form>
  )
}
