import { createHmac } from 'node:crypto'

export const SDK_VERSION = '0.1.0'

export type NotifyLevel = 'debug' | 'info' | 'warning' | 'error' | 'critical'
export type MessageFormat = 'text' | 'markdown'
export type WebhookAuthType = 'none' | 'hmac_sha256' | 'token_header' | 'token_query'

export interface ClientOptions {
  baseUrl: string
  token?: string
  endpointKey?: string
  endpointSecret?: string
  endpointAuthType?: WebhookAuthType
  timeoutMs?: number
  maxRetries?: number
  retryBackoffMs?: number
  failSilently?: boolean
  defaultTags?: string[]
  defaultLevel?: NotifyLevel
}

export interface SendOptions {
  title?: string
  level?: NotifyLevel
  format?: MessageFormat
  tags?: string[]
  url?: string
  imageUrl?: string
  channelIds?: number[]
  extra?: Record<string, unknown>
  sync?: boolean
  failSilently?: boolean
}

export interface WebhookOptions {
  endpointKey?: string
  secret?: string
  authType?: WebhookAuthType
  sync?: boolean
  failSilently?: boolean
}

export interface WatchTaskOptions {
  notifyOnSuccess?: boolean
  levelOnError?: NotifyLevel
  tags?: string[]
  rethrow?: boolean
}

export interface PushResponse {
  ok: boolean
  statusCode?: number
  messageId?: number
  status?: string
  matchedTargets: number
  raw: Record<string, unknown>
  error?: string
}

export class NasNotifyError extends Error {
  statusCode?: number
  responseBody?: string

  constructor(message: string, statusCode?: number, responseBody?: string) {
    super(message)
    this.name = 'NasNotifyError'
    this.statusCode = statusCode
    this.responseBody = responseBody
  }
}

function sleep(ms: number): Promise<void> {
  return new Promise((resolve) => setTimeout(resolve, ms))
}

export class NasNotifyClient {
  readonly baseUrl: string
  readonly token?: string
  readonly endpointKey?: string
  readonly endpointSecret?: string
  readonly endpointAuthType: WebhookAuthType
  readonly timeoutMs: number
  readonly maxRetries: number
  readonly retryBackoffMs: number
  readonly failSilently: boolean
  readonly defaultTags: string[]
  readonly defaultLevel: NotifyLevel

  constructor(options: ClientOptions) {
    if (!options?.baseUrl || !options.baseUrl.trim()) {
      throw new Error('baseUrl is required')
    }
    this.baseUrl = options.baseUrl.trim().replace(/\/+$/, '')
    this.token = options.token?.trim() || undefined
    this.endpointKey = options.endpointKey?.trim() || undefined
    this.endpointSecret = options.endpointSecret?.trim() || undefined
    this.endpointAuthType = options.endpointAuthType ?? 'hmac_sha256'
    this.timeoutMs = options.timeoutMs ?? 10000
    this.maxRetries = Math.max(0, options.maxRetries ?? 2)
    this.retryBackoffMs = Math.max(0, options.retryBackoffMs ?? 500)
    this.failSilently = Boolean(options.failSilently ?? false)
    this.defaultTags = [...(options.defaultTags ?? [])]
    this.defaultLevel = options.defaultLevel ?? 'info'
  }

  /**
   * Create a client from NAS_NOTIFY_URL / NAS_NOTIFY_TOKEN / NAS_NOTIFY_ENDPOINT_KEY / NAS_NOTIFY_ENDPOINT_SECRET.
   */
  static fromEnv(overrides: Partial<ClientOptions> = {}): NasNotifyClient {
    const baseUrl = overrides.baseUrl ?? process.env.NAS_NOTIFY_URL ?? ''
    if (!baseUrl) {
      throw new Error('Missing NAS_NOTIFY_URL environment variable or baseUrl option')
    }
    return new NasNotifyClient({
      baseUrl,
      token: overrides.token !== undefined ? overrides.token : process.env.NAS_NOTIFY_TOKEN,
      endpointKey: overrides.endpointKey !== undefined ? overrides.endpointKey : process.env.NAS_NOTIFY_ENDPOINT_KEY,
      endpointSecret:
        overrides.endpointSecret !== undefined ? overrides.endpointSecret : process.env.NAS_NOTIFY_ENDPOINT_SECRET,
      ...overrides,
    })
  }

  private mergeTags(tags?: string[]): string[] {
    const result = [...this.defaultTags]
    for (const tag of tags ?? []) {
      const clean = String(tag).trim()
      if (clean && !result.includes(clean)) {
        result.push(clean)
      }
    }
    return result
  }

