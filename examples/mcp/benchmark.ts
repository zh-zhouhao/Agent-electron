// benchmark.ts —— 性能对比：C++ vs Node 的 prime-count（两者都走 stdio 进程模型）
//
// 目的：量化「C++ 高性能底座」相对 Node 的优势。
// 公平性：两边都是独立进程 + stdio 传输 + JSON-RPC 协议 + 同一套埃拉托色尼筛，
//         唯一变量是实现语言（C++ 用 vector<bool>，Node 用 Uint8Array）。
//
// 指标：
//   - 自报耗时：server 内部纯计算耗时（不含通信），最能体现「高性能」
//   - 端到端耗时：含 stdio 往返，反映真实 agent 场景的调用成本
//
// 用法：npm run bench
import { join } from 'path'
import { MiniMcpClient } from '../../src/main/infrastructure/mcp/client/mini-mcp-client'
import { StdioTransport } from '../../src/main/infrastructure/mcp/transport/stdio-transport'
import { appConfig } from '../../src/main/infrastructure/config/app-config'

const CPP_EXE = appConfig.mcpCppExe.trim()
if (!CPP_EXE) {
  throw new Error('缺少配置 mcpCppExe，请填写 config/app.config.local.json')
}
const NS = [1000000, 10000000, 100000000]

async function callAndMeasure(
  client: MiniMcpClient,
  n: number
): Promise<{ calcMs: number; wallMs: number }> {
  const t0 = performance.now()
  const r = await client.callTool({ name: 'prime-count', arguments: { n } })
  const wallMs = performance.now() - t0
  // 从工具返回的 text 里解析 server 自报的纯计算耗时
  const m = r.content[0].text.match(/"耗时毫秒":\s*([\d.]+)/)
  const calcMs = m ? Number(m[1]) : NaN
  return { calcMs, wallMs }
}

async function main(): Promise<void> {
  console.log('启动两个 MCP Server（都走 stdio）...\n')
  const node = new MiniMcpClient(
    new StdioTransport(process.execPath, [join(__dirname, '../../out/main/stdio-server.js')])
  )
  const cpp = new MiniMcpClient(new StdioTransport(CPP_EXE, []))

  console.log('n             | Node自报   | C++自报    | 加速比   | Node端到端 | C++端到端')
  console.log('--------------|-----------|------------|----------|-----------|-----------')
  for (const n of NS) {
    const a = await callAndMeasure(node, n)
    const b = await callAndMeasure(cpp, n)
    const ratio = (a.calcMs / b.calcMs).toFixed(2)
    console.log(
      `${String(n).padStart(13)} | ${`${a.calcMs.toFixed(1)}ms`.padStart(9)} | ${`${b.calcMs.toFixed(1)}ms`.padStart(10)} | ${`${ratio}x`.padStart(8)} | ${`${a.wallMs.toFixed(1)}ms`.padStart(9)} | ${`${b.wallMs.toFixed(1)}ms`.padStart(9)}`
    )
  }
  console.log('\n说明：加速比 = Node自报 / C++自报，>1 表示 C++ 更快。')
  process.exit(0)
}

main().catch((e) => {
  console.error('benchmark 失败:', e)
  process.exit(1)
})
