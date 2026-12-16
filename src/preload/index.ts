import { contextBridge, ipcRenderer } from 'electron'
import type { IpcRendererEvent } from 'electron'
import type { DesktopApi } from './api'

/** 只转发业务数据。返回的清理函数只移除当前订阅，避免影响其它监听者。 */
function subscribe<T>(channel: string, callback: (data: T) => void): () => void {
  const listener = (_event: IpcRendererEvent, data: T): void => callback(data)
  ipcRenderer.on(channel, listener)
  return () => ipcRenderer.removeListener(channel, listener)
}

// 1. 按用途声明可访问的 IPC 通道。页面不能直接发送任意 IPC 消息。
const api: DesktopApi = {
  // 双向 IPC：调用主进程的 'get-system-info' 处理器，等待其返回值
  getSystemInfo: () => ipcRenderer.invoke('get-system-info'),

  // CPU 密集计算（主进程直接算，会卡）
  runHeavyOnMain: () => ipcRenderer.invoke('run-heavy-main'),

  // CPU 密集计算（worker 线程算，不卡）
  runHeavyOnWorker: () => ipcRenderer.invoke('run-heavy-worker'),

  onPushMessage: (callback) => subscribe('push-message', callback),

  // 2. chat 返回最终结果，token 与步骤分别订阅，在聊天期间实时送达。
  chat: (message, sessionId) => ipcRenderer.invoke('chat', message, sessionId),
  onChatToken: (callback) => subscribe('chat-token', callback),
  onChatStep: (callback) => subscribe('chat-step', callback),

  // 停止生成：中断指定会话进行中的 agent 请求
  cancelChat: (sessionId) => ipcRenderer.invoke('cancel-chat', sessionId),

  // 3. 上传时由主进程弹出文件选择器，页面不能指定磁盘路径。取消选择返回 null。
  listKnowledge: () => ipcRenderer.invoke('knowledge-list'),
  importKnowledge: () => ipcRenderer.invoke('knowledge-import'),
  deleteKnowledge: (id) => ipcRenderer.invoke('knowledge-delete', id),

  // 会话管理：多开 / 切换 / 持久化
  listSessions: () => ipcRenderer.invoke('list-sessions'),
  createSession: () => ipcRenderer.invoke('create-session'),
  getSessionMessages: (sessionId) => ipcRenderer.invoke('get-session-messages', sessionId),
  clearSession: (sessionId) => ipcRenderer.invoke('clear-session', sessionId),
  deleteSession: (sessionId) => ipcRenderer.invoke('delete-session', sessionId),
  getTaskStatus: (taskId) => ipcRenderer.invoke('get-task-status', taskId)
}

// 4. BrowserWindow 开启上下文隔离，只公开上述业务接口。
contextBridge.exposeInMainWorld('api', api)
