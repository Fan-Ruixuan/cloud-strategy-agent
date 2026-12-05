import type {
  Activity,
  BuildResponse,
  FileRecord,
  HealthResponse,
  KBStatus,
  QueryRequest,
  Reference,
  SSEEventType,
  SyncQAResponse,
  UploadFileResponse,
} from '../types/api'

const API_BASE = (import.meta.env.VITE_API_BASE_URL || '/api').replace(/\/$/, '')

async function fetchJson<T>(path: string, init: RequestInit = {}): Promise<T> {
  const response = await fetch(`${API_BASE}${path}`, init)
  if (!response.ok) {
    const raw = await response.text().catch(() => '')
    let detail = raw
    try {
      const parsed = JSON.parse(raw) as { detail?: string }
      detail = parsed.detail || raw
    } catch {
      // Keep the original response body.
    }
    throw new Error(detail || `服务异常（${response.status}）`)
  }
  return response.json() as Promise<T>
}

function formBody(values: Record<string, string | string[] | undefined>): URLSearchParams {
  const body = new URLSearchParams()
  Object.entries(values).forEach(([key, value]) => {
    if (value === undefined) return
    if (Array.isArray(value)) value.forEach((item) => body.append(key, item))
    else body.append(key, value)
  })
  return body
}

export interface StreamHandlers {
  onEvent: (event: SSEEventType, payload: unknown) => void
  onComplete?: () => void
  onError?: (error: Error) => void
  signal?: AbortSignal
}

const NO_DATA_TIMEOUT = 30_000
const MAX_ATTEMPTS = 3

export async function streamAnswer(request: QueryRequest, handlers: StreamHandlers): Promise<void> {
  for (let attempt = 1; attempt <= MAX_ATTEMPTS; attempt += 1) {
    const controller = new AbortController()
    const abortFromParent = () => controller.abort()
    handlers.signal?.addEventListener('abort', abortFromParent, { once: true })
    let timer: ReturnType<typeof setTimeout> | undefined
    let terminalEvent = false
    const resetTimer = () => {
      if (timer) clearTimeout(timer)
      timer = setTimeout(() => controller.abort('30 秒内未收到数据'), NO_DATA_TIMEOUT)
    }
    try {
      const response = await fetch(`${API_BASE}/qa/stream`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(request),
        signal: controller.signal,
      })
      if (!response.ok) throw new Error(`问答服务异常（${response.status}）`)
      if (!response.body) throw new Error('问答服务未返回数据流')

      const reader = response.body.getReader()
      const decoder = new TextDecoder('utf-8')
      let buffer = ''
      let errorEventMessage: string | undefined
      resetTimer()
      const processBlock = (block: string) => {
        let event: SSEEventType | undefined
        let data = ''
        block.split('\n').forEach((line) => {
          if (line.startsWith('event:')) event = line.slice(6).trim() as SSEEventType
          // SSE 规范：多行 data: 以 \n 连接（后端 sse-starlette 发单行 JSON，此处保持健壮）
          if (line.startsWith('data:')) data = data ? `${data}\n${line.slice(5).trim()}` : line.slice(5).trim()
        })
        if (!event) return
        let payload: unknown = undefined
        if (data) {
          try { payload = JSON.parse(data) } catch { /* data 非合法 JSON，payload 置空，事件仍按类型上抛 */ }
        }
        handlers.onEvent(event, payload)
        if (event === 'error') {
          terminalEvent = true
          errorEventMessage = (payload as { message?: string } | undefined)?.message || '生成失败'
        } else if (event === 'done') {
          terminalEvent = true
        }
      }

      while (true) {
        const { done, value } = await reader.read()
        if (done) break
        resetTimer()
        buffer += decoder.decode(value, { stream: true }).replace(/\r\n/g, '\n')
        const blocks = buffer.split('\n\n')
        buffer = blocks.pop() || ''
        blocks.filter(Boolean).forEach(processBlock)
      }
      if (buffer.trim()) processBlock(buffer)
      // error 事件视为异常终止 → 走 onError（不触发 onComplete 的 completeTask，避免失败任务被误标"已完成"）
      if (errorEventMessage) {
        handlers.onError?.(new Error(errorEventMessage))
      } else {
        handlers.onComplete?.()
      }
      return
    } catch (caught) {
      const error = caught instanceof Error ? caught : new Error(String(caught))
      if (handlers.signal?.aborted || terminalEvent || attempt === MAX_ATTEMPTS) {
        handlers.onError?.(error)
        return
      }
      await new Promise((resolve) => setTimeout(resolve, 600 * attempt))
    } finally {
      if (timer) clearTimeout(timer)
      handlers.signal?.removeEventListener('abort', abortFromParent)
    }
  }
}

export const api = {
  health: () => fetchJson<HealthResponse>('/health'),
  answerSync: (request: QueryRequest) => fetchJson<SyncQAResponse>('/qa/sync', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(request),
  }),
  upload: async (files: File[], activity_id: string) => {
    const body = new FormData()
    files.forEach((file) => body.append('files', file))
    body.append('activity_id', activity_id)
    return fetchJson<UploadFileResponse[]>('/knowledge-base/upload', { method: 'POST', body })
  },
  build: (activity_id: string) => fetchJson<BuildResponse>('/knowledge-base/build', {
    method: 'POST',
    headers: { 'Content-Type': 'application/x-www-form-urlencoded' },
    body: formBody({ activity_id }),
  }),
  status: (activity_id: string) => fetchJson<KBStatus>(`/knowledge-base/status?activity_id=${encodeURIComponent(activity_id)}`),
  files: (activity_id: string, page = 1, pageSize = 15) => fetchJson<FileRecord[]>(`/knowledge-base/files?${new URLSearchParams({ activity_id, page: String(page), pageSize: String(pageSize) })}`),
  deleteFile: (name: string, activity_id: string) => fetchJson<{ ok: boolean; message: string }>(`/knowledge-base/files/${encodeURIComponent(name)}?activity_id=${encodeURIComponent(activity_id)}`, { method: 'DELETE' }),
  createActivity: (values: { name: string; activity_id?: string; goal?: string; activity_type?: string; target_audience?: string; channels?: string[] }) => fetchJson<Activity>('/activity/create', {
    method: 'POST',
    headers: { 'Content-Type': 'application/x-www-form-urlencoded' },
    body: formBody(values),
  }),
  activities: (page = 1, pageSize = 15) => fetchJson<Activity[]>(`/activity/list?${new URLSearchParams({ page: String(page), pageSize: String(pageSize) })}`),
}

export type { Reference }
