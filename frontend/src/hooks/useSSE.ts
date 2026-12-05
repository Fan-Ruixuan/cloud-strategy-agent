/**
 * useSSE —— POST + fetch + ReadableStream 的 SSE 流式问答 hook
 * 对齐 docs/前后端接口对齐标准.md §四 SSE 协议 + §七.2 useSSE 最小封装
 *
 * 强制要求（已由底层 streamAnswer 实现）：
 *   - 禁用 EventSource（接口是 POST + JSON body）
 *   - 按 \n\n 分割 buffer，event: 行取事件类型，data: 行 JSON.parse
 *   - 30s 无数据自动断开 + 3 次重连（仅网络错误；done/error 不重连）
 *   - 重连时 query 不变（避免重复 answer 片段）
 */
import { useCallback, useEffect, useRef, useState } from 'react'
import { streamAnswer } from '../api/client'
import { describeError, showToast } from '../lib/toast'
import type { QueryRequest, SSEEventType } from '../types/api'

export interface UseSSEOptions {
  /** 收到任意事件（已 JSON.parse data 载荷） */
  onEvent?: (event: SSEEventType, payload: unknown) => void
  /** 流正常结束（收到 done 或 read 完成） */
  onComplete?: () => void
  /** 流异常结束（HTTP 错误、网络断开、30s 超时、error 事件） */
  onError?: (err: Error) => void
  /** 是否在异常时自动 toast（默认 true） */
  silent?: boolean
}

export interface UseSSEResult {
  /** 发起一次流式问答；同一时刻只允许一个活跃流，重复调用会先 cancel 旧流 */
  send: (query: string, topK?: number) => Promise<void>
  /** 主动中断当前流（用户点"停止生成"） */
  cancel: () => void
  /** 是否正在流式中 */
  isStreaming: boolean
  /** 当前重试次数（0=未重试） */
  retryCount: number
}

export function useSSE(options: UseSSEOptions = {}): UseSSEResult {
  const { onEvent, onComplete, onError, silent = false } = options
  const [isStreaming, setIsStreaming] = useState(false)
  const [retryCount, setRetryCount] = useState(0)

  // 用 ref 存最新的回调，避免 send 闭包陈旧
  const onEventRef = useRef(onEvent)
  const onCompleteRef = useRef(onComplete)
  const onErrorRef = useRef(onError)
  const silentRef = useRef(silent)
  useEffect(() => { onEventRef.current = onEvent }, [onEvent])
  useEffect(() => { onCompleteRef.current = onComplete }, [onComplete])
  useEffect(() => { onErrorRef.current = onError }, [onError])
  useEffect(() => { silentRef.current = silent }, [silent])

  const abortRef = useRef<AbortController | null>(null)

  const send = useCallback(async (query: string, topK?: number) => {
    // 已有活跃流则先中断（避免并发请求污染状态）
    abortRef.current?.abort()
    const controller = new AbortController()
    abortRef.current = controller

    const request: QueryRequest = { query, top_k: topK ?? null }
    setIsStreaming(true)
    setRetryCount(0)

    try {
      await streamAnswer(request, {
        signal: controller.signal,
        onEvent: (event, payload) => onEventRef.current?.(event, payload),
        onComplete: () => {
          setIsStreaming(false)
          setRetryCount(0)
          onCompleteRef.current?.()
        },
        onError: (err) => {
          // 用户主动 abort 不视为错误
          if (controller.signal.aborted && !err.message.includes('30 秒')) {
            setIsStreaming(false)
            return
          }
          setIsStreaming(false)
          if (!silentRef.current) showToast.error(describeError(err))
          onErrorRef.current?.(err)
        },
      })
    } catch (err) {
      setIsStreaming(false)
      const error = err instanceof Error ? err : new Error(String(err))
      if (!silentRef.current) showToast.error(describeError(error))
      onErrorRef.current?.(error)
    }
  }, [])

  const cancel = useCallback(() => {
    abortRef.current?.abort()
    setIsStreaming(false)
  }, [])

  // 卸载时中断，避免内存泄漏
  useEffect(() => () => abortRef.current?.abort(), [])

  return { send, cancel, isStreaming, retryCount }
}
