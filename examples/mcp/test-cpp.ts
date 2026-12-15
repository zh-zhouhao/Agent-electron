// test-cpp.ts —— 用 TS 侧的 StdioTransport + MiniMcpClient 连「C++ 版 MCP Server」
//
// 关键点：下面的 MiniMcpClient、StdioTransport 是之前为「JS 版 stdio-server」写的，
// 现在一个字都不改，只把 spawn 的目标从 stdio-server.js 换成 C++ 编译出的 exe。
// 这证明了 MCP 的两个本质：
//   1. 协议（JSON-RPC 2.0）是语言无关的——Server 用 JS 写还是 C++ 写，Client 无感知；
//   2. 传输层解耦——Client 只关心「send(json) → 收 json」，对面是什么进程/语言不重要。
//
// 用法：npx esbuild examples/mcp/test-cpp.ts --bundle --platform=node --format=cjs --outfile=out/main/test-cpp.js && node out/main/test-cpp.js
import { MiniMcpClient } from '../../src/main/infrastructure/mcp/client/mini-mcp-client'
import { StdioTransport } from '../../src/main/infrastructure/mcp/transport/stdio-transport'
import { appConfig } from '../../src/main/infrastructure/config/app-config'

const CPP_EXE = appConfig.mcpCppExe.trim()
if (!CPP_EXE) {
  throw new Error('缺少配置 mcpCppExe，请填写 config/app.config.local.json')
}

async function main(): Promise<void> {
  // 只换这一行：把 stdio-server.js 换成 C++ exe，其余全部复用
  const client = new MiniMcpClient(new StdioTransport(CPP_EXE, []))

  console.log('=== 1. listTools：C++ 版工具清单 ===')
  const { tools } = await client.listTools()
  for (const t of tools) {
    console.log(`  - ${t.name}: ${t.description}`)
  }

  console.log('\n=== 2. callTool: calculator 6 * 7 ===')
  const r1 = await client.callTool({ name: 'calculator', arguments: { a: 6, b: 7, op: 'mul' } })
  console.log('  →', r1.content[0].text)

  console.log('\n=== 3. callTool: prime-count(10000000) —— C++ 高性能 ===')
  const r2 = await client.callTool({ name: 'prime-count', arguments: { n: 10000000 } })
  console.log('  →', r2.content[0].text)

  console.log('\n=== 4. callTool: get-current-time ===')
  const r3 = await client.callTool({ name: 'get-current-time', arguments: {} })
  console.log('  →', r3.content[0].text)

  process.exit(0)
}

main().catch((e) => {
  console.error('联调失败:', e)
  process.exit(1)
})
