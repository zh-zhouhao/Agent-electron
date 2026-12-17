import { join } from 'node:path'
import type { DesktopServices } from '../application/desktop-services'
import { ChatService } from '../application/chat/chat-service'
import { KnowledgeService } from '../application/knowledge/knowledge-service'
import { SessionService } from '../application/sessions/session-service'
import { TaskManager } from '../application/tasks/task-manager'
import { AgentProcess } from '../infrastructure/agent/agent-process'
import { readKnowledgeFile } from '../infrastructure/filesystem/markdown-reader'
import { SessionStore } from '../infrastructure/persistence/session-store'

/** 只在应用就绪时创建实例。需要替换存储或 Agent 实现时，集中在这里装配。 */
export function createServices(userData: string): DesktopServices & { close(): void } {
  // 1. 加载现有会话。聊天和会话管理共用同一份历史。
  const store = new SessionStore(join(userData, 'chat-sessions.json'))
  const sessions = new SessionService(store)

  // 2. 聊天与知识库共用 Agent 连接，首次请求时才启动 Python 进程。
  const agent = new AgentProcess()
  const chat = new ChatService(agent, sessions, new TaskManager())
  const knowledge = new KnowledgeService(agent, readKnowledgeFile)

  // 3. 将关闭连接的动作交给应用退出事件，重建窗口时无需重新连接。
  return { chat, knowledge, sessions, close: () => agent.close() }
}
