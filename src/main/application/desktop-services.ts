import type { ChatService } from './chat/chat-service'
import type { KnowledgeService } from './knowledge/knowledge-service'
import type { SessionService } from './sessions/session-service'

/** IPC 层可调用的业务入口。进程生命周期和配置留给启动模块管理。 */
export interface DesktopServices {
  chat: ChatService
  knowledge: KnowledgeService
  sessions: SessionService
}
