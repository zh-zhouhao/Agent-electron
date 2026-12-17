import { spawn, type ChildProcessWithoutNullStreams } from 'node:child_process'
import { randomUUID } from 'node:crypto'
import { createInterface } from 'node:readline'
import type { ChatReply } from '../../../shared/types/chat'
import type { ChatHistoryItem } from '../../../shared/types/session'
import type { KnowledgeSnapshot } from '../../../shared/types/knowledge'
import type { ChatAgent, ChatStream } from '../../application/chat/chat-service'
import type {
  KnowledgeAgent,
  KnowledgeUploadDocument
} from '../../application/knowledge/knowledge-service'
import { agentLaunchOptions } from './launch-options'

type Command = 'chat' | 'knowledge.list' | 'knowledge.import' | 'knowledge.delete'

interface Events extends Partial<ChatStream> {
  signal?: AbortSignal
}

interface Pending extends Events {
  finish: (error?: Error, result?: unknown) => void
}

interface AgentEvent {
  v: number
  requestId: string
  type: 'token' | 'step' | 'done' | 'error' | 'cancelled'
  data?: unknown
}

/** 生命周期与 Electron 主进程一致。请求 ID 用于区分并发的聊天与知识库操作。 */
export class AgentProcess implements ChatAgent, KnowledgeAgent {
  private child?: ChildProcessWithoutNullStreams
  private readonly pending = new Map<string, Pending>()

  /** 1. 将应用层的聊天操作翻译成 Python 协议，取消信号与实时回调留在本机。 */
  chat(
    message: string,
    history: ChatHistoryItem[],
    stream: ChatStream,
    signal: AbortSignal
  ): Promise<ChatReply> {
    return this.request('chat', { message, history }, { ...stream, signal })
  }

  /** 2. 知识库操作共用一个子进程，只有导入时需要传输正文。 */
  listKnowledge(): Promise<KnowledgeSnapshot> {
    return this.request('knowledge.list')
  }

  importKnowledge(document: KnowledgeUploadDocument): Promise<KnowledgeSnapshot> {
    const payload =
      document.contentBase64 !== undefined
        ? {
            name: document.name,
            contentBase64: document.contentBase64,
            ...(document.contentType ? { contentType: document.contentType } : {})
          }
        : { name: document.name, text: document.text ?? '' }
    return this.request('knowledge.import', payload)
  }

  deleteKnowledge(id: string): Promise<KnowledgeSnapshot> {
    return this.request('knowledge.delete', { id })
  }

  /** 注册接收器后再发消息。完成、异常、取消都走同一条清理路径。 */
  private async request<T>(
    command: Command,
    payload: object = {},
    events: Events = {}
  ): Promise<T> {
    events.signal?.throwIfAborted()
    const child = this.start()
    const requestId = randomUUID()
    const frame = JSON.stringify({ v: 1, requestId, command, payload }) + '\n'
    if (Buffer.byteLength(frame) > 24 * 1024 * 1024) throw new Error('请求过大，请缩短对话或文档')
    if (this.pending.size >= 16) throw new Error('Agent 正忙，请稍后再试')

    return new Promise<T>((resolve, reject) => {
      // 1. 一次请求仅允许结算一次，避免取消后迟到的分片出现在下一轮。
      const finish = (error?: Error, result?: unknown): void => {
        if (!this.pending.delete(requestId)) return
        clearTimeout(timer)
        events.signal?.removeEventListener('abort', abort)
        if (error) reject(error)
        else resolve(result as T)
      }

      // 2. 先释放 UI 等待，再通知 Python 取消对应协程，保留其它会话。
      const cancel = (message: string): void => {
        finish(new Error(message))
        if (child.stdin.writable) {
          child.stdin.write(JSON.stringify({ v: 1, requestId, command: 'cancel' }) + '\n')
        }
      }
      const abort = (): void => cancel('请求已取消')
      const timer = setTimeout(
        () => cancel('Agent 请求超时'),
        command === 'chat' ? 360_000 : 90_000
      )
      this.pending.set(requestId, { ...events, finish })
      events.signal?.addEventListener('abort', abort, { once: true })

      // 3. 一行一个完整 JSON，正文中的换行由 JSON 编码处理。
      child.stdin.write(frame, (error) => {
        if (error) finish(new Error('写入 Agent 失败，请重试'))
      })
    })
  }

  /** 按需启动一次，退出后下次请求重新创建。失败请求不自动重放，避免重复写入。 */
  private start(): ChildProcessWithoutNullStreams {
    if (this.child) return this.child
    const { executable, args, cwd, env } = agentLaunchOptions()
    const child = spawn(executable, args, { cwd, env, windowsHide: true, stdio: 'pipe' })
    this.child = child
    const lines = createInterface({ input: child.stdout, crlfDelay: Infinity })
    lines.on('line', (line) => {
      if (child !== this.child) return
      try {
        this.dispatch(JSON.parse(line) as AgentEvent)
      } catch {
        this.disconnect(child, 'Agent 消息格式错误，请检查客户端和 Python 版本')
      }
    })
    // 日志走独立管道，不能混入协议帧。
    const diagnostics = createInterface({ input: child.stderr, crlfDelay: Infinity })
    diagnostics.on('line', (line) => console.warn('[Agent]', line))
    child.once('error', () => this.disconnect(child, 'Agent 启动失败，请检查安装环境'))
    child.stdin.on('error', () => this.disconnect(child, 'Agent 输入管道已关闭'))
    child.once('close', () => this.disconnect(child, 'Agent 进程已退出，请重试'))
    return child
  }

  private dispatch(event: AgentEvent): void {
    if (event.v !== 1 || typeof event.requestId !== 'string') throw new Error('协议版本不匹配')
    const pending = this.pending.get(event.requestId)
    if (!pending) return
    const { type, data } = event
    if (type === 'done') return pending.finish(undefined, data)
    if (type === 'cancelled') return pending.finish(new Error('请求已取消'))
    if (typeof data !== 'string') throw new Error('消息内容无效')
    if (type === 'error') return pending.finish(new Error(data))
    if (type === 'step' || type === 'token') return pending[type]?.(data)
    throw new Error('事件类型无效')
  }

  private disconnect(child: ChildProcessWithoutNullStreams, reason: string): void {
    if (this.child !== child) return
    this.child = undefined
    for (const request of this.pending.values()) request.finish(new Error(reason))
    // 关闭输入触发 Python 的 EOF 清理流程。失去响应时再强制终止。
    child.stdin.end()
    const timer = setTimeout(() => {
      if (child.exitCode === null && child.signalCode === null) child.kill()
    }, 3000)
    timer.unref()
  }

  close(): void {
    if (this.child) this.disconnect(this.child, '应用退出')
  }
}
