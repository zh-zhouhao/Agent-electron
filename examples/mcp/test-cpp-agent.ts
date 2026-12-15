// test-cpp-agent.ts —— 端到端：DeepSeek agent 循环真正调用「C++ 高性能底座」
//
// 对比 test-agent.ts（连 JS 版 stdio-server.js）：
// 这里只把 client 的目标进程从 stdio-server.js 换成 C++ 编译出的 mcp-server.exe，
// 其余（runAgent / agent 循环 / 协议 / 传输层）一字不改。
//
// 这证明「高性能底座」的完整闭环：
//   DeepSeek LLM → agent 循环(TS) → MCP Client → stdio 管道 → C++ Server → 原生执行工具
//
// 用法：npm run agent:cpp
import { MiniMcpClient } from '../../src/main/infrastructure/mcp/client/mini-mcp-client'
import { StdioTransport } from '../../src/main/infrastructure/mcp/transport/stdio-transport'
import { runAgent } from '../../src/main/application/agent/agent-runner'
import { appConfig } from '../../src/main/infrastructure/config/app-config'

const CPP_EXE = appConfig.mcpCppExe.trim()
if (!CPP_EXE) {
  throw new Error('缺少配置 mcpCppExe，请填写 config/app.config.local.json')
}
const question = process.argv[2] ?? '请统计 1 到 1000 万之间有多少个素数'

async function main(): Promise<void> {
  const client = new MiniMcpClient(new StdioTransport(CPP_EXE, []))

  console.log('=== 提问 ===')
  console.log(question)
  console.log('=== agent 执行中（连 C++ MCP Server）===\n')

  const result = await runAgent(client, question)

  console.log('\n=== 最终回复 ===')
  console.log(result.reply)
  console.log('\n=== 中间步骤 ===')
  for (const s of result.steps) console.log(s)
  process.exit(0)
}

main().catch((e) => {
  console.error('联调失败:', e)
  process.exit(1)
})
