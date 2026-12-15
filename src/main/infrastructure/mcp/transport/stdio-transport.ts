import { spawn } from 'child_process'
import type { ChildProcessByStdio } from 'child_process'
import type { Readable, Writable } from 'stream'
import type { MiniTransport } from '../protocol/types'

/** 启动本地 MCP 子进程，通过标准输入输出交换逐行分隔的 JSON-RPC 消息。 */
export class StdioTransport implements MiniTransport {
  private child: ChildProcessByStdio<Writable, Readable, null>
  /** 等待中的请求：id → 完成回调（resolve/reject） */
  private pending = new Map<number, { resolve: (s: string) => void; reject: (e: Error) => void }>()
  /** stdout 可能分片到达，这里累积成完整行再解析 */
  private buffer = ''

  constructor(command: string, args: string[], options?: { env?: NodeJS.ProcessEnv }) {
    // 1. 通过 stdin 发送请求，从 stdout 读取响应，stderr 继承父进程以显示日志。
    this.child = spawn(command, args, {
      stdio: ['pipe', 'pipe', 'inherit'],
      env: options?.env
    })

    // 2. 监听响应数据，并在子进程启动失败或退出时通知所有等待方。
    this.child.stdout.setEncoding('utf8')
    this.child.stdout.on('data', (chunk: string) => this.onData(chunk))
    this.child.on('error', (err) => this.failAll(err))
    this.child.on('exit', (code) => this.failAll(new Error(`MCP 子进程退出，code=${code}`)))
  }

  /** 消费 stdout 的完整响应行，按请求 ID 完成对应 Promise。 */
  private onData(chunk: string): void {
    // 1. 将新数据追加到缓冲区。半行数据留到下一个数据块。
    this.buffer += chunk
    let idx: number
    while ((idx = this.buffer.indexOf('\n')) >= 0) {
      const line = this.buffer.slice(0, idx).trim()
      this.buffer = this.buffer.slice(idx + 1)
      if (!line) continue
      // 2. 取出响应 ID，只有存在匹配请求时才交付结果。
      const resp = JSON.parse(line) as { id: number }
      const p = this.pending.get(resp.id)
      if (p) {
        this.pending.delete(resp.id)
        p.resolve(line)
      }
    }
  }

  /** 子进程出错或退出时拒绝所有待处理请求，并清空回调表。 */
  private failAll(err: Error): void {
    for (const p of this.pending.values()) p.reject(err)
    this.pending.clear()
  }

  /** 写入一条 JSON-RPC 请求，返回等待同一 ID 响应的 Promise。 */
  send(jsonStr: string): Promise<string> {
    // 1. 从已编码的请求中取得 ID，供 onData() 关联响应。
    const id = (JSON.parse(jsonStr) as { id: number }).id
    return new Promise<string>((resolve, reject) => {
      // 2. 先登记等待回调，再按一行一条消息的格式写入 stdin。
      this.pending.set(id, { resolve, reject })
      this.child.stdin.write(jsonStr + '\n')
    })
  }
}
