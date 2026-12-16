import type { ChatReply } from '../../../shared/types/chat'
import type { ChatHistoryItem } from '../../../shared/types/session'
import type { TaskSnapshot } from '../../../shared/types/task'
import type { SessionService } from '../sessions/session-service'
import type { TaskManager } from '../tasks/task-manager'

/** 两种实时输出分别更新回答气泡和执行过程。应用层无需持有 Electron 窗口。 */
export interface ChatStream {
  token(text: string): void
  step(text: string): void
}

export interface ChatAgent {
  chat(
    message: string,
    history: ChatHistoryItem[],
    stream: ChatStream,
    signal: AbortSignal
  ): Promise<ChatReply>
}

/** 组织桌面端的一轮问答。模型选择、工具调度和检索由 Python 工作流负责。 */
export class ChatService {
  constructor(
    private readonly agent: ChatAgent,
    private readonly sessions: SessionService,
    private readonly tasks: TaskManager
  ) {}

  async send(message: string, sessionId: string, stream: ChatStream): Promise<ChatReply> {
    try {
      // 1. 会话 ID 同时是任务 ID，停止按钮和状态查询都能定位到这一轮。
      return await this.tasks.run(sessionId, async (signal) => {
        // 2. 本地命令与清空按钮共用同一逻辑，不启动 Python，也不保存命令。
        if (message.trim() === '/clear') {
          this.sessions.clear(sessionId)
          return { reply: '已清空当前会话的历史，开始新的一轮对话。', steps: [] }
        }
        // 3. 普通问题携带当前会话的历史进入 Agent。
        return this.askAgent(message, sessionId, stream, signal)
      })
    } catch (error) {
      // 4. TaskManager 已记录终态。停止时保留已显示的分片，异常时向页面返回提示。
      if (this.tasks.get(sessionId)?.status === 'cancelled') {
        return { reply: '', steps: [], cancelled: true }
      }
      const reason = error instanceof Error ? error.message : String(error)
      return { reply: `出错了：${reason}`, steps: [] }
    }
  }

  cancel(sessionId: string): boolean {
    return this.tasks.cancel(sessionId)
  }

  status(sessionId: string): TaskSnapshot | undefined {
    return this.tasks.get(sessionId)
  }

  private async askAgent(
    message: string,
    sessionId: string,
    stream: ChatStream,
    signal: AbortSignal
  ): Promise<ChatReply> {
    // 1. 取消后即使收到晚到的分片，也不再更新 UI。
    const history = this.sessions.history(sessionId)
    const output: ChatStream = {
      token: (text) => {
        if (!signal.aborted) stream.token(text)
      },
      step: (text) => {
        if (!signal.aborted) stream.step(text)
      }
    }
    // 2. 等待最终回复。取消信号同时传给 Agent，用来中断正在执行的工作流。
    const result = await this.agent.chat(message, history, output, signal)

    // 3. 最终结果可能与停止操作同时到达，写历史前再次检查取消状态。
    signal.throwIfAborted()
    this.sessions.recordTurn(sessionId, message, result.reply)
    return result
  }
}
