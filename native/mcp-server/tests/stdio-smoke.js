// 使用 Node.js 验证原生 MCP Server 的 stdio 协议及工具行为。
const assert = require('node:assert/strict')
const { mkdtempSync, rmSync, rmdirSync } = require('node:fs')
const { tmpdir } = require('node:os')
const { join } = require('node:path')
const { callTool, runRequests } = require('./stdio-client')

const directory = mkdtempSync(join(tmpdir(), 'mcp-stdio-'))
const file = join(directory, 'sample.txt')
const sample = 'MCP stdio 测试文本'

try {
  // 1. 启动 C++ 子进程，用同一连接发送工具发现、业务调用和错误请求。
  const responses = runRequests([
    { jsonrpc: '2.0', id: 1, method: 'tools/list' },
    callTool(2, 'calculator', { a: 6, b: 7, op: 'mul' }),
    callTool(3, 'prime-count', { n: 10000000 }),
    callTool(4, 'get-current-time', {}),
    callTool(5, 'echo-big', { size: 16 }),
    callTool(6, 'write-file', { path: file, content: sample }),
    callTool(7, 'read-file', { path: file }),
    callTool(8, 'list-dir', { path: directory }),
    callTool(9, 'not-exist', {}),
    callTool(10, 'calculator', { a: 6, b: 0, op: 'div' }),
    { jsonrpc: '2.0', id: 11, method: 'tools/call' }
  ])

  // 2. 校验七个工具的发现和结果，并区分工具错误与 JSON-RPC 错误。
  assert.deepEqual(
    responses[0].result.tools.map((tool) => tool.name),
    [
      'calculator',
      'get-current-time',
      'prime-count',
      'echo-big',
      'read-file',
      'write-file',
      'list-dir'
    ]
  )
  const text = (id) => {
    const { result } = responses[id - 1]
    assert.equal(result.isError, false)
    return result.content[0].text
  }
  assert.equal(text(2), '6 mul 7 = 42')
  assert.equal(JSON.parse(text(3)).素数个数, 664579)
  assert.match(text(4), /^\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}$/)
  assert.equal(text(5), 'x'.repeat(16))
  assert.match(text(6), /^已写入 /)
  assert.equal(text(7), sample)
  assert.deepEqual(JSON.parse(text(8)).entries, [{ name: 'sample.txt', type: 'file' }])
  assert.equal(responses[8].error.code, -32603)
  assert.equal(responses[9].result.isError, true)
  assert.equal(responses[10].error.code, -32603)
  console.log('stdio 验证通过：7 个工具、UTF-8 文件读写、工具错误与 JSON-RPC 错误')
} finally {
  // 3. 只清理本次测试创建的文件和目录。
  rmSync(file, { force: true })
  rmdirSync(directory)
}
