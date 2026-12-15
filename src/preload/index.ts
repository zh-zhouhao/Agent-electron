import { contextBridge, ipcRenderer } from 'electron'
import type { IpcRendererEvent } from 'electron'
import { electronAPI } from '@electron-toolkit/preload'
import type {
  SystemInfo,
  PushMessage,
  HeavyResult,
  ChatReply,
  ChatHistoryItem,
  ChatSessionMeta,
  TaskSnapshot
} from '../shared/types'

// Custom APIs for renderer
const api = {
  // 双向 IPC：调用主进程的 'get-system-info' 处理器，等待其返回值
  getSystemInfo: (): Promise<SystemInfo> => ipcRenderer.invoke('get-system-info'),

  // CPU 密集计算（主进程直接算，会卡）
  runHeavyOnMain: (): Promise<HeavyResult> => ipcRenderer.invoke('run-heavy-main'),

  // CPU 密集计算（worker 线程算，不卡）
  runHeavyOnWorker: (): Promise<HeavyResult> => ipcRenderer.invoke('run-heavy-worker'),

  // 监听主进程推送：注册回调，返回一个「取消订阅」函数
  onPushMessage: (callback: (message: PushMessage) => void): (() => void) => {
    const listener = (_event: IpcRendererEvent, message: PushMessage): void => {
      callback(message)
    }
    ipcRenderer.on('push-message', listener)
    // 返回清理函数，避免内存泄漏（类比 Qt 的 disconnect）
    return () => {
      ipcRenderer.removeListener('push-message', listener)
    }
  },

  // Agent 聊天：把用户消息 + 会话 id 发给主进程，主进程跑完 agent 循环后返回结果
  chat: (message: string, sessionId: string): Promise<ChatReply> => {
    console.log('[Preload] chat 被调用，转发给主进程:', message, 'session =', sessionId)
    return ipcRenderer.invoke('chat', message, sessionId)
  },

  // 监听 agent 流式输出的 token（打字机效果），返回取消订阅函数
  onChatToken: (callback: (token: string) => void): (() => void) => {
    const listener = (_event: IpcRendererEvent, token: string): void => {
      callback(token)
    }
    ipcRenderer.on('chat-token', listener)
    return () => {
      ipcRenderer.removeListener('chat-token', listener)
    }
  },

  // 停止生成：中断指定会话进行中的 agent 请求
  cancelChat: (sessionId: string): Promise<boolean> => ipcRenderer.invoke('cancel-chat', sessionId),

  // 会话管理：多开 / 切换 / 持久化
  listSessions: (): Promise<ChatSessionMeta[]> => ipcRenderer.invoke('list-sessions'),
  createSession: (): Promise<ChatSessionMeta> => ipcRenderer.invoke('create-session'),
  getSessionMessages: (sessionId: string): Promise<ChatHistoryItem[]> =>
    ipcRenderer.invoke('get-session-messages', sessionId),
  clearSession: (sessionId: string): Promise<void> =>
    ipcRenderer.invoke('clear-session', sessionId),
  deleteSession: (sessionId: string): Promise<void> =>
    ipcRenderer.invoke('delete-session', sessionId),
  getTaskStatus: (taskId: string): Promise<TaskSnapshot | undefined> =>
    ipcRenderer.invoke('get-task-status', taskId)
}

// Use `contextBridge` APIs to expose Electron APIs to
// renderer only if context isolation is enabled, otherwise
// just add to the DOM global.
if (process.contextIsolated) {
  try {
    contextBridge.exposeInMainWorld('electron', electronAPI)
    contextBridge.exposeInMainWorld('api', api)
  } catch (error) {
    console.error(error)
  }
} else {
  // @ts-ignore (define in dts)
  window.electron = electronAPI
  // @ts-ignore (define in dts)
  window.api = api
}
