/**
 * 知识库 API（H1~H5）
 * 对齐 docs/前后端接口对齐标准.md §三 H1-H5：
 *   - upload (POST multipart) / build (POST form) / status (GET) / files (GET) / delete (DELETE)
 *   - 所有请求强制携带 activity_id（默认 "default"）
 *   - 字段全部 snake_case，不做驼峰转换
 */
import { api } from './client'
import type { BuildResponse, FileRecord, KBStatus, UploadFileResponse } from '../types/api'

export const DEFAULT_ACTIVITY_ID = 'default'

export interface UploadOptions {
  activity_id?: string
  onProgress?: (loaded: number) => void
}

/** H1 · POST /api/knowledge-base/upload （multipart/form-data） */
export async function upload(files: File[], opts: UploadOptions = {}): Promise<UploadFileResponse[]> {
  const activity_id = opts.activity_id ?? DEFAULT_ACTIVITY_ID
  const result = await api.upload(files, activity_id)
  opts.onProgress?.(1)
  return result
}

/** H2 · POST /api/knowledge-base/build （application/x-www-form-urlencoded） */
export function build(activity_id: string = DEFAULT_ACTIVITY_ID): Promise<BuildResponse> {
  return api.build(activity_id)
}

/** H3 · GET /api/knowledge-base/status?activity_id= */
export function status(activity_id: string = DEFAULT_ACTIVITY_ID): Promise<KBStatus> {
  return api.status(activity_id)
}

/** H4 · GET /api/knowledge-base/files?activity_id=&page=&pageSize= */
export function files(
  activity_id: string = DEFAULT_ACTIVITY_ID,
  page = 1,
  pageSize = 15,
): Promise<FileRecord[]> {
  return api.files(activity_id, page, pageSize)
}

/** H5 · DELETE /api/knowledge-base/files/:name?activity_id= */
export function deleteFile(name: string, activity_id: string = DEFAULT_ACTIVITY_ID) {
  return api.deleteFile(name, activity_id)
}

/** 轮询 build 进度，直到 phase === 'done' 或超时；onUpdate 每次拿到最新 KBStatus。 */
export async function pollBuildStatus(
  activity_id: string,
  onUpdate: (status: KBStatus) => void,
  opts: { intervalMs?: number; timeoutMs?: number } = {},
): Promise<KBStatus> {
  const intervalMs = opts.intervalMs ?? 1500
  const timeoutMs = opts.timeoutMs ?? 5 * 60 * 1000 // 首次冷启动模型加载预留 5 分钟
  const start = Date.now()
  while (true) {
    const current = await api.status(activity_id)
    onUpdate(current)
    if (current.build.phase === 'done' || current.build.phase === 'idle') return current
    if (current.build.error) throw new Error(current.build.error)
    if (Date.now() - start > timeoutMs) throw new Error('知识库构建超时（5 分钟未完成），请重试')
    await new Promise((r) => setTimeout(r, intervalMs))
  }
}

export const kb = { upload, build, status, files, deleteFile, pollBuildStatus, DEFAULT_ACTIVITY_ID }
