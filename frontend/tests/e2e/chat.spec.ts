/// <reference lib="dom" />
import {
  test as base,
  expect,
  type ConsoleMessage,
  type Locator,
  type Page,
} from '@playwright/test'

// 须与 playwright.config.ts 中的 E2E_ACCESS_TOKEN 保持一致（仅本地/CI 临时 SQLite 后端使用）。
const E2E_TOKEN = 'e2e-playwright-token-20261221-9f4c2a7b'
const WRONG_TOKEN = 'e2e-wrong-token-20261221-00000000'
const MAX_INPUT_CHARS = 4000
const FIXED_REPLY_PREFIX = '【固定回复】已收到你的第 '

function fixedReply(turn: number, text: string): string {
  return `${FIXED_REPLY_PREFIX}${turn} 条消息：${text}`
}

function uniqueSuffix(): string {
  return `${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 6)}`
}

interface Gate {
  promise: Promise<void>
  release: () => void
}

/** 创建显式时序闸门，用 Promise 编排并发请求的挂起与放行。 */
function createGate(): Gate {
  let resolveGate: (() => void) | undefined
  const promise = new Promise<void>((resolve) => {
    resolveGate = resolve
  })
  return {
    promise,
    release: () => resolveGate?.(),
  }
}

interface RuntimeGuard {
  allowHttpStatus: (status: number) => void
}

function isAllowedHttpResourceError(text: string, allowedStatuses: Set<number>): boolean {
  const match = /Failed to load resource: the server responded with a status of (\d{3})/.exec(
    text,
  )
  return match !== null && allowedStatuses.has(Number(match[1]))
}

/**
 * 扩展 Playwright test：每个用例全程收集 pageerror 与 console.error，
 * 仅放行用例显式声明的预期 HTTP 资源错误（如 401/422/504）。
 */
const test = base.extend<{ runtimeGuard: RuntimeGuard }>({
  runtimeGuard: async ({ page }, provideRuntimeGuard) => {
    const pageErrors: string[] = []
    const consoleErrors: string[] = []
    const allowedStatuses = new Set<number>()

    page.on('pageerror', (error) => {
      pageErrors.push(error.message)
    })
    page.on('console', (message: ConsoleMessage) => {
      if (message.type() === 'error') {
        consoleErrors.push(message.text())
      }
    })

    await provideRuntimeGuard({
      allowHttpStatus: (status: number) => {
        allowedStatuses.add(status)
      },
    })

    expect(pageErrors, `存在未捕获页面异常：${pageErrors.join(' | ')}`).toEqual([])
    const unexpectedConsoleErrors = consoleErrors.filter(
      (text) => !isAllowedHttpResourceError(text, allowedStatuses),
    )
    expect(
      unexpectedConsoleErrors,
      `存在非预期控制台错误：${unexpectedConsoleErrors.join(' | ')}`,
    ).toEqual([])
  },
})

async function login(page: Page, token = E2E_TOKEN): Promise<void> {
  await page.goto('/')
  await expect(page.getByRole('heading', { name: '欢迎使用 My Agent' })).toBeVisible()
  await page.getByLabel('个人访问令牌').fill(token)
  await page.getByRole('button', { name: '进入会话' }).click()
  await expect(page.getByRole('complementary', { name: '会话栏' })).toBeVisible()
}

async function createNewConversation(page: Page): Promise<void> {
  const conversationItems = page.locator('.conversation-item')
  const beforeCount = await conversationItems.count()
  await page.getByRole('button', { name: '开启新对话' }).click()
  await expect(conversationItems).toHaveCount(beforeCount + 1)
  await expect(page.locator('.conversation-item[aria-pressed="true"]')).toHaveText('新会话')
  await expect(page.locator('.chat-title')).toHaveText('新会话')
  await expect(page.getByRole('heading', { name: '你好，有什么我能帮你的吗？' })).toBeVisible()
  await expect(page.locator('#message-input')).toBeEnabled()
}

