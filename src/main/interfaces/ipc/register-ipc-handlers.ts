import type { BrowserWindow } from 'electron'
import { registerChatHandlers } from './chat-handlers'
import { registerKnowledgeHandlers } from './knowledge-handlers'
import { registerSessionHandlers } from './session-handlers'
import { registerSystemHandlers, registerWorkerHandlers, startPushLoop } from './desktop-handlers'

/**
 * 主进程启动时调用一次。这里登记各模块的 IPC 通道，等 Preload 发起请求再执行业务。
 * 窗口重建后，getWindow 仍能取得当前窗口，无需重复注册处理器或启动定时器。
 */
export function registerIpcHandlers(getWindow: () => BrowserWindow | null): void {
  // 1. 公开桌面运行环境信息。
  registerSystemHandlers()

  // 2. 注册聊天、文档管理和会话读写三个业务模块。
  registerChatHandlers()
  registerKnowledgeHandlers()
  registerSessionHandlers()

  // 3. 注册 CPU 计算示例并启动定时推送，供页面观察线程与 IPC 的行为。
  registerWorkerHandlers()
  startPushLoop(getWindow)
}
