/**
 * 活动 API（A1 / A2）
 * 对齐 docs/前后端接口对齐标准.md §三 A1-A2：
 *   - create (POST form) / list (GET query)
 *   - create 使用 application/x-www-form-urlencoded（channels[] 多值同 key 重复传）
 */
import { api } from './client'
import type { Activity } from '../types/api'

export interface CreateActivityParams {
  name: string                       // 必填，1~120 字
  activity_id?: string               // 不传则后端生成 uuid 12 位
  goal?: string
  activity_type?: string             // 默认 "运营活动"
  target_audience?: string
  channels?: string[]                // 多值同 key 重复传
}

/** A1 · POST /api/activity/create （application/x-www-form-urlencoded） */
export function create(params: CreateActivityParams): Promise<Activity> {
  return api.createActivity(params)
}

/** A2 · GET /api/activity/list?page=&pageSize= */
export function list(page = 1, pageSize = 15): Promise<Activity[]> {
  return api.activities(page, pageSize)
}

export const activity = { create, list }