async function sendMessage(
  page: Page,
  text: string,
  via: 'enter' | 'button' = 'enter',
): Promise<void> {
  const textarea = page.locator('#message-input')
  await expect(textarea).toBeEnabled()
  await textarea.fill(text)
  if (via === 'enter') {
    await textarea.press('Enter')
  } else {
    await page.getByRole('button', { name: '发送消息' }).click()
  }
}

function messageContents(page: Page, role: 'user' | 'assistant'): Locator {
  return page.locator(`.message-bubble[data-role="${role}"] .message-content`)
}

test('S1 登录与创建会话', async ({ page, runtimeGuard }) => {
  runtimeGuard.allowHttpStatus(401)

  await page.goto('/')
  await expect(page.getByRole('heading', { name: '欢迎使用 My Agent' })).toBeVisible()
  await expect(
    page.getByText('令牌仅保存在当前页面内存，刷新后需重新输入，不会写入浏览器存储。', {
      exact: true,
    }),
  ).toBeVisible()

  await page.getByLabel('个人访问令牌').fill(WRONG_TOKEN)
  await page.getByRole('button', { name: '进入会话' }).click()
  await expect(page.getByRole('alert')).toHaveText(
    /^\[UNAUTHORIZED\] 访问令牌缺失或无效（请求 ID：req_[A-Za-z0-9]+）$/,
  )
  await expect(page.getByRole('heading', { name: '欢迎使用 My Agent' })).toBeVisible()
  await expect(page.getByRole('complementary', { name: '会话栏' })).toHaveCount(0)

  await page.getByLabel('个人访问令牌').fill(E2E_TOKEN)
  await page.getByRole('button', { name: '进入会话' }).click()

  const sidebar = page.getByRole('complementary', { name: '会话栏' })
  await expect(sidebar).toBeVisible()
  await expect(page.getByRole('button', { name: '服务正常 v0.1.0' })).toBeVisible()
  await expect(sidebar.getByText('令牌仅保存在本页内存', { exact: true })).toBeVisible()

  await createNewConversation(page)
  await expect(page.getByText('输入消息开始与 My Agent 对话', { exact: true })).toBeVisible()
})

test('S2 发送消息与刷新后重新认证恢复历史', async ({ page }) => {
  await login(page)
  await createNewConversation(page)

  const text = `S2 历史恢复验证-${uniqueSuffix()}`
  const replyText = fixedReply(1, text)
  const postReached = createGate()
  const releasePost = createGate()
  let capturedClientMessageId = ''
  let capturedText = ''

  await page.route('**/api/conversations/*/messages', async (route) => {
    if (route.request().method() !== 'POST') {
      await route.continue()
      return
    }
    const payload = route.request().postDataJSON() as {
      client_message_id: string
      text: string
    }
    capturedClientMessageId = payload.client_message_id
    capturedText = payload.text
    postReached.release()
    await releasePost.promise
    await route.continue()
  })

  const textarea = page.locator('#message-input')
  const sendButton = page.getByRole('button', { name: '发送消息' })
  await sendMessage(page, text)
  await postReached.promise

  const pendingRow = page.locator('.message-row--pending')
  await expect(pendingRow.locator('.message-content')).toHaveText(text)
  await expect(pendingRow.locator('.message-state')).toHaveText('发送中…')
  await expect(page.getByRole('status')).toHaveText('正在思考…')
  await expect(textarea).toBeDisabled()
  await expect(sendButton).toBeDisabled()
  expect(capturedText).toBe(text)
  expect(capturedClientMessageId).toMatch(/^web_[0-9a-f]{32}$/)

  releasePost.release()
  await expect(page.locator('.message-row--pending')).toHaveCount(0)
  await expect(page.locator('.message-row')).toHaveCount(2)
  await expect(messageContents(page, 'user')).toHaveText([text])
  await expect(messageContents(page, 'assistant')).toHaveText([replyText])
  await expect(page.locator('.chat-title')).toHaveText(text)
  await expect(page.locator('.conversation-item[aria-pressed="true"]')).toHaveText(text)

  const storageBeforeReload = await page.evaluate(() => ({
    local: Object.keys(localStorage),
    session: Object.keys(sessionStorage),
  }))
  expect(storageBeforeReload).toEqual({ local: [], session: [] })
  expect(await page.context().cookies()).toEqual([])

  await page.reload()
  await expect(page.getByRole('heading', { name: '欢迎使用 My Agent' })).toBeVisible()
  await expect(page.getByLabel('个人访问令牌')).toHaveValue('')
  const storageAfterReload = await page.evaluate(() => ({
    local: Object.keys(localStorage),
    session: Object.keys(sessionStorage),
  }))
  expect(storageAfterReload).toEqual({ local: [], session: [] })
  expect(await page.context().cookies()).toEqual([])

  await page.getByLabel('个人访问令牌').fill(E2E_TOKEN)
  await page.getByRole('button', { name: '进入会话' }).click()
  await expect(page.getByRole('complementary', { name: '会话栏' })).toBeVisible()
  await expect(page.locator('.conversation-item[aria-pressed="true"]')).toHaveText(text)
  await expect(page.locator('.message-row')).toHaveCount(2)
  await expect(messageContents(page, 'user')).toHaveText([text])
  await expect(messageContents(page, 'assistant')).toHaveText([replyText])
})

