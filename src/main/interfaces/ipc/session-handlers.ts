import type { SessionService } from '../../application/sessions/session-service'
import { handleRequest, requireSessionId } from './handle-request'

/** 把窗口的会话操作映射到 SessionService。存储格式和文件位置对页面透明。 */
export function registerSessionHandlers(sessions: SessionService): void {
  // 1. 会话列表只读取摘要，切换到某个会话时再加载完整历史。
  handleRequest('listSessions', () => sessions.list())
  handleRequest('createSession', () => sessions.create())
  handleRequest('getSessionMessages', (_event, id) => sessions.history(requireSessionId(id)))

  // 2. 清空后仍可继续提问，删除则同时移除会话及其历史。
  handleRequest('clearSession', (_event, id) => sessions.clear(requireSessionId(id)))
  handleRequest('deleteSession', (_event, id) => sessions.delete(requireSessionId(id)))
}
