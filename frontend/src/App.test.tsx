import { render, screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { describe, expect, it, vi } from 'vitest'
import App from './App'

function jsonResponse(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { 'Content-Type': 'application/json' },
  })
}

function requestUrl(input: RequestInfo | URL): string {
  if (typeof input === 'string') {
    return input
  }
  if (input instanceof URL) {
    return input.toString()
  }
  return input.url
}

function authHeader(init?: RequestInit): string | undefined {
  const headers = init?.headers
  if (!headers || headers instanceof Headers || Array.isArray(headers)) {
    return undefined
  }
  return (headers as Record<string, string>).Authorization
}

function routeFetch(handler: (url: string, init?: RequestInit) => Response | Promise<Response>) {
  const fetchMock = vi.fn<typeof fetch>(async (input, init) => {
    return handler(requestUrl(input), init)
  })
  vi.stubGlobal('fetch', fetchMock)
  return fetchMock
}

const healthOk = { status: 'ok', version: '0.1.0' }

const conversationA = {
  conversation_id: 'conv_a',
  title: '终端联调',
  created_at: '2026-12-18T03:00:00Z',
  updated_at: '2026-12-18T03:05:00Z',
}

const conversationB = {
  conversation_id: 'conv_b',
  title: '网页会话',
  created_at: '2026-12-18T03:01:00Z',
  updated_at: '2026-12-18T03:06:00Z',
}

describe('App 健康检查', () => {
  it('成功时展示服务状态与版本，并显示令牌输入页', async () => {
    const fetchMock = routeFetch(() => jsonResponse(healthOk))

    render(<App />)

    expect(await screen.findByText('服务运行正常')).toBeInTheDocument()
    expect(screen.getByText('ok')).toBeInTheDocument()
    expect(screen.getByText('0.1.0')).toBeInTheDocument()
    const tokenInput = screen.getByLabelText('个人访问令牌')
    expect(tokenInput).toHaveAttribute('type', 'password')
    expect(screen.queryByRole('button', { name: '重试' })).not.toBeInTheDocument()
    expect(fetchMock).toHaveBeenCalledWith(
      '/health',
      expect.objectContaining({ method: 'GET' }),
    )
  })

  it('连接失败时展示错误提示与重试按钮', async () => {
    vi.stubGlobal(
      'fetch',
      vi.fn<typeof fetch>().mockRejectedValue(new TypeError('Failed to fetch')),
    )

    render(<App />)

    expect(await screen.findByText('无法连接服务')).toBeInTheDocument()
    expect(
      screen.getByText('无法连接服务端，请确认后端已启动并可通过开发代理访问。'),
    ).toBeInTheDocument()
    expect(screen.getByRole('button', { name: '重试' })).toBeInTheDocument()
  })

  it('点击重试后从失败状态恢复为成功', async () => {
    const fetchMock = vi
      .fn<typeof fetch>()
      .mockRejectedValueOnce(new TypeError('Failed to fetch'))
      .mockResolvedValueOnce(jsonResponse(healthOk))
    vi.stubGlobal('fetch', fetchMock)
    const user = userEvent.setup()

    render(<App />)

    const retryButton = await screen.findByRole('button', { name: '重试' })
    await user.click(retryButton)

    expect(await screen.findByText('服务运行正常')).toBeInTheDocument()
    expect(screen.getByText('0.1.0')).toBeInTheDocument()
    expect(screen.getByLabelText('个人访问令牌')).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: '重试' })).not.toBeInTheDocument()
    expect(fetchMock).toHaveBeenCalledTimes(2)
  })
})

