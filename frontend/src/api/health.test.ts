import { describe, expect, it, vi } from 'vitest'
import { fetchHealth } from './health'

describe('fetchHealth', () => {
  it('2xx 且字段合法时返回健康数据', async () => {
    const fetchMock = vi.fn<typeof fetch>().mockResolvedValue(
      new Response(JSON.stringify({ status: 'ok', version: '0.1.0' }), { status: 200 }),
    )
    vi.stubGlobal('fetch', fetchMock)

    await expect(fetchHealth()).resolves.toEqual({ status: 'ok', version: '0.1.0' })
  })

  it('非 2xx 响应转为可读错误', async () => {
    vi.stubGlobal(
      'fetch',
      vi.fn<typeof fetch>().mockResolvedValue(new Response('boom', { status: 502 })),
    )

    await expect(fetchHealth()).rejects.toThrow('服务端返回异常状态（HTTP 502）。')
  })

  it('响应不是有效 JSON 时转为可读错误', async () => {
    vi.stubGlobal(
      'fetch',
      vi.fn<typeof fetch>().mockResolvedValue(new Response('<html>hello</html>', { status: 200 })),
    )

    await expect(fetchHealth()).rejects.toThrow('服务端响应不是有效的 JSON。')
  })

  it('响应缺少必填字段时转为可读错误', async () => {
    vi.stubGlobal(
      'fetch',
      vi
        .fn<typeof fetch>()
        .mockResolvedValue(new Response(JSON.stringify({ status: 'ok' }), { status: 200 })),
    )

    await expect(fetchHealth()).rejects.toThrow('服务端响应格式不符合健康检查接口约定。')
  })

  it('网络异常时提示检查后端与开发代理', async () => {
    vi.stubGlobal(
      'fetch',
      vi.fn<typeof fetch>().mockRejectedValue(new TypeError('Failed to fetch')),
    )

    await expect(fetchHealth()).rejects.toThrow(
      '无法连接服务端，请确认后端已启动并可通过开发代理访问。',
    )
  })
})
