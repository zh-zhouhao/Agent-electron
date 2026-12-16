import type {
  SystemInfo,
  PushMessage,
  HeavyResult,
  ChatReply,
  ChatHistoryItem,
  ChatSessionMeta,
  KnowledgeSnapshot,
  TaskSnapshot
} from '../shared/types'

/** 页面声明和 preload 实现共同遵守这份契约，修改通道时由 TypeScript 检查两端。 */
export interface DesktopApi {
  getSystemInfo: () => Promise<SystemInfo>
  onPushMessage: (callback: (message: PushMessage) => void) => () => void
  runHeavyOnMain: () => Promise<HeavyResult>
  runHeavyOnWorker: () => Promise<HeavyResult>
  chat: (message: string, sessionId: string) => Promise<ChatReply>
  onChatToken: (callback: (token: string) => void) => () => void
  onChatStep: (callback: (step: string) => void) => () => void
  cancelChat: (sessionId: string) => Promise<boolean>
  listKnowledge: () => Promise<KnowledgeSnapshot>
  importKnowledge: () => Promise<KnowledgeSnapshot | null>
  deleteKnowledge: (id: string) => Promise<KnowledgeSnapshot>
  listSessions: () => Promise<ChatSessionMeta[]>
  createSession: () => Promise<ChatSessionMeta>
  getSessionMessages: (sessionId: string) => Promise<ChatHistoryItem[]>
  clearSession: (sessionId: string) => Promise<void>
  deleteSession: (sessionId: string) => Promise<void>
  getTaskStatus: (taskId: string) => Promise<TaskSnapshot | undefined>
}

declare global {
  interface Window {
    api: DesktopApi
  }
}
