import { BrowserWindow, ipcMain } from 'electron'
import os from 'os'
import { join } from 'path'
import { Worker } from 'worker_threads'
import type {
  ChatHistoryItem,
  ChatReply,
  ChatSessionMeta,
  HeavyResult,
  PushMessage,
  SystemInfo
} from '../../../shared/types'
import { fibonacci, HEAVY_N } from '../../../shared/calc'
import { runAgent } from '../../application/agent/agent-runner'
import { taskManager } from '../../application/tasks/task-manager'
import { getMcpHub } from '../../infrastructure/mcp/connect'
import { store } from '../../infrastructure/persistence/session-store'

/** 取当前主窗口。窗口重建后，调用方可以通过同一个函数取得新窗口。 */
type WindowProvider = () => BrowserWindow | null

/**
 * Electron 主进程启动时调用，建立主进程和渲染进程之间的通信。
 *
 * 1. ipcMain.handle 按通道名登记处理函数，等 Preload 发出同名 invoke 时才执行。
 * 2. 定时推送在此处启动，通过 webContents.send 主动向渲染进程发送事件。
 *
 * @param getWindow 获取当前主窗口，供每次定时推送时使用。
 */
export function registerIpcHandlers(getWindow: WindowProvider): void {
  registerSystemHandlers()
  registerAgentHandlers()
  registerSessionHandlers()
  registerWorkerHandlers()
  startPushLoop(getWindow)
}

/** 将主进程可读取的系统和运行时信息提供给 Preload 的 getSystemInfo()。 */
function registerSystemHandlers(): void {
  ipcMain.handle('get-system-info', (): SystemInfo => ({
    platform: process.platform,
    arch: process.arch,
    nodeVersion: process.versions.node ?? '',
    electronVersion: process.versions.electron ?? '',
    cpuCores: os.cpus().length
  }))
}

/** 注册聊天、停止生成和任务状态查询。三种请求都通过会话 ID 定位任务。 */
function registerAgentHandlers(): void {
  ipcMain.handle('chat', async (event, message: string, sessionId: string): Promise<ChatReply> => {
    try {
      // 1. 以会话 ID 启动任务，由 TaskManager 跟踪状态并提供取消信号。
      return await taskManager.run(sessionId, async (signal) => {
        // 2. /clear 直接清空当前会话并返回提示，跳过 MCP 和模型调用。
        if (message.trim() === '/clear') {
          store.clearSession(sessionId)
          return { reply: '已清空当前会话的历史，开始新的一轮对话。', steps: [] }
        }

        // 3. 将问题、历史消息、MCP 客户端和取消信号交给 Agent。
        const client = await getMcpHub()
        const result = await runAgent(
          client,
          message,
          (token) => {
            // 每收到一段文字，就发送给发起请求的页面。页面关闭后跳过发送。
            if (!event.sender.isDestroyed()) event.sender.send('chat-token', token)
          },
          store.getHistory(sessionId),
          signal
        )

        // 4. Agent 完成后保存本轮问题和回复，并把完整结果作为 IPC 响应返回。
        store.appendToHistory(sessionId, [
          { role: 'user', content: message },
          { role: 'assistant', content: result.reply }
        ])
        return result
      })
    } catch (error) {
      // 5. 将取消和普通失败转换成 ChatReply，便于页面分别显示停止状态和错误信息。
      const status = taskManager.get(sessionId)
      if (status?.status === 'cancelled') return { reply: '', steps: [], cancelled: true }
      const messageText = error instanceof Error ? error.message : String(error)
      return { reply: `出错了：${messageText}`, steps: [] }
    }
  })

  // 停止按钮通过此通道触发对应任务的取消信号，返回是否发出了取消。
  ipcMain.handle('cancel-chat', (_event, sessionId: string): boolean =>
    taskManager.cancel(sessionId)
  )
  // 查询任务快照。该会话暂无任务记录时，返回 undefined。
  ipcMain.handle('get-task-status', (_event, sessionId: string) => taskManager.get(sessionId))
}

/** 将会话管理请求交给 SessionStore，由它负责数据读取和持久化。 */
function registerSessionHandlers(): void {
  // 会话列表使用摘要，切换到指定会话时再读取完整历史。
  ipcMain.handle('list-sessions', (): ChatSessionMeta[] => store.listSessions())
  ipcMain.handle('create-session', (): ChatSessionMeta => store.createSession())
  ipcMain.handle('get-session-messages', (_event, sessionId: string): ChatHistoryItem[] =>
    store.getHistory(sessionId)
  )
  // 清空保留会话 ID，删除则移除会话及其历史。
  ipcMain.handle('clear-session', (_event, sessionId: string): void =>
    store.clearSession(sessionId)
  )
  ipcMain.handle('delete-session', (_event, sessionId: string): void =>
    store.deleteSession(sessionId)
  )
}

/** 注册同一项计算的两种实现，用来比较主进程计算与 Worker 线程计算。 */
function registerWorkerHandlers(): void {
  // 直接在主进程计算。计算期间会占用主进程的事件循环。
  ipcMain.handle('run-heavy-main', (): HeavyResult => {
    const start = Date.now()
    const value = fibonacci(HEAVY_N)
    return { value, computedBy: 'main-process', elapsedMs: Date.now() - start }
  })

  ipcMain.handle('run-heavy-worker', (): Promise<HeavyResult> => {
    return new Promise((resolve, reject) => {
      // 1. 启动构建产物 worker.js，把计算输入发给独立线程。
      const worker = new Worker(join(__dirname, 'worker.js'))
      worker.postMessage(HEAVY_N)

      // 2. 收到计算结果后完成 IPC 请求，并结束本次使用的 Worker。
      worker.once('message', (result: { value: number; elapsedMs: number }) => {
        resolve({ ...result, computedBy: 'worker-thread' })
        void worker.terminate()
      })
      // 3. Worker 抛出错误时，通过 Promise 将失败传回调用方。
      worker.once('error', reject)
    })
  })
}

/** 每秒向当前窗口推送时间和推送次数，供渲染进程的 onPushMessage() 订阅。 */
function startPushLoop(getWindow: WindowProvider): void {
  let pushCount = 0
  setInterval(() => {
    // 1. 每次定时触发都重新获取窗口，窗口未创建或已销毁时跳过。
    const window = getWindow()
    if (!window || window.isDestroyed()) return

    // 2. 只有实际发送时才累加次数，并通过 push-message 通道发送到页面。
    const message: PushMessage = { time: new Date().toLocaleTimeString(), count: ++pushCount }
    window.webContents.send('push-message', message)
  }, 1000)
}
