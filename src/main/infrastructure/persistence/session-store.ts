import { existsSync, mkdirSync, readFileSync, writeFileSync } from 'node:fs'
import { dirname } from 'node:path'
import type { ChatHistoryItem } from '../../../shared/types/session'
import type { SessionRepository } from '../../application/sessions/session-service'

/** 保持原 chat-sessions.json 的数据格式，升级时可以直接打开旧会话。 */
interface StoreData {
  sessions: Record<string, ChatHistoryItem[]>
  order: string[]
}

/** 负责 JSON 文件读写与最近使用顺序，标题和消息保留规则由 SessionService 决定。 */
export class SessionStore implements SessionRepository {
  private data: StoreData = { sessions: {}, order: [] }

  constructor(private readonly filePath: string) {
    this.load()
    console.log('[Store] 会话文件路径 =', this.filePath)
  }

  listIds(): string[] {
    return this.data.order.filter((id) => Object.hasOwn(this.data.sessions, id))
  }

  getHistory(sessionId: string): ChatHistoryItem[] {
    return Object.hasOwn(this.data.sessions, sessionId) ? this.data.sessions[sessionId] : []
  }

  saveHistory(sessionId: string, history: ChatHistoryItem[]): void {
    // 1. 覆盖这一份会话，不影响其它会话的记录。
    this.data.sessions[sessionId] = history
    // 2. 将最近更新的会话置顶，确保列表里每个 ID 只出现一次。
    this.data.order = [sessionId, ...this.data.order.filter((id) => id !== sessionId)]
    this.save()
  }

  deleteSession(sessionId: string): void {
    delete this.data.sessions[sessionId]
    this.data.order = this.data.order.filter((id) => id !== sessionId)
    this.save()
  }

  private load(): void {
    // 1. 首次启动还没有文件，此时保留初始空集合。
    if (!existsSync(this.filePath)) return
    try {
      // 2. 同时恢复历史和排序。旧文件缺失的字段使用空集合。
      const raw = JSON.parse(readFileSync(this.filePath, 'utf-8')) as Partial<StoreData>
      this.data = {
        sessions: raw.sessions ?? {},
        order: Array.isArray(raw.order) ? raw.order : []
      }
    } catch (error) {
      // 3. 文件损坏或无法读取时记录错误，仍允许用户开始新会话。
      console.error('[Store] 读取会话文件失败，回退为空会话', error)
    }
  }

  private save(): void {
    try {
      mkdirSync(dirname(this.filePath), { recursive: true })
      writeFileSync(this.filePath, JSON.stringify(this.data, null, 2), 'utf-8')
    } catch (error) {
      console.error('[Store] 保存会话文件失败', error)
    }
  }
}
