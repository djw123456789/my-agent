import { act, renderHook, waitFor } from '@testing-library/react'
import { describe, expect, it, vi } from 'vitest'
import { useHealthCheck } from './useHealthCheck'

const healthOk = { status: 'ok', version: '0.1.0' }

function jsonResponse(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { 'Content-Type': 'application/json' },
  })
}

describe('useHealthCheck', () => {
  it('初始为加载中，健康检查成功后返回健康数据', async () => {
    const fetchMock = vi.fn<typeof fetch>(async () => jsonResponse(healthOk))
    vi.stubGlobal('fetch', fetchMock)

    const { result } = renderHook(() => useHealthCheck())

    expect(result.current.healthState).toEqual({ kind: 'loading' })
    await waitFor(() => {
      expect(result.current.healthState).toEqual({ kind: 'success', health: healthOk })
    })
    expect(fetchMock).toHaveBeenCalledTimes(1)
    expect(fetchMock.mock.calls[0][0]).toBe('/health')
    expect(fetchMock.mock.calls[0][1]?.signal).toBeDefined()
  })

  it('健康检查连接失败进入错误态并展示可读提示', async () => {
    vi.stubGlobal(
      'fetch',
      vi.fn<typeof fetch>(async () => {
        throw new TypeError('Failed to fetch')
      }),
    )

    const { result } = renderHook(() => useHealthCheck())

    await waitFor(() => {
      expect(result.current.healthState).toEqual({
        kind: 'error',
        message: '无法连接服务端，请确认后端已启动并可通过开发代理访问。',
      })
    })
  })

  it('重试时先回到加载中并再次发起健康检查', async () => {
    let calls = 0
    const fetchMock = vi.fn<typeof fetch>(async () => {
      calls += 1
      if (calls === 1) {
        throw new TypeError('Failed to fetch')
      }
      return jsonResponse(healthOk)
    })
    vi.stubGlobal('fetch', fetchMock)

    const { result } = renderHook(() => useHealthCheck())
    await waitFor(() => {
      expect(result.current.healthState.kind).toBe('error')
    })

    act(() => {
      result.current.retryHealth()
    })

    expect(result.current.healthState).toEqual({ kind: 'loading' })
    await waitFor(() => {
      expect(result.current.healthState).toEqual({ kind: 'success', health: healthOk })
    })
    expect(fetchMock).toHaveBeenCalledTimes(2)
  })

  it('组件卸载时中止在途的健康检查请求', async () => {
    let signal: AbortSignal | undefined
    vi.stubGlobal(
      'fetch',
      vi.fn<typeof fetch>((_input, init) => {
        signal = init?.signal ?? undefined
        return new Promise<Response>(() => {})
      }),
    )

    const { unmount } = renderHook(() => useHealthCheck())
    await waitFor(() => {
      expect(signal).toBeDefined()
    })
    expect(signal?.aborted).toBe(false)

    unmount()
    expect(signal?.aborted).toBe(true)
  })
})
