/**
 * 健康检查 API（S1）
 * 对齐 docs/前后端接口对齐标准.md §三 S1：
 *   - GET /api/health → { status: 'ok', app, version }
 *   - 不触发 BGE/Paddle 加载，启动/断线检测首选
 */
import { api } from './client'
import type { HealthResponse } from '../types/api'

/** S1 · GET /api/health */
export function health(): Promise<HealthResponse> {
  return api.health()
}

/** 后端是否在线（true=在线，false=离线）；不抛异常，便于 UI 做心跳指示 */
export async function isBackendOnline(): Promise<boolean> {
  try {
    await api.health()
    return true
  } catch {
    return false
  }
}

export const healthApi = { health, isBackendOnline }
