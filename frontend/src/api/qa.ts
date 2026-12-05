/**
 * 问答 API（Q1 / Q2）
 * 对齐 docs/前后端接口对齐标准.md §三 Q1-Q2 + §四 SSE 协议：
 *   - streamAnswer 走 fetch + ReadableStream（严禁 EventSource，因接口是 POST + JSON body）
 *   - 按 \n\n 分割 buffer，事件类型从 event: 行读取，data: 行 JSON.parse
 *   - 30s 无数据自动断开 + 3 次重连（仅网络错误，done/error 不重连）
 */
import { api, streamAnswer, type StreamHandlers } from './client'
import type { QueryRequest, SyncQAResponse } from '../types/api'

/** Q1 · POST /api/qa/stream —— SSE 流式问答（推荐 UI 首选） */
export function stream(request: QueryRequest, handlers: StreamHandlers): Promise<void> {
  return streamAnswer(request, handlers)
}

/** Q2 · POST /api/qa/sync —— 同步问答（一次性返回，UI 体验劣于 stream） */
export function sync(request: QueryRequest): Promise<SyncQAResponse> {
  return api.answerSync(request)
}

export const qa = { stream, sync }
export type { StreamHandlers }