  private async requestJson(
    url: string,
    bodyStr: string,
    headers: Record<string, string>,
    failSilentlyOverride?: boolean
  ): Promise<PushResponse> {
    const silent = failSilentlyOverride ?? this.failSilently
    const attempts = this.maxRetries + 1
    let lastError = 'unknown error'
    let lastStatus: number | undefined
    let lastBody: string | undefined

    for (let attempt = 1; attempt <= attempts; attempt++) {
      const controller = new AbortController()
      const timer = setTimeout(() => controller.abort(), this.timeoutMs)
      try {
        const resp = await fetch(url, {
          method: 'POST',
          headers,
          body: bodyStr,
          signal: controller.signal,
        })
        const text = await resp.text()
        let parsed: Record<string, unknown> = {}
        if (text) {
          try {
            const json = JSON.parse(text)
            if (json && typeof json === 'object' && !Array.isArray(json)) {
              parsed = json as Record<string, unknown>
            }
          } catch {
            parsed = { text }
          }
        }

        if (resp.ok) {
          return {
            ok: true,
            statusCode: resp.status,
            messageId: typeof parsed.message_id === 'number' ? parsed.message_id : undefined,
            status: typeof parsed.status === 'string' ? parsed.status : undefined,
            matchedTargets: typeof parsed.matched_targets === 'number' ? parsed.matched_targets : 0,
            raw: parsed,
          }
        }

        lastStatus = resp.status
        lastBody = text
        lastError = `HTTP ${resp.status}: ${text}`
        const retryable = resp.status === 429 || resp.status >= 500
        if (!retryable || attempt >= attempts) {
          break
        }
      } catch (err) {
        lastError = `Network error: ${err instanceof Error ? err.message : String(err)}`
        if (attempt >= attempts) {
          break
        }
      } finally {
        clearTimeout(timer)
      }

      const delay = this.retryBackoffMs * 2 ** (attempt - 1)
      if (delay > 0) {
        await sleep(delay)
      }
    }

    if (silent) {
      return {
        ok: false,
        statusCode: lastStatus,
        matchedTargets: 0,
        raw: lastBody ? { body: lastBody } : {},
        error: lastError,
      }
    }
    throw new NasNotifyError(lastError, lastStatus, lastBody)
  }

  /**
   * Send a notification via `/api/v1/push` (or fallback to `/hook/{endpointKey}` if only endpointKey is set).
   */
  async send(content: string, options: SendOptions = {}): Promise<PushResponse> {
    if (!this.token && this.endpointKey) {
      return this.sendWebhook(
        {
          title: options.title ?? '',
          content,
          level: options.level ?? this.defaultLevel,
          format: options.format ?? 'markdown',
          tags: this.mergeTags(options.tags),
          url: options.url ?? '',
          image_url: options.imageUrl ?? '',
          ...(options.extra ?? {}),
        },
        { sync: options.sync, failSilently: options.failSilently }
      )
    }

    if (!this.token) {
      const err = 'Either `token` or `endpointKey` must be configured'
      if (options.failSilently ?? this.failSilently) {
        return { ok: false, matchedTargets: 0, raw: {}, error: err }
      }
      throw new NasNotifyError(err)
    }

    const body = {
      title: options.title ?? '',
      content,
      level: options.level ?? this.defaultLevel,
      format: options.format ?? 'markdown',
      tags: this.mergeTags(options.tags),
      url: options.url ?? null,
      image_url: options.imageUrl ?? null,
      channel_ids: options.channelIds ?? null,
      extra: options.extra ?? {},
    }

    const targetUrl = `${this.baseUrl}/api/v1/push${options.sync ? '?sync=true' : ''}`
    return this.requestJson(
      targetUrl,
      JSON.stringify(body),
      {
        Authorization: `Bearer ${this.token}`,
        'Content-Type': 'application/json; charset=utf-8',
        'User-Agent': `nas-notify-js-sdk/${SDK_VERSION}`,
      },
      options.failSilently
    )
  }

