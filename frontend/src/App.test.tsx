import { act, render, screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { describe, expect, it, vi } from 'vitest'
import App from './App'

const healthOk = { status: 'ok', version: '0.1.0' }

function jsonResponse(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { 'Content-Type': 'application/json' },
  })
}

function requestUrl(input: RequestInfo | URL): string {
  return typeof input === 'string' ? input : input instanceof URL ? input.toString() : input.url
}

function requestMethod(init?: RequestInit): string {
  return (init?.method ?? 'GET').toUpperCase()
}

function authHeader(init?: RequestInit): string | null {
  const headers = init?.headers as Record<string, string> | undefined
  return headers?.Authorization ?? null
}

function parseBody(init?: RequestInit): Record<string, unknown> {
  return typeof init?.body === 'string'
    ? (JSON.parse(init.body) as Record<string, unknown>)
    : {}
}

function conversation(id: string, title: string, updatedAt: string) {
  return { conversation_id: id, title, created_at: updatedAt, updated_at: updatedAt }
}

function message(
  messageId: string,
  role: 'user' | 'assistant',
  content: string,
  createdAt = new Date().toISOString(),
) {
  return { message_id: messageId, role, content, created_at: createdAt }
}

function stubFetch(
  handler: (url: string, init?: RequestInit) => Promise<Response> | Response,
) {
  const fetchMock = vi.fn<typeof fetch>(async (input, init) => handler(requestUrl(input), init))
  vi.stubGlobal('fetch', fetchMock)
  return fetchMock
}

function deferredResponse() {
  let resolve!: (response: Response) => void
  const promise = new Promise<Response>((resolver) => {
    resolve = resolver
  })
  return { promise, resolve }
}

async function login(user: ReturnType<typeof userEvent.setup>, token = 'secret-token') {
  const input = await screen.findByLabelText('个人访问令牌')
  await user.type(input, token)
  await user.click(screen.getByRole('button', { name: '进入会话' }))
}

