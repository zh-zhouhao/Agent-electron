import { ipcMain } from 'electron'
import type { ChatHistoryItem, ChatSessionMeta } from '../../../shared/types'
import { store } from '../../infrastructure/persistence/session-store'

/** 将会话管理请求交给 SessionStore，由它负责数据读取和持久化。 */
export function registerSessionHandlers(): void {
  // 1. 会话列表使用摘要，切换到指定会话时再读取完整历史。
  ipcMain.handle('list-sessions', (): ChatSessionMeta[] => store.listSessions())
  ipcMain.handle('create-session', (): ChatSessionMeta => store.createSession())
  ipcMain.handle('get-session-messages', (_event, sessionId: string): ChatHistoryItem[] =>
    store.getHistory(sessionId)
  )
  // 2. 清空保留会话 ID，删除则移除会话及其历史。
  ipcMain.handle('clear-session', (_event, sessionId: string): void =>
    store.clearSession(sessionId)
  )
  ipcMain.handle('delete-session', (_event, sessionId: string): void =>
    store.deleteSession(sessionId)
  )
}
