// diag.js —— 精确诊断 exe 输出的 text 字段是否含前导空格
const { spawn } = require('child_process')

const c = spawn('build/exe/mcp-server/mcp-server.exe', [], { stdio: ['pipe', 'pipe', 'ignore'] })
let buf = ''
c.stdout.on('data', (d) => (buf += d))

setTimeout(() => {
  c.stdin.write(
    JSON.stringify({
      jsonrpc: '2.0',
      id: 1,
      method: 'tools/call',
      params: { name: 'prime-count', arguments: { n: 1000 } }
    }) + '\n'
  )
}, 200)

setTimeout(() => {
  const line = buf.trim().split('\n').pop()
  const resp = JSON.parse(line)
  const text = resp.result.content[0].text
  console.log('=== text 字段原始值（JSON.stringify 转义）===')
  console.log(JSON.stringify(text))
  console.log('=== "耗时毫秒" 前 6 字符 ===')
  const i = text.indexOf('耗时毫秒')
  console.log(JSON.stringify(text.slice(Math.max(0, i - 6), i)))
  console.log('=== 每个字符码点 ===')
  for (const ch of text.slice(i - 3, i + 4)) {
    console.log(`U+${ch.codePointAt(0).toString(16).padStart(4, '0')}  ${JSON.stringify(ch)}`)
  }
  c.kill()
}, 600)
