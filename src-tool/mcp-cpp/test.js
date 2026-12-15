// test.js —— 验证 C++ MCP Server 能被 stdio 方式调用
// 模拟 TS 侧 StdioTransport 的行为：spawn exe，stdin 写 JSON-RPC 请求，stdout 读响应。
// 用法：node test.js
const { spawn } = require('child_process')
const path = require('path')

const exe = path.join(__dirname, 'build', 'exe', 'mcp-server', 'mcp-server.exe')

const child = spawn(exe, [], { stdio: ['pipe', 'pipe', 'inherit'] })

let buffer = ''
child.stdout.setEncoding('utf8')
child.stdout.on('data', (chunk) => {
  buffer += chunk
  let idx
  while ((idx = buffer.indexOf('\n')) >= 0) {
    const line = buffer.slice(0, idx).trim()
    buffer = buffer.slice(idx + 1)
    if (!line) continue
    try {
      const resp = JSON.parse(line)
      console.log('\n[响应 id=' + resp.id + ']')
      console.log(JSON.stringify(resp.result ?? resp.error, null, 2))
    } catch {
      console.log('[非 JSON 输出]', line)
    }
  }
})

child.on('exit', () => process.exit(0))

// 依次发 4 个请求
const req = (id, method, params) => JSON.stringify({ jsonrpc: '2.0', id, method, params }) + '\n'

console.log('=== 1. tools/list：列出所有工具 ===')
child.stdin.write(req(1, 'tools/list'))

console.log('=== 2. tools/call：calculator 6 * 7 ===')
child.stdin.write(
  req(2, 'tools/call', { name: 'calculator', arguments: { a: 6, b: 7, op: 'mul' } })
)

console.log('=== 3. tools/call：prime-count 统计 1000 万内素数（CPU 密集） ===')
child.stdin.write(req(3, 'tools/call', { name: 'prime-count', arguments: { n: 10000000 } }))

console.log('=== 4. tools/call：get-current-time ===')
child.stdin.write(req(4, 'tools/call', { name: 'get-current-time', arguments: {} }))

console.log('=== 5. tools/call：故意调不存在的工具（验证错误处理） ===')
child.stdin.write(req(5, 'tools/call', { name: 'not-exist', arguments: {} }))

// 给足时间，然后关闭 stdin 让 exe 退出
setTimeout(() => child.stdin.end(), 3000)