test('S3a 超长消息失败后重新编辑并修改重发', async ({ page, runtimeGuard }) => {
  runtimeGuard.allowHttpStatus(422)

  await login(page)
  await createNewConversation(page)

  const longText = '长'.repeat(MAX_INPUT_CHARS + 1)
  await sendMessage(page, longText, 'button')

  await expect(page.locator('.message-row--pending .message-state')).toHaveText('发送失败')
  const errorBox = page.locator('.message-error')
  await expect(errorBox.locator('p')).toHaveText(
    /^\[INPUT_INVALID\] 消息长度不能超过 4000 个字符（请求 ID：req_[A-Za-z0-9]+）$/,
  )
  await expect(page.locator('.composer-note')).toContainText('上一条消息发送失败')
  const textarea = page.locator('#message-input')
  await expect(textarea).toBeDisabled()
  await expect(page.getByRole('button', { name: '发送消息' })).toBeDisabled()

  await page.getByRole('button', { name: '重新编辑' }).click()
  await expect(page.locator('.message-row--pending')).toHaveCount(0)
  await expect(page.locator('.message-error')).toHaveCount(0)
  await expect(textarea).toBeEnabled()
  await expect(textarea).toHaveValue(longText)
  await expect(page.getByRole('button', { name: '发送消息' })).toBeEnabled()

  const shortText = `S3a 编辑后重发-${uniqueSuffix()}`
  const replyText = fixedReply(1, shortText)
  await sendMessage(page, shortText, 'button')

  await expect(page.locator('.message-row')).toHaveCount(2)
  await expect(messageContents(page, 'user')).toHaveText([shortText])
  await expect(messageContents(page, 'assistant')).toHaveText([replyText])
  await expect(page.locator('.message-row--pending')).toHaveCount(0)
  await expect(page.locator('.message-error')).toHaveCount(0)
  await expect(page.getByRole('alert')).toHaveCount(0)
  await expect(page.locator('#message-input')).toHaveValue('')
  await expect(page.locator('.chat-title')).toHaveText(shortText)
  await expect(page.locator('.conversation-item[aria-pressed="true"]')).toHaveText(shortText)
})

