import type { TaskSnapshot } from '../../../shared/types/task'

type TaskOperation<T> = (signal: AbortSignal) => Promise<T>

/**
 * 统一管理应用任务的生命周期。
 *
 * 1. 为每个任务创建 AbortController，向模型和工具层传递同一个取消信号。
 * 2. 记录 queued、running、succeeded、failed、cancelled 状态，方便 UI 查询。
 * 3. 任务结束后保留快照，控制器释放，避免取消句柄和 Promise 长期占用内存。
 */
export class TaskManager {
  private controllers = new Map<string, AbortController>()
  private snapshots = new Map<string, TaskSnapshot>()

  async run<T>(taskId: string, operation: TaskOperation<T>): Promise<T> {
    // 1. 同一会话不能覆盖仍在执行的取消句柄。
    if (this.controllers.has(taskId)) throw new Error('该会话正在生成回复')
    const createdAt = Date.now()
    const controller = new AbortController()
    this.controllers.set(taskId, controller)
    this.snapshots.set(taskId, { taskId, status: 'queued', createdAt })

    // 2. 开始执行。调用方通过同一个 signal 响应取消请求。
    this.update(taskId, { status: 'running', startedAt: Date.now() })

    try {
      const result = await operation(controller.signal)
      this.update(taskId, { status: 'succeeded', finishedAt: Date.now() })
      return result
    } catch (error) {
      const cancelled = controller.signal.aborted
      this.update(taskId, {
        status: cancelled ? 'cancelled' : 'failed',
        finishedAt: Date.now(),
        error: error instanceof Error ? error.message : String(error)
      })
      throw error
    } finally {
      // 3. 只保留终态快照，下一轮可以复用相同的会话 ID。
      this.controllers.delete(taskId)
    }
  }

  cancel(taskId: string): boolean {
    const controller = this.controllers.get(taskId)
    if (!controller || controller.signal.aborted) return false
    controller.abort()
    return true
  }

  get(taskId: string): TaskSnapshot | undefined {
    const snapshot = this.snapshots.get(taskId)
    return snapshot ? { ...snapshot } : undefined
  }

  private update(taskId: string, patch: Partial<TaskSnapshot>): void {
    const current = this.snapshots.get(taskId)
    if (!current) return
    this.snapshots.set(taskId, { ...current, ...patch })
  }
}
