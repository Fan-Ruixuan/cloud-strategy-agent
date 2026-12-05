import { toast } from 'sonner'

/**
 * 全局 Toast 工具：所有页面统一从这里发起提示，避免散落的 setToast 状态机。
 * 对齐 docs/前后端接口对齐标准.md §九「全局错误捕获、Toast 提示、长任务超时处理」。
 */
export const showToast = {
  success: (msg: string) => toast.success(msg),
  error: (msg: string) => toast.error(msg),
  warning: (msg: string) => toast.warning(msg),
  info: (msg: string) => toast.info(msg),
  loading: (msg: string) => toast.loading(msg),
}

/**
 * 把任意 Promise 包成"自动 toast"形态：
 * - loading → 成功 success / 失败 error
 * - 返回原 Promise 的结果，错误继续向上抛（调用方仍可处理）
 */
export function withToast<T>(
  promise: Promise<T>,
  opts: { loading: string; success: (data: T) => string; error?: (err: Error) => string },
): Promise<T> {
  const id = showToast.loading(opts.loading)
  return promise.then(
    (data) => {
      toast.success(opts.success(data), { id })
      return data
    },
    (err) => {
      const msg = opts.error ? opts.error(err) : err instanceof Error ? err.message : String(err)
      toast.error(msg, { id })
      throw err
    },
  )
}

/** 把后端异常统一翻译成中文 toast 文案（兜底） */
export function describeError(err: unknown): string {
  if (err instanceof Error) {
    const msg = err.message
    if (msg.startsWith('HTTP 4')) return `请求异常：${msg}`
    if (msg.startsWith('HTTP 5')) return `服务异常：${msg}`
    if (msg.includes('Failed to fetch') || msg.includes('NetworkError')) return '无法连接到后端服务，请确认 main.py 已启动'
    return msg
  }
  return String(err)
}

/**
 * 安装全局未捕获异常 → toast 兜底。
 * 建议在 root 组件 useEffect 中调用一次。
 */
export function installGlobalErrorHandler() {
  if (typeof window === 'undefined') return
  window.addEventListener('unhandledrejection', (event) => {
    showToast.error(describeError(event.reason))
  })
  window.addEventListener('error', (event) => {
    if (event.error) showToast.error(describeError(event.error))
  })
}
