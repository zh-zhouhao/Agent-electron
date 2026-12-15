import { app } from 'electron'
import { existsSync, mkdirSync, readFileSync, writeFileSync } from 'fs'
import { join } from 'path'
import { randomUUID } from 'crypto'
import type { ChatHistoryItem, ChatSessionMeta } from '../../../shared/types'

/** 每个会话追加消息后保留的条数，相当于约十轮问答。 */
const HISTORY_LIMIT = 20

interface StoreData {
  /** 以会话 ID 为键保存各自的消息历史。 */
  sessions: Record<string, ChatHistoryItem[]>
  /** 会话 ID 的显示顺序，最近更新的在最前面。 */
  order: string[]
}

/**
 * 管理聊天会话及消息历史，持久化到 Electron 的 userData/chat-sessions.json。
 * IPC 用它恢复界面会话列表，Agent 用它读取当前会话的多轮上下文。
 */
class SessionStore {
  private data: StoreData = { sessions: {}, order: [] }
  private filePath: string

  constructor() {
    // 启动时定位用户数据目录并恢复已有会话。
    this.filePath = join(app.getPath('userData'), 'chat-sessions.json')
    this.load()
    console.log('[Store] 会话文件路径 =', this.filePath)
  }

  /** 从磁盘恢复数据。首次启动沿用空状态，读取失败时回退为空会话。 */
  private load(): void {
    try {
      // 1. 仅在文件存在时读取，避免首次启动时访问不存在的文件。
      if (existsSync(this.filePath)) {
        // 2. 解析历史和排序。缺失字段使用空集合。
        const raw = JSON.parse(readFileSync(this.filePath, 'utf-8')) as Partial<StoreData>
        this.data.sessions = raw.sessions ?? {}
        this.data.order = Array.isArray(raw.order) ? raw.order : []
        console.log('[Store] 已加载', Object.keys(this.data.sessions).length, '个历史会话')
      }
    } catch (err) {
      // 3. 文件损坏或无法读取时记录原因，让应用仍能开始新会话。
      console.error('[Store] 读取会话文件失败，回退为空会话:', err)
      this.data = { sessions: {}, order: [] }
    }
  }

  /** 将当前内存状态写入 JSON，写入失败时记录错误。 */
  private save(): void {
    try {
      // 1. 确保 userData 目录存在。`join(filePath, '..')` 得到文件所在目录。
      mkdirSync(join(this.filePath, '..'), { recursive: true })
      // 2. 整体写入会话历史和排序，使两者能在重启时一起恢复。
      writeFileSync(this.filePath, JSON.stringify(this.data, null, 2), 'utf-8')
    } catch (err) {
      console.error('[Store] 保存会话文件失败:', err)
    }
  }

  /** 将更新后的会话移到列表首位，并从排序记录中去掉重复 ID。 */
  private touch(sessionId: string): void {
    this.data.order = [sessionId, ...this.data.order.filter((id) => id !== sessionId)]
  }

  /** 读取指定会话的消息，供界面恢复对话和模型补充上下文。 */
  getHistory(sessionId: string): ChatHistoryItem[] {
    return this.data.sessions[sessionId] ?? []
  }

  /** 将本轮问题和回答追加到指定会话。 */
  appendToHistory(sessionId: string, items: ChatHistoryItem[]): void {
    // 1. 取得已有消息，把本轮消息追加在末尾。
    const cur = this.getHistory(sessionId)
    cur.push(...items)
    // 2. 超过上限时保留最近 20 条消息。
    this.data.sessions[sessionId] = cur.length > HISTORY_LIMIT ? cur.slice(-HISTORY_LIMIT) : cur
    // 3. 更新列表顺序并保存。
    this.touch(sessionId)
    this.save()
  }

  /** 创建一个空会话，向界面返回会话摘要。 */
  createSession(): ChatSessionMeta {
    // 1. 分配唯一 ID，初始化空消息列表。
    const id = randomUUID()
    this.data.sessions[id] = []
    // 2. 将新会话放到列表首位，保存后返回摘要。
    this.touch(id)
    this.save()
    return this.metaOf(id)
  }

  /** 清空消息并保留会话 ID，将更新后的会话放到列表首位。 */
  clearSession(sessionId: string): void {
    this.data.sessions[sessionId] = []
    this.touch(sessionId)
    this.save()
  }

  /** 从会话集合和排序记录中同时移除指定会话，再保存。 */
  deleteSession(sessionId: string): void {
    delete this.data.sessions[sessionId]
    this.data.order = this.data.order.filter((id) => id !== sessionId)
    this.save()
  }

  /** 构造列表摘要。使用首条用户消息的前 20 个字符作为标题，空会话显示「新会话」。 */
  private metaOf(sessionId: string): ChatSessionMeta {
    const msgs = this.getHistory(sessionId)
    const firstUser = msgs.find((m) => m.role === 'user')
    return {
      id: sessionId,
      title: firstUser ? firstUser.content.slice(0, 20) : '新会话',
      messageCount: msgs.length
    }
  }

  /** 过滤排序记录中已经不存在的会话，再按原顺序返回摘要。 */
  listSessions(): ChatSessionMeta[] {
    return this.data.order
      .filter((id) => this.data.sessions[id] !== undefined)
      .map((id) => this.metaOf(id))
  }
}

export const store = new SessionStore()