describe('网页端聊天界面', () => {
  it('健康检查成功后展示密码框令牌页且不写浏览器存储', async () => {
    const setItemSpy = vi.spyOn(Storage.prototype, 'setItem')
    const fetchMock = stubFetch((url) => {
      if (url === '/health') {
        return jsonResponse(healthOk)
      }
      throw new Error(`unexpected ${url}`)
    })
    const user = userEvent.setup()

    render(<App />)
    expect(screen.getByRole('status')).toHaveTextContent('正在检查服务状态')

    const input = await screen.findByLabelText('个人访问令牌')
    expect(input).toHaveAttribute('type', 'password')
    expect(input).toHaveAttribute('autocomplete', 'off')
    await user.type(input, 'secret-token')
    expect(setItemSpy).not.toHaveBeenCalled()
    expect(fetchMock.mock.calls[0][0]).toBe('/health')
  })

  it('健康检查连接失败后展示错误并可点击重试恢复', async () => {
    let healthCalls = 0
    stubFetch((url) => {
      if (url !== '/health') {
        throw new Error(`unexpected ${url}`)
      }
      healthCalls += 1
      if (healthCalls === 1) {
        return Promise.reject(new TypeError('Failed to fetch'))
      }
      return jsonResponse(healthOk)
    })
    const user = userEvent.setup()

    render(<App />)
    const alert = await screen.findByRole('alert')
    expect(alert).toHaveTextContent('无法连接服务')
    expect(document.querySelector('.status-card img.brand-logo')).toHaveAttribute(
      'src',
      '/my-agent-fox.png',
    )
    await user.click(screen.getByRole('button', { name: '重试' }))
    await screen.findByLabelText('个人访问令牌')
    expect(healthCalls).toBe(2)
  })

  it('错误令牌返回 401 时展示错误码与请求 ID 并停留输入页', async () => {
    stubFetch((url, init) => {
      if (url === '/health') {
        return jsonResponse(healthOk)
      }
      if (url === '/api/conversations' && requestMethod(init) === 'GET') {
        expect(authHeader(init)).toBe('Bearer wrong-token')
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
      }
      throw new Error(`unexpected ${url}`)
    })
    const user = userEvent.setup()

    render(<App />)
    await login(user, 'wrong-token')

    const alert = await screen.findByRole('alert')
    expect(alert).toHaveTextContent('[UNAUTHORIZED]')
    expect(alert).toHaveTextContent('访问令牌缺失或无效')
    expect(alert).toHaveTextContent('req_unauthorized_1')
    expect(screen.getByLabelText('个人访问令牌')).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: '开启新对话' })).not.toBeInTheDocument()
  })

  it('正确令牌加载分组会话列表与选中会话历史且令牌仅存内存', async () => {
    const setItemSpy = vi.spyOn(Storage.prototype, 'setItem')
    const todayIso = new Date().toISOString()
    const yesterdayIso = new Date(Date.now() - 24 * 60 * 60 * 1000).toISOString()
    const convA = conversation('conv_a', '终端联调', todayIso)
    const convB = conversation('conv_b', '网页会话', yesterdayIso)
    const history = [
      message('msg_u1', 'user', '历史提问'),
      message('msg_a1', 'assistant', '历史回复'),
    ]
    const fetchMock = stubFetch((url, init) => {
      if (url === '/health') {
        return jsonResponse(healthOk)
      }
      if (url === '/api/conversations' && requestMethod(init) === 'GET') {
        expect(authHeader(init)).toBe('Bearer secret-token')
        return jsonResponse({ items: [convA, convB] })
      }
      if (url === '/api/conversations/conv_a/messages' && requestMethod(init) === 'GET') {
        return jsonResponse({ conversation_id: 'conv_a', items: history })
      }
      throw new Error(`unexpected ${url}`)
    })
    const user = userEvent.setup()

    render(<App />)
    await login(user)

    await screen.findByText('历史回复')
    expect(screen.getByText('历史提问')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: '终端联调' })).toHaveAttribute(
      'aria-pressed',
      'true',
    )
    expect(screen.getByRole('button', { name: '网页会话' })).toHaveAttribute(
      'aria-pressed',
      'false',
    )
    expect(screen.getByText('今天')).toBeInTheDocument()
    expect(screen.getByText('昨天')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: /服务正常/ })).toHaveTextContent('0.1.0')

    const messageCall = fetchMock.mock.calls.find(
      ([input]) => requestUrl(input) === '/api/conversations/conv_a/messages',
    )
    expect(messageCall).toBeTruthy()
    expect(authHeader(messageCall?.[1])).toBe('Bearer secret-token')
    expect(setItemSpy).not.toHaveBeenCalled()
  })

  it('空列表输入消息时自动创建会话并通过回车发送', async () => {
    const created = conversation('conv_new', '新会话', new Date().toISOString())
    let listCalls = 0
    const sendBodies: Record<string, unknown>[] = []
    stubFetch((url, init) => {
      if (url === '/health') {
        return jsonResponse(healthOk)
      }
      if (url === '/api/conversations' && requestMethod(init) === 'GET') {
        listCalls += 1
        return jsonResponse({ items: listCalls === 1 ? [] : [created] })
      }
      if (url === '/api/conversations' && requestMethod(init) === 'POST') {
        return jsonResponse(created, 201)
      }
      if (url === '/api/conversations/conv_new/messages' && requestMethod(init) === 'POST') {
        const body = parseBody(init)
        sendBodies.push(body)
        return jsonResponse({
          request_id: 'req_send_1',
          conversation_id: 'conv_new',
          client_message_id: body.client_message_id,
          replayed: false,
          user_message: message('msg_u1', 'user', String(body.text)),
          reply: message('msg_a1', 'assistant', '固定回复：你好'),
        })
      }
      throw new Error(`unexpected ${url}`)
    })
    const user = userEvent.setup()

    render(<App />)
    await login(user)

    await screen.findByText('你好，有什么我能帮你的吗？')
    const input = screen.getByLabelText('消息输入框')
    await user.type(input, '你好{enter}')

    await screen.findByText('固定回复：你好')
    expect(sendBodies).toHaveLength(1)
    expect(sendBodies[0]).toMatchObject({ text: '你好' })
    expect(String(sendBodies[0].client_message_id)).toMatch(/^web_[0-9a-f]{32}$/)
    await screen.findByRole('button', { name: '新会话' })
    expect(screen.getByRole('button', { name: '新会话' })).toHaveAttribute(
      'aria-pressed',
      'true',
    )
    expect(screen.getByLabelText('消息输入框')).toHaveValue('')
  })

  it('在已有会话中发送消息并展示固定回复', async () => {
    const convA = conversation('conv_a', '终端联调', new Date().toISOString())
    const sendBodies: Record<string, unknown>[] = []
    stubFetch((url, init) => {
      if (url === '/health') {
        return jsonResponse(healthOk)
      }
      if (url === '/api/conversations' && requestMethod(init) === 'GET') {
        return jsonResponse({ items: [convA] })
      }
      if (url === '/api/conversations/conv_a/messages' && requestMethod(init) === 'GET') {
        return jsonResponse({ conversation_id: 'conv_a', items: [] })
      }
      if (url === '/api/conversations/conv_a/messages' && requestMethod(init) === 'POST') {
        const body = parseBody(init)
        sendBodies.push(body)
        expect(authHeader(init)).toBe('Bearer secret-token')
        return jsonResponse({
          request_id: 'req_send_1',
          conversation_id: 'conv_a',
          client_message_id: body.client_message_id,
          replayed: false,
          user_message: message('msg_u1', 'user', String(body.text)),
          reply: message('msg_a1', 'assistant', '收到：测试消息'),
        })
      }
      throw new Error(`unexpected ${url}`)
    })
    const user = userEvent.setup()

    render(<App />)
    await login(user)
    await screen.findByText('你好，有什么我能帮你的吗？')
    const input = screen.getByLabelText('消息输入框')
    await user.type(input, '测试消息')
    await user.click(screen.getByRole('button', { name: '发送消息' }))

    await screen.findByText('收到：测试消息')
    expect(screen.getByText('测试消息')).toBeInTheDocument()
    expect(sendBodies).toHaveLength(1)
    expect(sendBodies[0]).toMatchObject({ text: '测试消息' })
    expect(String(sendBodies[0].client_message_id)).toMatch(/^web_[0-9a-f]{32}$/)
    expect(input).toHaveValue('')
  })

  it('等待回复期间显示正在思考并禁用重复提交', async () => {
    const convA = conversation('conv_a', '终端联调', new Date().toISOString())
    const pending = deferredResponse()
    let sentBody: Record<string, unknown> | null = null
    stubFetch((url, init) => {
      if (url === '/health') {
        return jsonResponse(healthOk)
      }
      if (url === '/api/conversations' && requestMethod(init) === 'GET') {
        return jsonResponse({ items: [convA] })
      }
      if (url === '/api/conversations/conv_a/messages' && requestMethod(init) === 'GET') {
        return jsonResponse({ conversation_id: 'conv_a', items: [] })
      }
      if (url === '/api/conversations/conv_a/messages' && requestMethod(init) === 'POST') {
        sentBody = parseBody(init)
        return pending.promise
      }
      throw new Error(`unexpected ${url}`)
    })
    const user = userEvent.setup()

    render(<App />)
    await login(user)
    await screen.findByText('你好，有什么我能帮你的吗？')
    await user.type(screen.getByLabelText('消息输入框'), '等待回复')
    await user.click(screen.getByRole('button', { name: '发送消息' }))

    await screen.findByText('正在思考…')
    expect(screen.getByLabelText('消息输入框')).toBeDisabled()
    expect(screen.getByRole('button', { name: '发送消息' })).toBeDisabled()

    await act(async () => {
      pending.resolve(
        jsonResponse({
          request_id: 'req_send_1',
          conversation_id: 'conv_a',
          client_message_id: sentBody?.client_message_id,
          replayed: false,
          user_message: message('msg_u1', 'user', String(sentBody?.text)),
          reply: message('msg_a1', 'assistant', '回复完成'),
        }),
      )
    })

    await screen.findByText('回复完成')
    expect(screen.queryByText('正在思考…')).not.toBeInTheDocument()
    expect(screen.getByLabelText('消息输入框')).not.toBeDisabled()
  })

  it('发送失败保留消息并在重试时复用同一 client_message_id', async () => {
    const convA = conversation('conv_a', '终端联调', new Date().toISOString())
    const bodies: Record<string, unknown>[] = []
    stubFetch((url, init) => {
      if (url === '/health') {
        return jsonResponse(healthOk)
      }
      if (url === '/api/conversations' && requestMethod(init) === 'GET') {
        return jsonResponse({ items: [convA] })
      }
      if (url === '/api/conversations/conv_a/messages' && requestMethod(init) === 'GET') {
        return jsonResponse({ conversation_id: 'conv_a', items: [] })
      }
      if (url === '/api/conversations/conv_a/messages' && requestMethod(init) === 'POST') {
        const body = parseBody(init)
        bodies.push(body)
        if (bodies.length === 1) {
          return jsonResponse(
            {
              error: {
                code: 'REPLY_TIMEOUT',
                message: '助手响应超时，请稍后重试',
                request_id: 'req_timeout_1',
              },
            },
            504,
          )
        }
        return jsonResponse({
          request_id: 'req_send_2',
          conversation_id: 'conv_a',
          client_message_id: body.client_message_id,
          replayed: true,
          user_message: message('msg_u1', 'user', String(body.text)),
          reply: message('msg_a1', 'assistant', '重试成功回复'),
        })
      }
      throw new Error(`unexpected ${url}`)
    })
    const user = userEvent.setup()

    render(<App />)
    await login(user)
    await screen.findByText('你好，有什么我能帮你的吗？')
    await user.type(screen.getByLabelText('消息输入框'), '失败重试消息')
    await user.click(screen.getByRole('button', { name: '发送消息' }))

    const alert = await screen.findByRole('alert')
    expect(alert).toHaveTextContent('[REPLY_TIMEOUT]')
    expect(alert).toHaveTextContent('req_timeout_1')
    expect(screen.getByText('失败重试消息')).toBeInTheDocument()
    expect(screen.getByLabelText('消息输入框')).toBeDisabled()

    await user.click(screen.getByRole('button', { name: '重试发送' }))

    await screen.findByText('重试成功回复')
    expect(bodies).toHaveLength(2)
    expect(bodies[1].client_message_id).toBe(bodies[0].client_message_id)
    expect(bodies[1].text).toBe('失败重试消息')
    expect(screen.queryByRole('alert')).not.toBeInTheDocument()
  })

  it('发送 4001 字符返回 422 后可重新编辑，修改后使用新 client_message_id 发送', async () => {
    const convA = conversation('conv_a', '终端联调', new Date().toISOString())
    const overlongText = 'a'.repeat(4001)
    const bodies: Record<string, unknown>[] = []
    stubFetch((url, init) => {
      if (url === '/health') {
        return jsonResponse(healthOk)
      }
      if (url === '/api/conversations' && requestMethod(init) === 'GET') {
        return jsonResponse({ items: [convA] })
      }
      if (url === '/api/conversations/conv_a/messages' && requestMethod(init) === 'GET') {
        return jsonResponse({ conversation_id: 'conv_a', items: [] })
      }
      if (url === '/api/conversations/conv_a/messages' && requestMethod(init) === 'POST') {
        const body = parseBody(init)
        bodies.push(body)
        if (String(body.text).length > 4000) {
          return jsonResponse(
            {
              error: {
                code: 'INPUT_INVALID',
                message: '请求参数不合法',
                request_id: 'req_422_overlong',
              },
            },
            422,
          )
        }
        return jsonResponse({
          request_id: 'req_send_fixed',
          conversation_id: 'conv_a',
          client_message_id: body.client_message_id,
          replayed: false,
          user_message: message('msg_u_fixed', 'user', String(body.text)),
          reply: message('msg_a_fixed', 'assistant', '修改后发送成功'),
        })
      }
      throw new Error(`unexpected ${url}`)
    })
    const user = userEvent.setup()

    render(<App />)
    await login(user)
    await screen.findByText('你好，有什么我能帮你的吗？')

    const input = screen.getByLabelText('消息输入框')
    await user.click(input)
    await user.paste(overlongText)
    await user.click(screen.getByRole('button', { name: '发送消息' }))

    const alert = await screen.findByRole('alert')
    expect(alert).toHaveTextContent('[INPUT_INVALID]')
    expect(alert).toHaveTextContent('req_422_overlong')
    expect(screen.getByLabelText('消息输入框')).toBeDisabled()

    await user.click(screen.getByRole('button', { name: '重新编辑' }))

    const restoredInput = screen.getByLabelText('消息输入框')
    expect(restoredInput).not.toBeDisabled()
    expect(restoredInput).toHaveValue(overlongText)
    expect(screen.queryByRole('alert')).not.toBeInTheDocument()

    await user.clear(restoredInput)
    await user.type(restoredInput, '缩短后的合法消息')
    await user.click(screen.getByRole('button', { name: '发送消息' }))

    await screen.findByText('修改后发送成功')
    expect(bodies).toHaveLength(2)
    expect(bodies[0].text).toBe(overlongText)
    expect(bodies[1].text).toBe('缩短后的合法消息')
    expect(String(bodies[1].client_message_id)).toMatch(/^web_[0-9a-f]{32}$/)
    expect(bodies[1].client_message_id).not.toBe(bodies[0].client_message_id)
  })

  it('重新编辑后未修改文本直接重发时复用原 client_message_id', async () => {
    const convA = conversation('conv_a', '终端联调', new Date().toISOString())
    const bodies: Record<string, unknown>[] = []
    stubFetch((url, init) => {
      if (url === '/health') {
        return jsonResponse(healthOk)
      }
      if (url === '/api/conversations' && requestMethod(init) === 'GET') {
        return jsonResponse({ items: [convA] })
      }
      if (url === '/api/conversations/conv_a/messages' && requestMethod(init) === 'GET') {
        return jsonResponse({ conversation_id: 'conv_a', items: [] })
      }
      if (url === '/api/conversations/conv_a/messages' && requestMethod(init) === 'POST') {
        const body = parseBody(init)
        bodies.push(body)
        if (bodies.length === 1) {
          return jsonResponse(
            {
              error: {
                code: 'REPLY_TIMEOUT',
                message: '助手响应超时，请稍后重试',
                request_id: 'req_timeout_edit',
              },
            },
            504,
          )
        }
        return jsonResponse({
          request_id: 'req_replay_edit',
          conversation_id: 'conv_a',
          client_message_id: body.client_message_id,
          replayed: true,
          user_message: message('msg_u1', 'user', String(body.text)),
          reply: message('msg_a1', 'assistant', '原文重发幂等回复'),
        })
      }
      throw new Error(`unexpected ${url}`)
    })
    const user = userEvent.setup()

    render(<App />)
    await login(user)
    await screen.findByText('你好，有什么我能帮你的吗？')

    await user.type(screen.getByLabelText('消息输入框'), '原文未改动消息')
    await user.click(screen.getByRole('button', { name: '发送消息' }))
    await screen.findByRole('alert')

    await user.click(screen.getByRole('button', { name: '重新编辑' }))
    const restoredInput = screen.getByLabelText('消息输入框')
    expect(restoredInput).not.toBeDisabled()
    expect(restoredInput).toHaveValue('原文未改动消息')

    await user.click(screen.getByRole('button', { name: '发送消息' }))

    await screen.findByText('原文重发幂等回复')
    expect(bodies).toHaveLength(2)
    expect(bodies[1].text).toBe('原文未改动消息')
    expect(bodies[1].client_message_id).toBe(bodies[0].client_message_id)

    await user.type(screen.getByLabelText('消息输入框'), '原文未改动消息')
    await user.click(screen.getByRole('button', { name: '发送消息' }))
    await vi.waitFor(() => {
      expect(bodies).toHaveLength(3)
    })
    expect(bodies[2].client_message_id).not.toBe(bodies[0].client_message_id)
  })

  it('发送失败后点击放弃可清除失败状态并用新 client_message_id 发送消息', async () => {
    const convA = conversation('conv_a', '终端联调', new Date().toISOString())
    const bodies: Record<string, unknown>[] = []
    stubFetch((url, init) => {
      if (url === '/health') {
        return jsonResponse(healthOk)
      }
      if (url === '/api/conversations' && requestMethod(init) === 'GET') {
        return jsonResponse({ items: [convA] })
      }
      if (url === '/api/conversations/conv_a/messages' && requestMethod(init) === 'GET') {
        return jsonResponse({ conversation_id: 'conv_a', items: [] })
      }
      if (url === '/api/conversations/conv_a/messages' && requestMethod(init) === 'POST') {
        const body = parseBody(init)
        bodies.push(body)
        if (bodies.length === 1) {
          return jsonResponse(
            {
              error: {
                code: 'INPUT_INVALID',
                message: '请求参数不合法',
                request_id: 'req_422_discard',
              },
            },
            422,
          )
        }
        return jsonResponse({
          request_id: 'req_after_discard',
          conversation_id: 'conv_a',
          client_message_id: body.client_message_id,
          replayed: false,
          user_message: message('msg_u2', 'user', String(body.text)),
          reply: message('msg_a2', 'assistant', '放弃后发送成功'),
        })
      }
      throw new Error(`unexpected ${url}`)
    })
    const user = userEvent.setup()

    render(<App />)
    await login(user)
    await screen.findByText('你好，有什么我能帮你的吗？')

    await user.type(screen.getByLabelText('消息输入框'), '准备放弃的失败消息')
    await user.click(screen.getByRole('button', { name: '发送消息' }))
    await screen.findByRole('alert')

    await user.click(screen.getByRole('button', { name: '放弃' }))

    const unlockedInput = screen.getByLabelText('消息输入框')
    expect(unlockedInput).not.toBeDisabled()
    expect(unlockedInput).toHaveValue('')
    expect(screen.queryByRole('alert')).not.toBeInTheDocument()
    expect(screen.queryByText('准备放弃的失败消息')).not.toBeInTheDocument()

    await user.type(unlockedInput, '准备放弃的失败消息')
    await user.click(screen.getByRole('button', { name: '发送消息' }))

    await screen.findByText('放弃后发送成功')
    expect(bodies).toHaveLength(2)
    expect(bodies[1].client_message_id).not.toBe(bodies[0].client_message_id)
  })

  it('切换会话后迟到回复按原会话更新，不串入当前会话', async () => {
    const convA = conversation('conv_a', '终端联调', new Date().toISOString())
    const convB = conversation('conv_b', '网页会话', new Date().toISOString())
    const convBHistory = [
      message('msg_b1', 'user', 'B 历史提问'),
      message('msg_b2', 'assistant', 'B 历史回复'),
    ]
    let aHistory = [message('msg_a_old', 'assistant', 'A 旧回复')]
    const pending = deferredResponse()
    let sentBody: Record<string, unknown> | null = null
    stubFetch((url, init) => {
      if (url === '/health') {
        return jsonResponse(healthOk)
      }
      if (url === '/api/conversations' && requestMethod(init) === 'GET') {
        return jsonResponse({ items: [convA, convB] })
      }
      if (url === '/api/conversations/conv_a/messages' && requestMethod(init) === 'GET') {
        return jsonResponse({ conversation_id: 'conv_a', items: aHistory })
      }
      if (url === '/api/conversations/conv_b/messages' && requestMethod(init) === 'GET') {
        return jsonResponse({ conversation_id: 'conv_b', items: convBHistory })
      }
      if (url === '/api/conversations/conv_a/messages' && requestMethod(init) === 'POST') {
        sentBody = parseBody(init)
        return pending.promise
      }
      throw new Error(`unexpected ${url}`)
    })
    const user = userEvent.setup()

    render(<App />)
    await login(user)
    await screen.findByText('A 旧回复')

    await user.type(screen.getByLabelText('消息输入框'), 'A 新消息')
    await user.click(screen.getByRole('button', { name: '发送消息' }))
    await screen.findByText('正在思考…')

    await user.click(screen.getByRole('button', { name: '网页会话' }))
    await screen.findByText('B 历史回复')
    expect(screen.queryByText('A 新消息')).not.toBeInTheDocument()

    await act(async () => {
      pending.resolve(
        jsonResponse({
          request_id: 'req_send_a',
          conversation_id: 'conv_a',
          client_message_id: sentBody?.client_message_id,
          replayed: false,
          user_message: message('msg_a_new_user', 'user', 'A 新消息'),
          reply: message('msg_a_new_reply', 'assistant', 'A 私有回复'),
        }),
      )
    })
    aHistory = [
      ...aHistory,
      message('msg_a_new_user', 'user', 'A 新消息'),
      message('msg_a_new_reply', 'assistant', 'A 私有回复'),
    ]

    expect(screen.queryByText('A 私有回复')).not.toBeInTheDocument()
    expect(screen.getByText('B 历史回复')).toBeInTheDocument()

    await user.click(screen.getByRole('button', { name: '终端联调' }))
    await screen.findByText('A 私有回复')
    expect(screen.queryByText('B 历史回复')).not.toBeInTheDocument()
  })

  it('发送中切到其他会话再切回，延迟返回的旧历史不会覆盖新回复且无重复', async () => {
    const convA = conversation('conv_a', '终端联调', new Date().toISOString())
    const convB = conversation('conv_b', '网页会话', new Date().toISOString())
    const oldHistoryA = [message('msg_a_old', 'assistant', 'A 初始历史回复')]
    const historyB = [message('msg_b_1', 'assistant', 'B 历史回复')]
    const pendingSend = deferredResponse()
    const delayedHistoryA = deferredResponse()
    let historyACalls = 0
    let sentBody: Record<string, unknown> | null = null

    stubFetch((url, init) => {
      if (url === '/health') {
        return jsonResponse(healthOk)
      }
      if (url === '/api/conversations' && requestMethod(init) === 'GET') {
        return jsonResponse({ items: [convA, convB] })
      }
      if (url === '/api/conversations/conv_a/messages' && requestMethod(init) === 'GET') {
        historyACalls += 1
        if (historyACalls === 1) {
          return jsonResponse({ conversation_id: 'conv_a', items: oldHistoryA })
        }
        if (historyACalls === 2) {
          return delayedHistoryA.promise
        }
        return jsonResponse({
          conversation_id: 'conv_a',
          items: [
            ...oldHistoryA,
            message('msg_a_new_user', 'user', 'A 待发提问'),
            message('msg_a_new_reply', 'assistant', 'A 新到回复'),
          ],
        })
      }
      if (url === '/api/conversations/conv_b/messages' && requestMethod(init) === 'GET') {
        return jsonResponse({ conversation_id: 'conv_b', items: historyB })
      }
      if (url === '/api/conversations/conv_a/messages' && requestMethod(init) === 'POST') {
        sentBody = parseBody(init)
        return pendingSend.promise
      }
      throw new Error(`unexpected ${url}`)
    })
    const user = userEvent.setup()

    render(<App />)
    await login(user)
    await screen.findByText('A 初始历史回复')

    await user.type(screen.getByLabelText('消息输入框'), 'A 待发提问')
    await user.click(screen.getByRole('button', { name: '发送消息' }))
    await screen.findByText('正在思考…')

    await user.click(screen.getByRole('button', { name: '网页会话' }))
    await screen.findByText('B 历史回复')

    await user.click(screen.getByRole('button', { name: '终端联调' }))
    expect(historyACalls).toBe(2)

    await act(async () => {
      pendingSend.resolve(
        jsonResponse({
          request_id: 'req_send_race',
          conversation_id: 'conv_a',
          client_message_id: sentBody?.client_message_id,
          replayed: false,
          user_message: message('msg_a_new_user', 'user', 'A 待发提问'),
          reply: message('msg_a_new_reply', 'assistant', 'A 新到回复'),
        }),
      )
    })
    await screen.findByText('A 新到回复')

    await act(async () => {
      delayedHistoryA.resolve(
        jsonResponse({
          conversation_id: 'conv_a',
          items: oldHistoryA,
        }),
      )
    })

    const list = screen.getByRole('list', { name: '消息记录' })
    const items = within(list).getAllByRole('listitem')
    expect(items).toHaveLength(3)
    expect(items[0]).toHaveTextContent('A 初始历史回复')
    expect(items[1]).toHaveTextContent('A 待发提问')
    expect(items[2]).toHaveTextContent('A 新到回复')

    await user.click(screen.getByRole('button', { name: '网页会话' }))
    await screen.findByText('B 历史回复')
    await user.click(screen.getByRole('button', { name: '终端联调' }))
    await screen.findByText('A 新到回复')
    expect(within(screen.getByRole('list', { name: '消息记录' })).getAllByRole('listitem')).toHaveLength(3)
  })

  it('消息历史加载失败时展示错误并可重试加载', async () => {
    const convA = conversation('conv_a', '终端联调', new Date().toISOString())
    let historyCalls = 0
    stubFetch((url, init) => {
      if (url === '/health') {
        return jsonResponse(healthOk)
      }
      if (url === '/api/conversations' && requestMethod(init) === 'GET') {
        return jsonResponse({ items: [convA] })
      }
      if (url === '/api/conversations/conv_a/messages' && requestMethod(init) === 'GET') {
        historyCalls += 1
        if (historyCalls === 1) {
          return Promise.reject(new TypeError('Failed to fetch'))
        }
        return jsonResponse({
          conversation_id: 'conv_a',
          items: [message('msg_u1', 'user', '恢复的历史')],
        })
      }
      throw new Error(`unexpected ${url}`)
    })
    const user = userEvent.setup()

    render(<App />)
    await login(user)

    const alert = await screen.findByRole('alert')
    expect(alert).toHaveTextContent('无法连接服务端')
    await user.click(within(alert).getByRole('button', { name: '重试' }))

    await screen.findByText('恢复的历史')
    expect(historyCalls).toBe(2)
  })

  it('刷新会话列表失败后可重试并更新列表', async () => {
    const convA = conversation('conv_a', '终端联调', new Date().toISOString())
    const convB = conversation('conv_b', '网页会话', new Date().toISOString())
    let listCalls = 0
    stubFetch((url, init) => {
      if (url === '/health') {
        return jsonResponse(healthOk)
      }
      if (url === '/api/conversations' && requestMethod(init) === 'GET') {
        listCalls += 1
        if (listCalls === 1) {
          return jsonResponse({ items: [convA] })
        }
        if (listCalls === 2) {
          return Promise.reject(new TypeError('Failed to fetch'))
        }
        return jsonResponse({ items: [convB, convA] })
      }
      if (url === '/api/conversations/conv_a/messages' && requestMethod(init) === 'GET') {
        return jsonResponse({ conversation_id: 'conv_a', items: [] })
      }
      throw new Error(`unexpected ${url}`)
    })
    const user = userEvent.setup()

    render(<App />)
    await login(user)
    await screen.findByText('你好，有什么我能帮你的吗？')

    await user.click(screen.getByRole('button', { name: '刷新会话' }))
    const alert = await screen.findByRole('alert')
    expect(alert).toHaveTextContent('无法连接服务端')
    await user.click(within(alert).getByRole('button', { name: '重试' }))

    await screen.findByRole('button', { name: '网页会话' })
    expect(screen.queryByRole('alert')).not.toBeInTheDocument()
  })

  it('工作区请求返回 401 时清除令牌并退回输入页', async () => {
    const convA = conversation('conv_a', '终端联调', new Date().toISOString())
    let listCalls = 0
    stubFetch((url, init) => {
      if (url === '/health') {
        return jsonResponse(healthOk)
      }
      if (url === '/api/conversations' && requestMethod(init) === 'GET') {
        listCalls += 1
        if (listCalls === 1) {
          return jsonResponse({ items: [convA] })
        }
        return jsonResponse(
          {
            error: {
              code: 'UNAUTHORIZED',
              message: '访问令牌缺失或无效',
              request_id: 'req_expired_1',
            },
          },
          401,
        )
      }
      if (url === '/api/conversations/conv_a/messages' && requestMethod(init) === 'GET') {
        return jsonResponse({ conversation_id: 'conv_a', items: [] })
      }
      throw new Error(`unexpected ${url}`)
    })
    const user = userEvent.setup()

    render(<App />)
    await login(user)
    await screen.findByText('你好，有什么我能帮你的吗？')

    await user.click(screen.getByRole('button', { name: '刷新会话' }))

    const alert = await screen.findByRole('alert')
    expect(alert).toHaveTextContent('登录状态已失效')
    expect(alert).toHaveTextContent('req_expired_1')
    expect(screen.getByLabelText('个人访问令牌')).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: '开启新对话' })).not.toBeInTheDocument()
  })

  it('点击开启新对话创建并选中新会话', async () => {
    const convA = conversation('conv_a', '终端联调', new Date().toISOString())
    const created = conversation('conv_new', '全新会话', new Date().toISOString())
    const fetchMock = stubFetch((url, init) => {
      if (url === '/health') {
        return jsonResponse(healthOk)
      }
      if (url === '/api/conversations' && requestMethod(init) === 'GET') {
        return jsonResponse({ items: [convA] })
      }
      if (url === '/api/conversations' && requestMethod(init) === 'POST') {
        expect(authHeader(init)).toBe('Bearer secret-token')
        return jsonResponse(created, 201)
      }
      if (url === '/api/conversations/conv_a/messages' && requestMethod(init) === 'GET') {
        return jsonResponse({
          conversation_id: 'conv_a',
          items: [message('msg_a1', 'assistant', '旧会话回复')],
        })
      }
      throw new Error(`unexpected ${url}`)
    })
    const user = userEvent.setup()

    render(<App />)
    await login(user)
    await screen.findByText('旧会话回复')

    await user.click(screen.getByRole('button', { name: '开启新对话' }))

    await screen.findByText('你好，有什么我能帮你的吗？')
    expect(screen.getByRole('button', { name: '全新会话' })).toHaveAttribute(
      'aria-pressed',
      'true',
    )
    expect(screen.getByLabelText('消息输入框')).not.toBeDisabled()
    expect(
      fetchMock.mock.calls.some(
        ([input]) => requestUrl(input) === '/api/conversations/conv_new/messages',
      ),
    ).toBe(false)
  })

  it('刷新会话列表请求延迟返回时不会覆盖期间新建并选中的会话', async () => {
    const convA = conversation('conv_a', '终端联调', new Date().toISOString())
    const created = conversation('conv_new', '新建会话', new Date().toISOString())
    const delayedRefresh = deferredResponse()
    let listCalls = 0

    stubFetch((url, init) => {
      if (url === '/health') {
        return jsonResponse(healthOk)
      }
      if (url === '/api/conversations' && requestMethod(init) === 'GET') {
        listCalls += 1
        if (listCalls === 1) {
          return jsonResponse({ items: [convA] })
        }
        return delayedRefresh.promise
      }
      if (url === '/api/conversations' && requestMethod(init) === 'POST') {
        return jsonResponse(created, 201)
      }
      if (url === '/api/conversations/conv_a/messages' && requestMethod(init) === 'GET') {
        return jsonResponse({
          conversation_id: 'conv_a',
          items: [message('msg_a1', 'assistant', '旧会话回复')],
        })
      }
      throw new Error(`unexpected ${url}`)
    })
    const user = userEvent.setup()

    render(<App />)
    await login(user)
    await screen.findByText('旧会话回复')

    await user.click(screen.getByRole('button', { name: '刷新会话' }))
    expect(listCalls).toBe(2)

    await user.click(screen.getByRole('button', { name: '开启新对话' }))
    await screen.findByText('你好，有什么我能帮你的吗？')
    expect(screen.getByRole('button', { name: '新建会话' })).toHaveAttribute(
      'aria-pressed',
      'true',
    )

    await act(async () => {
      delayedRefresh.resolve(jsonResponse({ items: [convA] }))
    })

    expect(screen.getByRole('button', { name: '新建会话' })).toHaveAttribute(
      'aria-pressed',
      'true',
    )
    expect(screen.getByRole('button', { name: '终端联调' })).toHaveAttribute(
      'aria-pressed',
      'false',
    )
    expect(screen.getByText('你好，有什么我能帮你的吗？')).toBeInTheDocument()
  })

  it('发送消息触发后台同步列表延迟返回时不会丢失期间新建的会话', async () => {
    const convA = conversation('conv_a', '终端联调', new Date().toISOString())
    const created = conversation('conv_new', '后台同步期间新建', new Date().toISOString())
    const delayedSync = deferredResponse()
    let listCalls = 0

    stubFetch((url, init) => {
      if (url === '/health') {
        return jsonResponse(healthOk)
      }
      if (url === '/api/conversations' && requestMethod(init) === 'GET') {
        listCalls += 1
        if (listCalls === 1) {
          return jsonResponse({ items: [convA] })
        }
        return delayedSync.promise
      }
      if (url === '/api/conversations' && requestMethod(init) === 'POST') {
        return jsonResponse(created, 201)
      }
      if (url === '/api/conversations/conv_a/messages' && requestMethod(init) === 'GET') {
        return jsonResponse({ conversation_id: 'conv_a', items: [] })
      }
      if (url === '/api/conversations/conv_a/messages' && requestMethod(init) === 'POST') {
        const body = parseBody(init)
        return jsonResponse({
          request_id: 'req_sync_race',
          conversation_id: 'conv_a',
          client_message_id: body.client_message_id,
          replayed: false,
          user_message: message('msg_u1', 'user', String(body.text)),
          reply: message('msg_a1', 'assistant', 'A 回复'),
        })
      }
      throw new Error(`unexpected ${url}`)
    })
    const user = userEvent.setup()

    render(<App />)
    await login(user)
    await screen.findByText('你好，有什么我能帮你的吗？')

    await user.type(screen.getByLabelText('消息输入框'), '触发后台同步')
    await user.click(screen.getByRole('button', { name: '发送消息' }))
    await screen.findByText('A 回复')
    expect(listCalls).toBe(2)

    await user.click(screen.getByRole('button', { name: '开启新对话' }))
    expect(screen.getByRole('button', { name: '后台同步期间新建' })).toHaveAttribute(
      'aria-pressed',
      'true',
    )

    await act(async () => {
      delayedSync.resolve(jsonResponse({ items: [convA] }))
    })

    expect(screen.getByRole('button', { name: '后台同步期间新建' })).toHaveAttribute(
      'aria-pressed',
      'true',
    )
    expect(screen.getByRole('button', { name: '终端联调' })).toBeInTheDocument()
  })

  it('退出令牌后清空工作区并回到输入页', async () => {
    const convA = conversation('conv_a', '终端联调', new Date().toISOString())
    stubFetch((url, init) => {
      if (url === '/health') {
        return jsonResponse(healthOk)
      }
      if (url === '/api/conversations' && requestMethod(init) === 'GET') {
        return jsonResponse({ items: [convA] })
      }
      if (url === '/api/conversations/conv_a/messages' && requestMethod(init) === 'GET') {
        return jsonResponse({
          conversation_id: 'conv_a',
          items: [message('msg_a1', 'assistant', '旧会话回复')],
        })
      }
      throw new Error(`unexpected ${url}`)
    })
    const user = userEvent.setup()

    render(<App />)
    await login(user)
    await screen.findByText('旧会话回复')

    await user.click(screen.getByRole('button', { name: '退出令牌' }))

    expect(screen.getByLabelText('个人访问令牌')).toHaveValue('')
    expect(screen.queryByText('旧会话回复')).not.toBeInTheDocument()
    expect(screen.queryByRole('button', { name: '开启新对话' })).not.toBeInTheDocument()
  })

  it('在状态页、令牌页、侧栏与空态展示专属品牌 Logo', async () => {
    stubFetch((url, init) => {
      if (url === '/health') {
        return jsonResponse(healthOk)
      }
      if (url === '/api/conversations' && requestMethod(init) === 'GET') {
        return jsonResponse({ items: [] })
      }
      throw new Error(`unexpected ${url}`)
    })
    const user = userEvent.setup()

    render(<App />)
    expect(document.querySelector('.status-card img.brand-logo')).toHaveAttribute(
      'src',
      '/my-agent-fox.png',
    )

    await screen.findByLabelText('个人访问令牌')
    expect(document.querySelector('.gate-card img.brand-logo')).toHaveAttribute(
      'src',
      '/my-agent-fox.png',
    )

    await login(user)
    await screen.findByText('你好，有什么我能帮你的吗？')

    const sidebar = screen.getByLabelText('会话栏')
    expect(sidebar.querySelector('img.brand-logo')).toHaveAttribute('src', '/my-agent-fox.png')
    expect(within(sidebar).queryByText('M')).not.toBeInTheDocument()
    expect(document.querySelector('.greeting img.brand-logo--hero')).toHaveAttribute(
      'src',
      '/my-agent-fox.png',
    )
    expect(screen.queryByText('✦')).not.toBeInTheDocument()
  })
})
