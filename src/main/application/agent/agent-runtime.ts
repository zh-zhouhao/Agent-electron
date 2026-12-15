/**
 * Agent 运行时策略层。
 *
 * 1. 统一定义超时、重试、退避和取消行为。
 * 2. 业务编排只调用这些能力，不在每个模型或工具分支中重复实现。
 * 3. 通过 AgentError.retryable 区分瞬时故障和需要直接呈现给用户的永久故障。
 */
export const MAX_ROUNDS = 6
export const MEMORY_RECALL_LIMIT = 5
export const TOOL_TIMEOUT_MS = 10_000
export const TOOL_MAX_RETRIES = 2
export const LLM_MAX_RETRIES = 2
export const RETRY_BASE_DELAY_MS = 500
export const REFLECTION_ENABLED = true

export class AgentError extends Error {
  constructor(
    message: string,
    readonly retryable: boolean,
    readonly status?: number
  ) {
    super(message)
    this.name = 'AgentError'
  }
}

export function isRetryable(error: unknown): boolean {
  return error instanceof AgentError && error.retryable
}

export function sleep(ms: number, signal?: AbortSignal): Promise<void> {
  return new Promise((resolve, reject) => {
    const timer = setTimeout(resolve, ms)
    const onAbort = (): void => {
      clearTimeout(timer)
      reject(new AgentError('请求已取消', false))
    }
    if (!signal) return
    if (signal.aborted) {
      onAbort()
      return
    }
    signal.addEventListener('abort', onAbort, { once: true })
  })
}

export function withTimeout<T>(
  promise: Promise<T>,
  ms: number,
  label: string,
  signal?: AbortSignal
): Promise<T> {
  return new Promise<T>((resolve, reject) => {
    const timer = setTimeout(() => reject(new AgentError(`${label} 超时（${ms}ms）`, true)), ms)
    const onAbort = (): void => {
      clearTimeout(timer)
      reject(new AgentError(`${label} 已取消`, false))
    }
    if (signal) {
      if (signal.aborted) {
        onAbort()
        return
      }
      signal.addEventListener('abort', onAbort, { once: true })
    }
    promise.then(
      (value) => {
        clearTimeout(timer)
        signal?.removeEventListener('abort', onAbort)
        resolve(value)
      },
      (error) => {
        clearTimeout(timer)
        signal?.removeEventListener('abort', onAbort)
        reject(error)
      }
    )
  })
}

export async function withRetry<T>(
  operation: () => Promise<T>,
  times: number,
  label: string,
  signal?: AbortSignal
): Promise<T> {
  let lastError: unknown
  for (let attempt = 0; attempt <= times; attempt += 1) {
    if (signal?.aborted) throw new AgentError(`${label} 已取消`, false)
    try {
      return await operation()
    } catch (error) {
      lastError = error
      if (signal?.aborted) throw new AgentError(`${label} 已取消`, false)
      if (attempt >= times) throw error
      const delay = RETRY_BASE_DELAY_MS * 2 ** attempt
      console.warn(`[Agent] ${label} 失败，${delay}ms 后重试`, error)
      await sleep(delay, signal)
    }
  }
  throw lastError
}
