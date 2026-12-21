import { useEffect, useState } from 'react'
import { fetchHealth, type HealthResponse } from '../api/health'
import { formatApiError } from '../api/http'

export type HealthState =
  | { kind: 'loading' }
  | { kind: 'success'; health: HealthResponse }
  | { kind: 'error'; message: string }

/** 管理公开健康检查：首次加载、失败提示、手动重试与卸载中止。 */
export function useHealthCheck() {
  const [healthState, setHealthState] = useState<HealthState>({ kind: 'loading' })
  const [healthAttempt, setHealthAttempt] = useState(0)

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
        setHealthState({
          kind: 'error',
          message: formatApiError(error, '健康检查失败，请稍后重试。'),
        })
      })
    return () => controller.abort()
  }, [healthAttempt])

  /** 回到加载态并触发一次新的健康检查请求。 */
  const retryHealth = () => {
    setHealthState({ kind: 'loading' })
    setHealthAttempt((attempt) => attempt + 1)
  }

  return { healthState, retryHealth }
}
