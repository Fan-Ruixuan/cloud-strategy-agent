export interface QueryRequest {
  query: string
  top_k?: number | null
}

export interface Reference {
  chunk_id: string
  source: string
  source_type: 'text' | 'image'
  chunk_type: 'parent' | 'child'
  score: number
  page_content: string
}

export interface SyncQAResponse {
  answer: string
  references: Reference[]
  error: string | null
  finished: boolean
}

export type SSEEventType = 'retrieval' | 'thinking' | 'content' | 'done' | 'error'

// 解析 fetch SSE 原始文本后的事件对象（event: 行 + data: 行）
export interface SSEEventPacket {
  event: SSEEventType
  data: string // data 行原始字符串，前端需 JSON.parse()
}

// JSON.parse 之后的 data 载荷（discriminated union 写法，TS 6.0 可直接类型守卫）
export type SSEPayload =
  | { event: 'retrieval' | 'done'; references: Reference[] }
  | { event: 'thinking' | 'error'; message: string }
  | { event: 'content'; text: string }

// 对齐前端技术栈 §一 ChatMessage：用于 chatStore / 工作台消息渲染
export interface ChatMessage {
  id: string
  role: 'user' | 'assistant' | 'system'
  content: string                  // assistant: content 事件分片拼接
  status: 'pending' | 'streaming' | 'completed' | 'error'
  references?: Reference[]         // retrieval/done 事件拿到后回填
  errorMessage?: string            // error 事件 message
}

export type FileStatus =
  | 'pending'   // 上传成功，待解析
  | 'parsing'   // 解析中（Text/ImageProcessor）
  | 'chunked'   // 分块完成
  | 'embedding' // 向量化中
  | 'ready'     // 已入向量库，可被检索
  | 'failed'    // 失败，error 字段非空

export interface FileRecord {
  file_id: string
  name: string
  activity_id: string
  file_type: string
  source_type: 'text' | 'image'
  size_bytes: number
  upload_time: string
  parse_status: FileStatus
  chunk_count: number
  summary: string
  error: string | null
  raw_path: string
}

export interface BuildProgress {
  total_files: number
  completed_files: number
  current_file: string | null
  total_chunks: number
  completed_chunks: number
  phase: 'idle' | 'parsing' | 'chunking' | 'embedding' | 'saving' | 'done'
  error: string | null
  started_at: string | null
  finished_at: string | null
}

export interface KBStatus {
  activity_id: string
  files: FileRecord[]
  vector_indexed: number
  bm25_indexed: number
  build: BuildProgress
  updated_at: string | null
}

export interface UploadFileResponse {
  file_id: string
  name: string
  size_bytes: number
  file_type: string
  parse_status: FileRecord['parse_status']
  activity_id: string
  message: string
}

export interface BuildResponse {
  activity_id: string
  ok: boolean
  files_processed: number
  new_chunks: number
  vector_indexed: number
  bm25_indexed: number
  error: string | null
}

export interface Activity {
  activity_id: string
  name: string
  goal: string
  activity_type: string
  target_audience: string
  channels: string[]
  start_date: string | null
  end_date: string | null
  budget: number | null
  core_mechanism: string
  status: 'draft' | 'running' | 'closed'
  metrics: Record<string, unknown>
  review_conclusion: string
  created_at: string
  user_id: string
}

export interface HealthResponse {
  status: 'ok'
  app: string
  version: string
}
