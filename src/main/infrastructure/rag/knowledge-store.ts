import { app } from 'electron'
import { existsSync, mkdirSync, readFileSync, writeFileSync } from 'fs'
import { join } from 'path'
import { randomUUID } from 'crypto'

interface KnowledgeEntry {
  id: string
  learning: string
  createdAt: number
  updatedAt: number
}

/** 添加知识后最多保留的条数，限制本地知识库规模。 */
const MAX_ENTRIES = 200

/**
 * 将 Agent 从工具结果中提炼的事实保存到 userData/knowledge.json。
 * 新提问时按关键词召回相关事实，作为模型的背景信息。事实在各会话间共享。
 */
class KnowledgeStore {
  private entries: KnowledgeEntry[] = []
  private filePath: string

  constructor() {
    // 启动时读取用户数据目录中的知识条目。
    this.filePath = join(app.getPath('userData'), 'knowledge.json')
    this.load()
    console.log('[知识库] 文件路径 =', this.filePath)
  }

  /** 读取已有条目，文件缺失或读取失败时使用空知识库。 */
  private load(): void {
    try {
      if (existsSync(this.filePath)) {
        const raw = JSON.parse(readFileSync(this.filePath, 'utf-8')) as {
          entries?: KnowledgeEntry[]
        }
        this.entries = raw.entries ?? []
        console.log('[知识库] 已加载', this.entries.length, '条知识')
      }
    } catch (err) {
      console.error('[知识库] 读取失败，回退为空知识库:', err)
      this.entries = []
    }
  }

  /** 确保保存目录存在，再写入当前知识条目。 */
  private save(): void {
    try {
      mkdirSync(join(this.filePath, '..'), { recursive: true })
      writeFileSync(this.filePath, JSON.stringify({ entries: this.entries }, null, 2), 'utf-8')
    } catch (err) {
      console.error('[知识库] 保存失败:', err)
    }
  }

  /** 接收一次 Agent 反思产生的事实，返回实际新增的条数。 */
  addLearnings(learnings: string[]): number {
    // 1. 去掉空白条目，按完整文本去重。重复条目只更新内存中的时间戳。
    let added = 0
    for (const l of learnings) {
      const text = l.trim()
      if (!text) continue
      const existing = this.entries.find((e) => e.learning === text)
      if (existing) {
        existing.updatedAt = Date.now()
        continue
      }
      this.entries.push({
        id: randomUUID(),
        learning: text,
        createdAt: Date.now(),
        updatedAt: Date.now()
      })
      added++
    }
    // 2. 超出上限时按更新时间排序，保留最近更新的 200 条。
    if (this.entries.length > MAX_ENTRIES) {
      this.entries.sort((a, b) => b.updatedAt - a.updatedAt)
      this.entries = this.entries.slice(0, MAX_ENTRIES)
    }
    // 3. 本批有新增条目时写入文件，重复条目的时间戳也随这次写入保存。
    if (added > 0) {
      this.save()
      console.log(`[知识库] 新增 ${added} 条知识，当前共 ${this.entries.length} 条`)
    }
    return added
  }

  /** 将查询拆成去重的检索词。中文取相邻两个字，英文和数字按连续字符串提取。 */
  private tokenize(text: string): string[] {
    // 1. 将查询转为小写，保留至少两个字符的英文或数字词元。
    const clean = text.toLowerCase()
    const terms = new Set<string>()
    for (const w of clean.match(/[a-z0-9]+/g) ?? []) {
      if (w.length >= 2) terms.add(w)
    }
    // 2. 滑动提取中文相邻字对，例如「贷款利率」拆为「贷款」「款利」「利率」。
    const han = clean.match(/[\u4e00-\u9fa5]+/g) ?? []
    for (const seg of han) {
      for (let i = 0; i + 1 < seg.length; i++) {
        terms.add(seg.slice(i, i + 2))
      }
    }
    return [...terms]
  }

  /** 返回与查询相关的知识文本，默认最多返回 5 条。 */
  search(query: string, limit = 5): string[] {
    // 1. 拆分查询。没有有效检索词时，回退到最近更新的条目。
    const terms = this.tokenize(query)
    if (terms.length === 0) {
      return [...this.entries]
        .sort((a, b) => b.updatedAt - a.updatedAt)
        .slice(0, limit)
        .map((e) => e.learning)
    }
    // 2. 每命中一个检索词加一分，对每条知识分别打分。
    const scored = this.entries.map((e) => {
      const score = terms.reduce((s, t) => s + (e.learning.includes(t) ? 1 : 0), 0)
      return { e, score }
    })
    // 3. 取有命中的条目，按分数排序。同分时优先返回较新的事实。
    const hits = scored
      .filter((s) => s.score > 0)
      .sort((a, b) => b.score - a.score || b.e.updatedAt - a.e.updatedAt)
      .slice(0, limit)
      .map((s) => s.e.learning)
    if (hits.length > 0) {
      console.log(`[知识库] 检索命中 ${hits.length} 条（查询: ${query.slice(0, 30)}）`)
    }
    return hits
  }

  /** 当前条目总数（供 UI / 调试） */
  count(): number {
    return this.entries.length
  }
}

export const knowledgeStore = new KnowledgeStore()
