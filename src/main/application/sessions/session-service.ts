import type { ChatHistoryItem, ChatSessionMeta } from '../../../shared/types/session'

/** 应用层只关心有序的会话与消息，存储介质由启动代码决定。 */
export interface SessionRepository {
  listIds(): string[]
  getHistory(sessionId: string): ChatHistoryItem[]
  saveHistory(sessionId: string, history: ChatHistoryItem[]): void
  deleteSession(sessionId: string): void
}

/** 每条问答占两条消息，保留最近约十轮。 */
const HISTORY_LIMIT = 20

/** 统一处理摘要、历史截断和问答配对，页面和 Agent 读取同一份会话。 */
export class SessionService {
  constructor(private readonly repository: SessionRepository) {}

  list(): ChatSessionMeta[] {
    return this.repository.listIds().map((id) => this.describe(id))
  }

  create(): ChatSessionMeta {
    const id = crypto.randomUUID()
    this.repository.saveHistory(id, [])
    return this.describe(id)
  }

  history(sessionId: string): ChatHistoryItem[] {
    return this.repository.getHistory(sessionId)
  }

  /** 收到完整答复后一次性保存本轮问答，避免历史中只出现问题。 */
  recordTurn(sessionId: string, question: string, reply: string): void {
    // 1. 在副本上追加消息，避免修改已经交给 Agent 的历史。
    const history: ChatHistoryItem[] = [
      ...this.history(sessionId),
      { role: 'user', content: question },
      { role: 'assistant', content: reply }
    ]
    // 2. 按消息数截断，再写回同一会话。
    this.repository.saveHistory(sessionId, history.slice(-HISTORY_LIMIT))
  }

  /** 清空保留会话 ID，删除才会将它从列表中移除。 */
  clear(sessionId: string): void {
    this.repository.saveHistory(sessionId, [])
  }

  delete(sessionId: string): void {
    this.repository.deleteSession(sessionId)
  }

  private describe(id: string): ChatSessionMeta {
    const messages = this.history(id)
    const firstQuestion = messages.find((item) => item.role === 'user')
    return {
      id,
      title: firstQuestion ? firstQuestion.content.slice(0, 20) : '新会话',
      messageCount: messages.length
    }
  }
}
