// CLI 测试入口：端到端验证「Skill 渐进式加载」完整链路。
// 不依赖 Electron GUI，用 node 直接跑（spawn 真实 stdio-server.js 子进程）。
//
// 用法：
//   npm run agent:demo
//   npm run agent:demo -- "帮我算 100 万车贷 3 年，年利率 4%"
import { join } from 'path'
import { MiniMcpClient } from '../../src/main/infrastructure/mcp/client/mini-mcp-client'
import { StdioTransport } from '../../src/main/infrastructure/mcp/transport/stdio-transport'
import { runAgent } from '../../src/main/application/agent/agent-runner'

const question = process.argv[2] ?? '帮我算 200 万房贷，年利率 3.25%，贷款 30 年，每月月供多少？'

async function main(): Promise<void> {
  const serverEntry = join(__dirname, '../../out/main/stdio-server.js')
  const transport = new StdioTransport(process.execPath, [serverEntry])
  const client = new MiniMcpClient(transport)

  console.log('=== 提问 ===')
  console.log(question)
  console.log('=== agent 执行中（listTools → 激活 skill → 调专属工具）===\n')

  const result = await runAgent(client, question)

  console.log('\n=== 最终回复 ===')
  console.log(result.reply)
  console.log('\n=== 中间步骤 ===')
  for (const s of result.steps) console.log(s)
  process.exit(0)
}

main().catch((e) => {
  console.error('测试失败:', e)
  process.exit(1)
})
