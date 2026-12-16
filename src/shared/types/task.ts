/** 桌面端每个会话保留最近一次任务状态，时间戳单位为毫秒。 */
export type TaskStatus = 'queued' | 'running' | 'succeeded' | 'failed' | 'cancelled'

export interface TaskSnapshot {
  taskId: string
  status: TaskStatus
  createdAt: number
  startedAt?: number
  finishedAt?: number
  error?: string
}
