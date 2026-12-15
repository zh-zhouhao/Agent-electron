const assert = require('node:assert/strict')
const { spawnSync } = require('node:child_process')
const { join } = require('node:path')

const executable =
  process.env.MCP_CPP_EXE ||
  join(
    __dirname,
    '..',
    'build',
    'exe',
    'mcp-server',
    process.platform === 'win32' ? 'mcp-server.exe' : 'mcp-server'
  )

/** 构造一条调用内置工具的 JSON-RPC 请求。 */
function callTool(id, name, args) {
  return { jsonrpc: '2.0', id, method: 'tools/call', params: { name, arguments: args } }
}

/** 写入请求并关闭 stdin，等服务处理完所有请求后读取响应。 */
function runRequests(requests) {
  const input = requests.map((request) => JSON.stringify(request)).join('\n') + '\n'
  const child = spawnSync(executable, [], { input, encoding: 'utf8', timeout: 15000 })
  if (child.error) throw new Error('运行 MCP 测试服务失败：' + executable, { cause: child.error })
  assert.equal(child.status, 0, child.stderr)

  // stdout 每行都应是协议响应。ID 顺序由 stdio 服务的逐行处理保证。
  const responses = child.stdout
    .split(/\r?\n/)
    .filter(Boolean)
    .map((line) => JSON.parse(line))
  assert.deepEqual(
    responses.map((response) => response.id),
    requests.map((request) => request.id)
  )
  return responses
}

module.exports = { callTool, runRequests }
