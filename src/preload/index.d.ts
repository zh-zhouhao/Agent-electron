import { ElectronAPI } from '@electron-toolkit/preload'
import type {
  SystemInfo,
  PushMessage,
  HeavyResult,
  ChatReply,
  ChatHistoryItem,
  ChatSessionMeta,
  TaskSnapshot
} from '../shared/types'

declare global {
  interface Window {
    electron: ElectronAPI
    api: {
      getSystemInfo: () => Promise<SystemInfo>
      onPushMessage: (callback: (message: PushMessage) => void) => () => void
      runHeavyOnMain: () => Promise<HeavyResult>
      runHeavyOnWorker: () => Promise<HeavyResult>
      chat: (message: string, sessionId: string) => Promise<ChatReply>
      onChatToken: (callback: (token: string) => void) => () => void
      cancelChat: (sessionId: string) => Promise<boolean>
      listSessions: () => Promise<ChatSessionMeta[]>
      createSession: () => Promise<ChatSessionMeta>
      getSessionMessages: (sessionId: string) => Promise<ChatHistoryItem[]>
      clearSession: (sessionId: string) => Promise<void>
      deleteSession: (sessionId: string) => Promise<void>
      getTaskStatus: (taskId: string) => Promise<TaskSnapshot | undefined>
    }
  }
}
