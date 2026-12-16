import type { ChatReply } from '../types/chat'
import type { KnowledgeSnapshot } from '../types/knowledge'
import type { ChatHistoryItem, ChatSessionMeta } from '../types/session'
import type { TaskSnapshot } from '../types/task'

/** 一次请求对应一个结果。主进程注册处理器时也使用这些参数与返回类型。 */
export interface DesktopRequests {
  chat(message: string, sessionId: string): Promise<ChatReply>
  cancelChat(sessionId: string): Promise<boolean>
  getTaskStatus(sessionId: string): Promise<TaskSnapshot | undefined>

  listKnowledge(): Promise<KnowledgeSnapshot>
  /** 由主进程打开原生选择框，用户取消时返回 null。 */
  importKnowledge(): Promise<KnowledgeSnapshot | null>
  deleteKnowledge(id: string): Promise<KnowledgeSnapshot>

  listSessions(): Promise<ChatSessionMeta[]>
  createSession(): Promise<ChatSessionMeta>
  getSessionMessages(sessionId: string): Promise<ChatHistoryItem[]>
  clearSession(sessionId: string): Promise<void>
  deleteSession(sessionId: string): Promise<void>
}

/** 窗口还可订阅聊天期间的多次推送。每次订阅返回独立的取消订阅函数。 */
export interface DesktopApi extends DesktopRequests {
  onChatToken(callback: (token: string) => void): () => void
  onChatStep(callback: (step: string) => void): () => void
}
