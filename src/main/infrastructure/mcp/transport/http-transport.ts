import type { MiniTransport } from '../protocol/types'

/** 从已读完的 SSE 响应中，提取最后一个含 data 字段的事件正文。 */
function extractSseData(sseText: string): string {
  // 1. 用空行分隔事件，兼容 LF 和 CRLF 两种换行。
  const events = sseText.split(/\r?\n\r?\n/)
  let last = ''
  for (const ev of events) {
    // 2. 合并同一事件的多个 data 行，每遇到有效事件就更新结果。
    const dataLines = ev
      .split(/\r?\n/)
      .filter((l) => l.startsWith('data:'))
      .map((l) => l.slice(5).replace(/^ /, ''))
    if (dataLines.length > 0) last = dataLines.join('\n')
  }
  return last
}

/** 远程 MCP 传输。通过 HTTP 承载 JSON-RPC，响应支持 JSON 和 SSE。 */
export class HttpTransport implements MiniTransport {
  constructor(
    private url: string,
    private headers: Record<string, string> = {}
  ) {}

  /** 发送一个请求，将响应正文交给 MiniMcpClient 解析。 */
  async send(jsonStr: string): Promise<string> {
    // 1. 向已配置的地址发出 POST 请求，声明可接收两种响应格式。
    const resp = await fetch(this.url, {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
        Accept: 'application/json, text/event-stream',
        ...this.headers
      },
      body: jsonStr
    })

    // 2. HTTP 失败时抛出状态错误，交给调用方处理。
    if (!resp.ok) {
      throw new Error(`远程 MCP HTTP 错误（${resp.status}）：${resp.statusText}`)
    }

    // 3. 读完整个响应。JSON 原样返回，SSE 则提取 data 正文。
    const text = await resp.text()
    const ct = resp.headers.get('content-type') ?? ''
    if (ct.includes('text/event-stream')) {
      return extractSseData(text)
    }
    return text
  }
}
