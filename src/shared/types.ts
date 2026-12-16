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

// 知识库只将文档摘要返回页面。文件路径、正文和向量留在主进程与 Agent 内。
export interface KnowledgeDocument {
  id: string
  name: string
  chunks: number
  /** ISO 8601 时间，渲染时转换为用户当地时间。 */
  updatedAt: string
}

/** 列表、导入和删除都返回操作后的完整快照，前端无需猜测替换或去重规则。 */
export interface KnowledgeSnapshot {
  mode: 'local' | 'remote'
  documents: KnowledgeDocument[]
}

// Agent 聊天的返回结果（由主进程转交 Python 工作流的最终回复）
export interface ChatReply {
  /** LLM 的最终文字回复 */
  reply: string
  /** 本轮实际发生的检索、技能激活、工具调用等步骤，供页面与实时事件对齐。 */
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
