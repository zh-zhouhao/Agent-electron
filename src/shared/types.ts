// 主进程和渲染进程共享的类型定义（单一来源）
// 类比 Qt 里的公共头文件，被 main / preload / renderer 三处引用

export interface SystemInfo {
  platform: string
  arch: string
  nodeVersion: string
  electronVersion: string
  cpuCores: number
}

// 主进程主动推送给渲染进程的消息
export interface PushMessage {
  time: string
  count: number
}

// CPU 密集计算的结果
export interface HeavyResult {
  value: number
  computedBy: 'main-process' | 'worker-thread'
  elapsedMs: number
}

// Agent 聊天的返回结果（主进程 agent 循环结束后回给渲染进程）
export interface ChatReply {
  /** LLM 的最终文字回复 */
  reply: string
  /** 中间过程日志：调用了哪些 MCP 工具、结果如何（用于 UI 展示 agent 的“思考过程”） */
  steps: string[]
  /** 是否被用户主动停止（区别于正常结束/出错，用于保留已生成的流式内容） */
  cancelled?: boolean
}

// 多轮对话历史中的单条消息（只保留 user 输入和 assistant 最终回复，
// 单轮内部的 tool 调用细节不跨轮保存，避免上下文膨胀且没必要）
export interface ChatHistoryItem {
  role: 'user' | 'assistant'
  content: string
}

// 一个会话的元信息（用于会话列表展示）
export interface ChatSessionMeta {
  id: string
  /** 会话标题（取第一条用户消息前 20 字，无消息则为「新会话」） */
  title: string
  /** 消息条数（user + assistant） */
  messageCount: number
}

// IPC 返回给渲染层的任务状态。它放在 shared 层，避免 preload 反向依赖主进程实现。
export type TaskStatus = 'queued' | 'running' | 'succeeded' | 'failed' | 'cancelled'

export interface TaskSnapshot {
  taskId: string
  status: TaskStatus
  createdAt: number
  startedAt?: number
  finishedAt?: number
  error?: string
}
