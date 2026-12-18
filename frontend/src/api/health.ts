export interface HealthResponse {
  status: string
  version: string
}

/** 校验健康检查响应是否包含可展示的非空字符串字段。 */
function isHealthResponse(value: unknown): value is HealthResponse {
  if (typeof value !== 'object' || value === null) {
    return false
  }
  const record = value as Record<string, unknown>
  return (
    typeof record.status === 'string' &&
    record.status.trim().length > 0 &&
    typeof record.version === 'string' &&
    record.version.trim().length > 0
  )
}

/**
 * 调用公开的 `/health` 接口，并统一把网络异常、非 2xx 与结构不符转为可读错误。
 */
export async function fetchHealth(signal?: AbortSignal): Promise<HealthResponse> {
  let response: Response
  try {
    response = await fetch('/health', {
      method: 'GET',
      headers: { Accept: 'application/json' },
      signal,
    })
  } catch (error) {
    if (signal?.aborted) {
      throw error
    }
    throw new Error('无法连接服务端，请确认后端已启动并可通过开发代理访问。', { cause: error })
  }

  if (!response.ok) {
    throw new Error(`服务端返回异常状态（HTTP ${response.status}）。`)
  }

  let payload: unknown
  try {
    payload = await response.json()
  } catch {
    throw new Error('服务端响应不是有效的 JSON。')
  }

  if (!isHealthResponse(payload)) {
    throw new Error('服务端响应格式不符合健康检查接口约定。')
  }

  return payload
}
