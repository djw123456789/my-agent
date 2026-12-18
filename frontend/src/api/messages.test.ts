import { describe, expect, it, vi } from 'vitest'
import { ApiError } from './http'
import {
  listMessages,
  newClientMessageId,
  sendMessage,
  type SendMessageResponse,
} from './messages'

function jsonResponse(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { 'Content-Type': 'application/json' },
  })
}

const userMessage = {
  message_id: 'msg_u1',
  role: 'user',
  content: '你好',
  created_at: '2026-12-18T03:00:00Z',
}

const assistantMessage = {
  message_id: 'msg_a1',
  role: 'assistant',
  content: '你好，我是 My Agent。',
  created_at: '2026-12-18T03:00:01Z',
}

const sendPayload: SendMessageResponse = {
  request_id: 'req_send_1',
  conversation_id: 'conv_1',
  client_message_id: 'web_abc',
  replayed: false,
  user_message: {
    message_id: 'msg_u1',
    role: 'user',
    content: '你好',
    created_at: '2026-12-18T03:00:00Z',
  },
  reply: {
    message_id: 'msg_a1',
    role: 'assistant',
    content: '你好，我是 My Agent。',
    created_at: '2026-12-18T03:00:01Z',
  },
}

describe('消息 API 客户端', () => {
  it('获取消息历史时附加 Bearer 令牌并解析 items', async () => {
    const fetchMock = vi
      .fn<typeof fetch>()
      .mockResolvedValue(
        jsonResponse({ conversation_id: 'conv 1', items: [userMessage, assistantMessage] }),
      )
    vi.stubGlobal('fetch', fetchMock)

    const items = await listMessages('conv 1', 'secret-token')

    expect(items).toEqual([userMessage, assistantMessage])
    expect(fetchMock).toHaveBeenCalledWith(
      '/api/conversations/conv%201/messages',
      expect.objectContaining({
        method: 'GET',
        headers: expect.objectContaining({
          Accept: 'application/json',
          Authorization: 'Bearer secret-token',
        }),
      }),
    )
  })

  it('拒绝字段缺失或角色非法的消息历史响应', async () => {
    vi.stubGlobal(
      'fetch',
      vi.fn<typeof fetch>().mockResolvedValue(
        jsonResponse({
          conversation_id: 'conv_1',
          items: [{ ...userMessage, role: 'system' }],
        }),
      ),
    )

    await expect(listMessages('conv_1', 'secret-token')).rejects.toThrow(
      '服务端响应格式不符合消息列表接口约定。',
    )
  })

  it('发送消息时提交 client_message_id 与文本并解析同步回复', async () => {
    const fetchMock = vi
      .fn<typeof fetch>()
      .mockResolvedValue(jsonResponse(sendPayload, 200))
    vi.stubGlobal('fetch', fetchMock)

    const result = await sendMessage(
      'conv_1',
      { clientMessageId: 'web_abc', text: '你好' },
      'secret-token',
    )

    expect(result).toEqual(sendPayload)
    expect(fetchMock).toHaveBeenCalledWith(
      '/api/conversations/conv_1/messages',
      expect.objectContaining({
        method: 'POST',
        headers: expect.objectContaining({
          Accept: 'application/json',
          Authorization: 'Bearer secret-token',
          'Content-Type': 'application/json',
        }),
        body: JSON.stringify({ client_message_id: 'web_abc', text: '你好' }),
      }),
    )
  })

  it('将发送消息的业务错误解析为包含错误码与请求 ID 的 ApiError', async () => {
    vi.stubGlobal(
      'fetch',
      vi.fn<typeof fetch>().mockResolvedValue(
        jsonResponse(
          {
            error: {
              code: 'REPLY_TIMEOUT',
              message: '助手响应超时，请稍后重试',
              request_id: 'req_timeout_1',
            },
          },
          504,
        ),
      ),
    )

    const error = await sendMessage(
      'conv_1',
      { clientMessageId: 'web_abc', text: '你好' },
      'secret-token',
    ).catch((reason: unknown) => reason)

    expect(error).toBeInstanceOf(ApiError)
    expect(error).toMatchObject({
      status: 504,
      code: 'REPLY_TIMEOUT',
      message: '助手响应超时，请稍后重试',
      requestId: 'req_timeout_1',
    })
  })

  it('发送消息响应角色不匹配时抛出结构错误', async () => {
    vi.stubGlobal(
      'fetch',
      vi.fn<typeof fetch>().mockResolvedValue(
        jsonResponse({
          ...sendPayload,
          reply: { ...sendPayload.reply, role: 'user' },
        }),
      ),
    )

    await expect(
      sendMessage(
        'conv_1',
        { clientMessageId: 'web_abc', text: '你好' },
        'secret-token',
      ),
    ).rejects.toThrow('服务端响应格式不符合发送消息接口约定。')
  })

  it('生成符合后端正则约束且互不重复的客户端消息 ID', () => {
    const first = newClientMessageId()
    const second = newClientMessageId()

    expect(first).toMatch(/^web_[0-9a-f]{32}$/)
    expect(second).toMatch(/^web_[0-9a-f]{32}$/)
    expect(first).not.toBe(second)
    expect(first.length).toBeLessThanOrEqual(64)
  })
})
