export class ApiError extends Error {
  status: number
  constructor(message: string, status: number) {
    super(message)
    this.status = status
  }
}

export function getStoredToken(): string | null {
  return localStorage.getItem('nn_token')
}

export function setStoredToken(token: string | null): void {
  if (token) {
    localStorage.setItem('nn_token', token)
  } else {
    localStorage.removeItem('nn_token')
  }
}

export async function apiRequest<T = any>(
  path: string,
  options: {
    method?: string
    body?: any
    auth?: boolean
  } = {}
): Promise<T> {
  const { method = 'GET', body, auth = true } = options
  const headers: Record<string, string> = {}

  if (body !== undefined) {
    headers['Content-Type'] = 'application/json'
  }
  if (auth) {
    const token = getStoredToken()
    if (token) {
      headers['Authorization'] = `Bearer ${token}`
    }
  }

  const resp = await fetch(path, {
    method,
    headers,
    body: body !== undefined ? JSON.stringify(body) : undefined,
  })

  if (resp.status === 204) {
    return undefined as T
  }

  let data: any = null
  const text = await resp.text()
  if (text) {
    try {
      data = JSON.parse(text)
    } catch {
      data = { detail: text }
    }
  }

  if (!resp.ok) {
    if (resp.status === 401 && auth) {
      setStoredToken(null)
    }
    const detail =
      typeof data?.detail === 'string'
        ? data.detail
        : Array.isArray(data?.detail)
          ? data.detail.map((d: any) => d.msg).join('; ')
          : `请求失败 (${resp.status})`
    throw new ApiError(detail, resp.status)
  }

  return data as T
}
