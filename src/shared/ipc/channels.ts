import type { DesktopApi } from './desktop-api'

/** 左侧对应 window.api 方法名，右侧是 Electron 通道名。新增方法时必须补齐映射。 */
export const IPC = {
  chat: 'chat',
  cancelChat: 'cancel-chat',
  getTaskStatus: 'get-task-status',
  onChatToken: 'chat-token',
  onChatStep: 'chat-step',

  listKnowledge: 'knowledge-list',
  importKnowledge: 'knowledge-import',
  deleteKnowledge: 'knowledge-delete',

  listSessions: 'list-sessions',
  createSession: 'create-session',
  getSessionMessages: 'get-session-messages',
  clearSession: 'clear-session',
  deleteSession: 'delete-session'
} as const satisfies Record<keyof DesktopApi, string>

/** 只有这两个通道允许主进程向聊天窗口主动发送文本。 */
export type ChatEventChannel = typeof IPC.onChatToken | typeof IPC.onChatStep
