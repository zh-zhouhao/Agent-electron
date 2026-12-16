import { ipcMain } from 'electron'
import type { ChatReply } from '../../../shared/types'
import { taskManager } from '../../application/tasks/task-manager'
import { agentProcess } from '../../infrastructure/agent/agent-process'
import { store } from '../../infrastructure/persistence/session-store'

/** 注册聊天、停止生成和任务状态查询。三种请求都通过会话 ID 定位任务。 */
export function registerChatHandlers(): void {
  ipcMain.handle('chat', async (event, message: string, sessionId: string): Promise<ChatReply> => {
    try {
      // 1. 以会话 ID 启动任务，由 TaskManager 跟踪状态并提供取消信号。
      return await taskManager.run(sessionId, async (signal) => {
        // 2. /clear 直接清空当前会话并返回提示，跳过 MCP 和模型调用。
        if (message.trim() === '/clear') {
          store.clearSession(sessionId)
          return { reply: '已清空当前会话的历史，开始新的一轮对话。', steps: [] }
        }

        // 3. Python 负责多轮工具调用。文字和执行步骤只发回请求所在的页面。
        const push = (channel: 'chat-token' | 'chat-step', text: string): void => {
          if (!event.sender.isDestroyed() && !signal.aborted) event.sender.send(channel, text)
        }
        const result = await agentProcess.request<ChatReply>(
          'chat',
          { message, history: store.getHistory(sessionId) },
          {
            signal,
            token: (text) => push('chat-token', text),
            step: (text) => push('chat-step', text)
          }
        )

        // 4. Agent 完成后保存本轮问题和回复，并把完整结果作为 IPC 响应返回。
        signal.throwIfAborted()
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
