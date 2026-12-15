import { createToolsServer } from './builtin-tools'

// TypeScript MCP 子进程入口。工具执行由 MiniMcpServer 处理，日志走 stderr。
const server = createToolsServer()
console.error('[MiniMCP] stdio server 子进程已启动，等待 stdin 请求...')

process.stdin.setEncoding('utf8')
let buffer = ''
process.stdin.on('data', handleInput)
// 父进程关闭输入后结束服务。
process.stdin.on('end', () => process.exit(0))

/** 从 stdin 的数据块中逐行取出请求，并将对应响应写回 stdout。 */
function handleInput(chunk: string): void {
  // 1. 合并输入数据，完整请求以换行分隔。剩余半行留到下次读取。
  buffer += chunk
  let idx: number
  while ((idx = buffer.indexOf('\n')) >= 0) {
    const line = buffer.slice(0, idx).trim()
    buffer = buffer.slice(idx + 1)
    if (!line) continue
    // 2. 把请求交给协议层，保持 stdout 每行只有一条 JSON-RPC 响应。
    const resp = server.handle(line)
    process.stdout.write(resp + '\n')
  }
}