  /**
   * Send an arbitrary JSON payload to `/hook/{endpointKey}` with optional HMAC-SHA256 / token auth.
   */
  async sendWebhook(payload: Record<string, unknown>, options: WebhookOptions = {}): Promise<PushResponse> {
    const epKey = (options.endpointKey ?? this.endpointKey ?? '').trim()
    if (!epKey) {
      const err = 'endpointKey is required for sendWebhook()'
      if (options.failSilently ?? this.failSilently) {
        return { ok: false, matchedTargets: 0, raw: {}, error: err }
      }
      throw new NasNotifyError(err)
    }

    const effSecret = options.secret !== undefined ? options.secret : this.endpointSecret
    const effAuth: WebhookAuthType = options.authType ?? (effSecret ? this.endpointAuthType : 'none')

    const params = new URLSearchParams()
    if (options.sync) params.set('sync', 'true')
    if (effSecret && effAuth === 'token_query') params.set('token', effSecret)

    const qs = params.toString()
    const targetUrl = `${this.baseUrl}/hook/${encodeURIComponent(epKey)}${qs ? `?${qs}` : ''}`
    const bodyStr = JSON.stringify(payload)

    const headers: Record<string, string> = {
      'Content-Type': 'application/json; charset=utf-8',
      'User-Agent': `nas-notify-js-sdk/${SDK_VERSION}`,
    }

    if (effSecret) {
      if (effAuth === 'hmac_sha256') {
        const sig = createHmac('sha256', effSecret).update(bodyStr, 'utf8').digest('hex')
        headers['X-Signature-256'] = `sha256=${sig}`
      } else if (effAuth === 'token_header') {
        headers['X-Webhook-Token'] = effSecret
      }
    }

    return this.requestJson(targetUrl, bodyStr, headers, options.failSilently)
  }

  debug(content: string, options: Omit<SendOptions, 'level'> = {}): Promise<PushResponse> {
    return this.send(content, { ...options, level: 'debug' })
  }

  info(content: string, options: Omit<SendOptions, 'level'> = {}): Promise<PushResponse> {
    return this.send(content, { ...options, level: 'info' })
  }

  warning(content: string, options: Omit<SendOptions, 'level'> = {}): Promise<PushResponse> {
    return this.send(content, { ...options, level: 'warning' })
  }

  error(content: string, options: Omit<SendOptions, 'level'> = {}): Promise<PushResponse> {
    return this.send(content, { ...options, level: 'error' })
  }

  critical(content: string, options: Omit<SendOptions, 'level'> = {}): Promise<PushResponse> {
    return this.send(content, { ...options, level: 'critical' })
  }

  /**
   * Report an Error object with formatted stack trace (silently ignores notification transport errors).
   */
  async notifyError(
    err: unknown,
    context: { title?: string; level?: NotifyLevel; tags?: string[] } = {}
  ): Promise<PushResponse> {
    const errorObj = err instanceof Error ? err : new Error(String(err))
    const stack = (errorObj.stack ?? errorObj.message).slice(0, 2000)
    return this.send(
      `**错误类型**: \`${errorObj.name}\`\n**信息**: ${errorObj.message}\n\n\`\`\`\n${stack}\n\`\`\``,
      {
        title: context.title ?? `应用异常: ${errorObj.name}`,
        level: context.level ?? 'error',
        tags: context.tags,
        failSilently: true,
      }
    )
  }

  /**
   * Wrap an async task: sends an alert with stack trace if it throws, and optionally reports elapsed duration on success.
   */
  async watchTask<T>(taskName: string, fn: () => Promise<T> | T, options: WatchTaskOptions = {}): Promise<T | undefined> {
    const start = Date.now()
    try {
      const result = await fn()
      if (options.notifyOnSuccess) {
        const elapsed = ((Date.now() - start) / 1000).toFixed(2)
        await this.send(`任务 **${taskName}** 已成功完成，总耗时 \`${elapsed}s\`。`, {
          title: `任务完成: ${taskName}`,
          level: 'info',
          tags: options.tags,
          failSilently: true,
        })
      }
      return result
    } catch (err) {
      const elapsed = ((Date.now() - start) / 1000).toFixed(2)
      const errorObj = err instanceof Error ? err : new Error(String(err))
      const stack = (errorObj.stack ?? errorObj.message).slice(0, 2000)
      await this.send(
        `任务 **${taskName}** 执行失败（耗时 ${elapsed}s）\n**异常**: \`${errorObj.name}: ${errorObj.message}\`\n\n\`\`\`\n${stack}\n\`\`\``,
        {
          title: `任务失败: ${taskName}`,
          level: options.levelOnError ?? 'error',
          tags: options.tags,
          failSilently: true,
        }
      )
      if (options.rethrow !== false) {
        throw err
      }
      return undefined
    }
  }
}

export default NasNotifyClient