describe('App 令牌认证与会话列表', () => {
  it('输入正确令牌后加载并展示会话列表', async () => {
    const setItemSpy = vi.spyOn(Storage.prototype, 'setItem')
    const fetchMock = routeFetch((url, init) => {
      if (url === '/health') {
        return jsonResponse(healthOk)
      }
      if (url === '/api/conversations' && init?.method === 'GET') {
        expect(authHeader(init)).toBe('Bearer secret-token')
        return jsonResponse({ items: [conversationA, conversationB] })
      }
      throw new Error(`未预期的请求：${url}`)
    })
    const user = userEvent.setup()

    render(<App />)

    await screen.findByText('服务运行正常')
    await user.type(screen.getByLabelText('个人访问令牌'), 'secret-token')
    await user.click(screen.getByRole('button', { name: '进入会话' }))

    expect(await screen.findByRole('button', { name: /终端联调/ })).toBeInTheDocument()
    expect(screen.getByRole('button', { name: /网页会话/ })).toBeInTheDocument()
    expect(screen.getByRole('heading', { name: '终端联调' })).toBeInTheDocument()
    expect(screen.queryByLabelText('个人访问令牌')).not.toBeInTheDocument()
    expect(fetchMock).toHaveBeenCalledWith(
      '/api/conversations',
      expect.objectContaining({ method: 'GET' }),
    )
    expect(setItemSpy).not.toHaveBeenCalled()
  })

  it('令牌无效时展示 401 错误与请求 ID 并停留在输入页', async () => {
    routeFetch((url) => {
      if (url === '/health') {
        return jsonResponse(healthOk)
      }
      return jsonResponse(
        {
          error: {
            code: 'UNAUTHORIZED',
            message: '访问令牌缺失或无效',
            request_id: 'req_unauthorized_1',
          },
        },
        401,
      )
    })
    const user = userEvent.setup()

    render(<App />)

    await screen.findByText('服务运行正常')
    await user.type(screen.getByLabelText('个人访问令牌'), 'bad-token')
    await user.click(screen.getByRole('button', { name: '进入会话' }))

    const alert = await screen.findByRole('alert')
    expect(alert).toHaveTextContent('UNAUTHORIZED')
    expect(alert).toHaveTextContent('访问令牌缺失或无效')
    expect(alert).toHaveTextContent('req_unauthorized_1')
    expect(screen.getByLabelText('个人访问令牌')).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: '退出令牌' })).not.toBeInTheDocument()
  })

  it('空列表支持新建会话并将新会话置顶选中', async () => {
    const created = {
      conversation_id: 'conv_new',
      title: '新会话',
      created_at: '2026-12-18T03:10:00Z',
      updated_at: '2026-12-18T03:10:00Z',
    }
    const fetchMock = routeFetch((url, init) => {
      if (url === '/health') {
        return jsonResponse(healthOk)
      }
      if (url === '/api/conversations' && init?.method === 'GET') {
        return jsonResponse({ items: [] })
      }
      if (url === '/api/conversations' && init?.method === 'POST') {
        expect(authHeader(init)).toBe('Bearer secret-token')
        return jsonResponse(created, 201)
      }
      throw new Error(`未预期的请求：${url}`)
    })
    const user = userEvent.setup()

    render(<App />)

    await screen.findByText('服务运行正常')
    await user.type(screen.getByLabelText('个人访问令牌'), 'secret-token')
    await user.click(screen.getByRole('button', { name: '进入会话' }))

    expect(await screen.findByText('暂无会话，点击新建会话开始')).toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: '新建会话' }))

    expect(await screen.findByRole('heading', { name: '新会话' })).toBeInTheDocument()
    expect(screen.getByRole('button', { name: /新会话/ })).toBeInTheDocument()
    const postCall = fetchMock.mock.calls.find(
      ([, init]) => init?.method === 'POST',
    )
    expect(postCall?.[0]).toBe('/api/conversations')
  })

  it('刷新列表失败后可通过重试恢复', async () => {
    let listCallCount = 0
    routeFetch((url, init) => {
      if (url === '/health') {
        return jsonResponse(healthOk)
      }
      if (url === '/api/conversations' && init?.method === 'GET') {
        listCallCount += 1
        if (listCallCount === 1) {
          return jsonResponse({ items: [conversationA] })
        }
        if (listCallCount === 2) {
          return Promise.reject(new TypeError('Failed to fetch'))
        }
        return jsonResponse({ items: [conversationA, conversationB] })
      }
      throw new Error(`未预期的请求：${url}`)
    })
    const user = userEvent.setup()

    render(<App />)

    await screen.findByText('服务运行正常')
    await user.type(screen.getByLabelText('个人访问令牌'), 'secret-token')
    await user.click(screen.getByRole('button', { name: '进入会话' }))
    await screen.findByRole('button', { name: /终端联调/ })

    await user.click(screen.getByRole('button', { name: '刷新' }))

    const alert = await screen.findByRole('alert')
    expect(alert).toHaveTextContent('无法连接服务端')
    await user.click(within(alert).getByRole('button', { name: '重试' }))

    expect(await screen.findByRole('button', { name: /网页会话/ })).toBeInTheDocument()
  })

  it('退出令牌后清除会话并返回令牌输入页', async () => {
    routeFetch((url, init) => {
      if (url === '/health') {
        return jsonResponse(healthOk)
      }
      if (url === '/api/conversations' && init?.method === 'GET') {
        return jsonResponse({ items: [conversationA] })
      }
      throw new Error(`未预期的请求：${url}`)
    })
    const user = userEvent.setup()

    render(<App />)

    await screen.findByText('服务运行正常')
    await user.type(screen.getByLabelText('个人访问令牌'), 'secret-token')
    await user.click(screen.getByRole('button', { name: '进入会话' }))
    await screen.findByRole('button', { name: /终端联调/ })

    await user.click(screen.getByRole('button', { name: '退出令牌' }))

    expect(screen.getByLabelText('个人访问令牌')).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: /终端联调/ })).not.toBeInTheDocument()
    expect(screen.queryByRole('button', { name: '退出令牌' })).not.toBeInTheDocument()
  })

  it('工作区请求返回 401 时清除令牌并要求重新输入', async () => {
    let listCallCount = 0
    routeFetch((url, init) => {
      if (url === '/health') {
        return jsonResponse(healthOk)
      }
      if (url === '/api/conversations' && init?.method === 'GET') {
        listCallCount += 1
        if (listCallCount === 1) {
          return jsonResponse({ items: [conversationA] })
        }
        return jsonResponse(
          {
            error: {
              code: 'UNAUTHORIZED',
              message: '访问令牌缺失或无效',
              request_id: 'req_expired_2',
            },
          },
          401,
        )
      }
      throw new Error(`未预期的请求：${url}`)
    })
    const user = userEvent.setup()

    render(<App />)

    await screen.findByText('服务运行正常')
    await user.type(screen.getByLabelText('个人访问令牌'), 'secret-token')
    await user.click(screen.getByRole('button', { name: '进入会话' }))
    await screen.findByRole('button', { name: /终端联调/ })

    await user.click(screen.getByRole('button', { name: '刷新' }))

    const alert = await screen.findByRole('alert')
    expect(alert).toHaveTextContent('登录状态已失效')
    expect(alert).toHaveTextContent('req_expired_2')
    expect(screen.getByLabelText('个人访问令牌')).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: '退出令牌' })).not.toBeInTheDocument()
  })
})
