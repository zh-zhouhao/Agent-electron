import type { DesktopServices } from '../../application/desktop-services'
import { registerChatHandlers } from './chat-handlers'
import { registerKnowledgeHandlers } from './knowledge-handlers'
import { registerSessionHandlers } from './session-handlers'

/** 主进程启动时注册一次。每次请求通过 event.sender 找到来源窗口，窗口重建无需重新注册。 */
export function registerIpcHandlers(services: DesktopServices): void {
  // 1. 聊天、实时事件、取消与状态查询。
  registerChatHandlers(services.chat)
  // 2. 知识库列表、文件选择与删除。
  registerKnowledgeHandlers(services.knowledge)
  // 3. 会话列表、新建、读取、清空与删除。
  registerSessionHandlers(services.sessions)
}
