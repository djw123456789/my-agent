import { describe, expect, it, vi } from 'vitest'
import { createConversation, listConversations } from './conversations'
import { ApiError } from './http'

function jsonResponse(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { 'Content-Type': 'application/json' },
  })
}

const conversation = {
  conversation_id: 'conv_1',
  title: '终端联调',
  created_at: '2026-12-18T03:00:00Z',
  updated_at: '2026-12-18T03:05:00Z',
}

describe('会话 API 客户端', () => {
  it('获取会话列表时附加 Bearer 令牌并解析 items', async () => {
    const fetchMock = vi
      .fn<typeof fetch>()
      .mockResolvedValue(jsonResponse({ items: [conversation] }))
    vi.stubGlobal('fetch', fetchMock)

    const items = await listConversations('secret-token')

    expect(items).toEqual([conversation])
    expect(fetchMock).toHaveBeenCalledWith(
      '/api/conversations',
      expect.objectContaining({
        method: 'GET',
        headers: expect.objectContaining({
          Accept: 'application/json',
          Authorization: 'Bearer secret-token',
        }),
      }),
    )
  })

  it('创建会话时发送 POST 请求且不携带请求体', async () => {
    const fetchMock = vi
      .fn<typeof fetch>()
      .mockResolvedValue(jsonResponse(conversation, 201))
    vi.stubGlobal('fetch', fetchMock)

    const created = await createConversation('secret-token')

    expect(created).toEqual(conversation)
    const init = fetchMock.mock.calls[0][1]
    expect(init?.method).toBe('POST')
    expect(init?.body).toBeUndefined()
    const headers = init?.headers as Record<string, string> | undefined
    expect(headers?.Authorization).toBe('Bearer secret-token')
  })

  it('将统一错误响应解析为包含请求 ID 的 ApiError', async () => {
    vi.stubGlobal(
      'fetch',
      vi.fn<typeof fetch>().mockResolvedValue(
        jsonResponse(
          {
            error: {
              code: 'UNAUTHORIZED',
              message: '访问令牌缺失或无效',
              request_id: 'req_unauthorized_1',
            },
          },
          401,
        ),
      ),
    )

    const error = await listConversations('bad-token').catch((reason: unknown) => reason)

    expect(error).toBeInstanceOf(ApiError)
    expect(error).toMatchObject({
      status: 401,
      code: 'UNAUTHORIZED',
      message: '访问令牌缺失或无效',
      requestId: 'req_unauthorized_1',
    })
  })

  it('代理返回非 JSON 的 502 时提示确认后端已启动', async () => {
    vi.stubGlobal(
      'fetch',
      vi.fn<typeof fetch>().mockResolvedValue(
        new Response('Bad Gateway', {
          status: 502,
          headers: { 'Content-Type': 'text/plain' },
        }),
      ),
    )

    const error = await listConversations('secret-token').catch((reason: unknown) => reason)

    expect(error).toBeInstanceOf(ApiError)
    expect(error).toMatchObject({ status: 502, code: 'HTTP_ERROR' })
    expect((error as ApiError).message).toContain('HTTP 502')
    expect((error as ApiError).message).toContain('后端')
  })

  it('网络异常时返回可读的连接失败提示', async () => {
    vi.stubGlobal(
      'fetch',
      vi.fn<typeof fetch>().mockRejectedValue(new TypeError('Failed to fetch')),
    )

    await expect(listConversations('secret-token')).rejects.toThrow(
      '无法连接服务端，请确认后端已启动并可通过开发代理访问。',
    )
  })

  it('2xx 响应不是有效 JSON 时抛出结构错误', async () => {
    vi.stubGlobal(
      'fetch',
      vi.fn<typeof fetch>().mockResolvedValue(
        new Response('<html>not json</html>', {
          status: 200,
          headers: { 'Content-Type': 'text/html' },
        }),
      ),
    )

    await expect(listConversations('secret-token')).rejects.toThrow(
      '服务端响应不是有效的 JSON。',
    )
  })

  it('会话列表响应缺字段时抛出结构错误', async () => {
    vi.stubGlobal(
      'fetch',
      vi.fn<typeof fetch>().mockResolvedValue(
        jsonResponse({ items: [{ conversation_id: 'conv_1' }] }),
      ),
    )

    await expect(listConversations('secret-token')).rejects.toThrow(
      '服务端响应格式不符合会话列表接口约定。',
    )
  })

  it('创建会话响应缺字段时抛出结构错误', async () => {
    vi.stubGlobal(
      'fetch',
      vi.fn<typeof fetch>().mockResolvedValue(jsonResponse({ conversation_id: '' }, 201)),
    )

    await expect(createConversation('secret-token')).rejects.toThrow(
      '服务端响应格式不符合创建会话接口约定。',
    )
  })
})
