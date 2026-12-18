export class ApiError extends Error {
  readonly status: number
  readonly code: string
  readonly requestId: string | null

  constructor(status: number, code: string, message: string, requestId: string | null) {
    super(message)
    this.name = 'ApiError'
    this.status = status
    this.code = code
    this.requestId = requestId
  }
}

interface ApiRequestOptions {
  method?: 'GET' | 'POST'
  token: string
  body?: unknown
  signal?: AbortSignal
}

function fallbackHttpMessage(status: number): string {
  if (status === 502) {
    return '无法连接后端服务（HTTP 502）。请确认后端已在 http://127.0.0.1:8000 启动并可通过开发代理访问。'
  }
  return `服务端返回异常状态（HTTP ${status}）。`
}

function isErrorEnvelope(
  value: unknown,
): value is { error: { code: string; message: string; request_id: string } } {
  if (typeof value !== 'object' || value === null) {
    return false
  }
  const error = (value as Record<string, unknown>).error
  if (typeof error !== 'object' || error === null) {
    return false
  }
  const record = error as Record<string, unknown>
  return (
    typeof record.code === 'string' &&
    record.code.trim().length > 0 &&
    typeof record.message === 'string' &&
    record.message.trim().length > 0 &&
    typeof record.request_id === 'string' &&
    record.request_id.trim().length > 0
  )
}

async function parseErrorResponse(response: Response): Promise<ApiError> {
  const headerRequestId = response.headers.get('X-Request-ID')
  try {
    const payload: unknown = await response.json()
    if (isErrorEnvelope(payload)) {
      return new ApiError(
        response.status,
        payload.error.code,
        payload.error.message,
        payload.error.request_id,
      )
    }
  } catch {
    // 开发代理或网关返回的 502 通常不是 JSON，统一回退为可读的系统提示。
  }
  return new ApiError(
    response.status,
    'HTTP_ERROR',
    fallbackHttpMessage(response.status),
    headerRequestId,
  )
}

/** 对需要 Bearer 令牌的 `/api` 接口发起同源请求，并统一转换错误结构。 */
export async function apiRequest(
  path: string,
  options: ApiRequestOptions,
): Promise<unknown> {
  const headers: Record<string, string> = {
    Accept: 'application/json',
    Authorization: `Bearer ${options.token}`,
  }
  const init: RequestInit = {
    method: options.method ?? 'GET',
    headers,
    signal: options.signal,
  }
  if (options.body !== undefined) {
    headers['Content-Type'] = 'application/json'
    init.body = JSON.stringify(options.body)
  }

  let response: Response
  try {
    response = await fetch(path, init)
  } catch (error) {
    if (options.signal?.aborted) {
      throw error
    }
    throw new Error('无法连接服务端，请确认后端已启动并可通过开发代理访问。', {
      cause: error,
    })
  }

  if (!response.ok) {
    throw await parseErrorResponse(response)
  }

  try {
    return await response.json()
  } catch {
    throw new Error('服务端响应不是有效的 JSON。')
  }
}

/** 将 API 错误转换为带错误码与请求 ID 的界面提示，便于按请求 ID 检索服务端日志。 */
export function formatApiError(error: unknown, fallback = '操作失败，请稍后重试。'): string {
  if (error instanceof ApiError) {
    const requestLabel = error.requestId ?? '未知'
    return `[${error.code}] ${error.message}（请求 ID：${requestLabel}）`
  }
  if (error instanceof Error) {
    return error.message
  }
  return fallback
}