test('S3b 超时失败后重试命中幂等重放', async ({ page, runtimeGuard }) => {
  runtimeGuard.allowHttpStatus(504)

  await login(page)
  await createNewConversation(page)

  const text = `S3b 幂等重试验证-${uniqueSuffix()}`
  const replyText = fixedReply(1, text)
  let postCount = 0
  let firstClientMessageId = ''
  let retryClientMessageId = ''
  let retryText = ''
  let firstUserMessageId = ''
  let firstAssistantMessageId = ''

  await page.route('**/api/conversations/*/messages', async (route) => {
    const request = route.request()
    if (request.method() !== 'POST') {
      await route.continue()
      return
    }
    postCount += 1
    const payload = request.postDataJSON() as {
      client_message_id: string
      text: string
    }
    if (postCount === 1) {
      firstClientMessageId = payload.client_message_id
      const response = await route.fetch()
      const body = (await response.json()) as {
        replayed: boolean
        user_message: { message_id: string; content: string }
        reply: { message_id: string; content: string }
      }
      expect(response.status()).toBe(200)
      expect(body.replayed).toBe(false)
      expect(body.user_message.content).toBe(text)
      expect(body.reply.content).toBe(replyText)
      firstUserMessageId = body.user_message.message_id
      firstAssistantMessageId = body.reply.message_id
      await route.fulfill({
        status: 504,
        contentType: 'application/json',
        body: JSON.stringify({
          error: {
            code: 'REPLY_TIMEOUT',
            message: '助手响应超时，请稍后重试',
            request_id: 'req_e2e504000000000',
          },
        }),
      })
      return
    }
    retryClientMessageId = payload.client_message_id
    retryText = payload.text
    await route.continue()
  })

  await sendMessage(page, text)
  await expect(page.locator('.message-row--pending .message-state')).toHaveText('发送失败')
  await expect(page.locator('.message-error p')).toHaveText(
    '[REPLY_TIMEOUT] 助手响应超时，请稍后重试（请求 ID：req_e2e504000000000）',
  )
  const textarea = page.locator('#message-input')
  await expect(textarea).toBeDisabled()
  await expect(page.getByRole('button', { name: '发送消息' })).toBeDisabled()
  expect(firstClientMessageId).toMatch(/^web_[0-9a-f]{32}$/)
  expect(firstUserMessageId).not.toBe('')
  expect(firstAssistantMessageId).not.toBe('')

  const retryResponsePromise = page.waitForResponse(
    (response) =>
      response.request().method() === 'POST' &&
      response.url().includes('/messages') &&
      response.status() === 200,
  )
  await page.getByRole('button', { name: '重试发送' }).click()
  const retryResponse = await retryResponsePromise
  const retryBody = (await retryResponse.json()) as {
    client_message_id: string
    replayed: boolean
    user_message: { message_id: string; content: string }
    reply: { message_id: string; content: string }
  }
  expect(retryClientMessageId).toBe(firstClientMessageId)
  expect(retryText).toBe(text)
  expect(retryBody.client_message_id).toBe(firstClientMessageId)
  expect(retryBody.replayed).toBe(true)
  expect(retryBody.user_message.message_id).toBe(firstUserMessageId)
  expect(retryBody.reply.message_id).toBe(firstAssistantMessageId)
  expect(retryBody.user_message.content).toBe(text)
  expect(retryBody.reply.content).toBe(replyText)

  await expect(page.locator('.message-row--pending')).toHaveCount(0)
  await expect(page.locator('.message-error')).toHaveCount(0)
  await expect(page.locator('.message-row')).toHaveCount(2)
  await expect(messageContents(page, 'user')).toHaveText([text])
  await expect(messageContents(page, 'assistant')).toHaveText([replyText])
  await expect(page.locator('.chat-title')).toHaveText(text)
  await expect(page.locator('.conversation-item[aria-pressed="true"]')).toHaveText(text)

  await page.getByRole('button', { name: '退出令牌' }).click()
  await expect(page.getByRole('heading', { name: '欢迎使用 My Agent' })).toBeVisible()
  await page.getByLabel('个人访问令牌').fill(E2E_TOKEN)
  await page.getByRole('button', { name: '进入会话' }).click()
  await expect(page.getByRole('complementary', { name: '会话栏' })).toBeVisible()
  await expect(page.locator('.conversation-item[aria-pressed="true"]')).toHaveText(text)
  await expect(page.locator('.message-row')).toHaveCount(2)
  await expect(messageContents(page, 'user')).toHaveText([text])
  await expect(messageContents(page, 'assistant')).toHaveText([replyText])
})
