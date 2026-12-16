import { contextBridge, ipcRenderer, type IpcRendererEvent } from 'electron'
import { IPC, type ChatEventChannel } from '../shared/ipc/channels'
import type { DesktopApi, DesktopRequests } from '../shared/ipc/desktop-api'

/** 按接口方法名查找通道，调用参数和返回类型都来自同一份请求契约。 */
function invoke<K extends keyof DesktopRequests>(
  method: K,
  ...args: Parameters<DesktopRequests[K]>
): ReturnType<DesktopRequests[K]> {
  return ipcRenderer.invoke(IPC[method], ...args) as ReturnType<DesktopRequests[K]>
}

/** 只转发文字，隐藏 Electron 事件对象。每个订阅只能移除自己的监听器。 */
function subscribe(channel: ChatEventChannel, callback: (text: string) => void): () => void {
  const listener = (_event: IpcRendererEvent, text: string): void => callback(text)
  ipcRenderer.on(channel, listener)
  return () => ipcRenderer.removeListener(channel, listener)
}

const api: DesktopApi = {
  // 1. chat 返回最终答复，两个订阅在生成过程中分别接收文字和执行步骤。
  chat: (message, sessionId) => invoke('chat', message, sessionId),
  onChatToken: (callback) => subscribe(IPC.onChatToken, callback),
  onChatStep: (callback) => subscribe(IPC.onChatStep, callback),
  cancelChat: (sessionId) => invoke('cancelChat', sessionId),
  getTaskStatus: (sessionId) => invoke('getTaskStatus', sessionId),

  // 2. 导入时由主进程打开文件选择器，页面不能传入本机路径。
  listKnowledge: () => invoke('listKnowledge'),
  importKnowledge: () => invoke('importKnowledge'),
  deleteKnowledge: (id) => invoke('deleteKnowledge', id),

  // 3. 会话列表只返回摘要，选择会话后再按 ID 请求消息。
  listSessions: () => invoke('listSessions'),
  createSession: () => invoke('createSession'),
  getSessionMessages: (sessionId) => invoke('getSessionMessages', sessionId),
  clearSession: (sessionId) => invoke('clearSession', sessionId),
  deleteSession: (sessionId) => invoke('deleteSession', sessionId)
}

// 4. 只公开上面的业务方法，通用 invoke 和 subscribe 留在隔离环境。
contextBridge.exposeInMainWorld('api', api)
