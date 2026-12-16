import os from 'os'
import type { MiniTool } from '../protocol/types'
import { MiniMcpServer } from './mini-mcp-server'

/**
 * 注册 TypeScript MCP Server 的四个内置工具，供 stdio 示例和性能对比使用。
 * inputSchema 供客户端发现工具和构造参数，执行时的业务检查由各工具负责。
 */
export function createToolsServer(): MiniMcpServer {
  console.error('[MiniMCP] 创建 MCP Server（desktop-tools），注册内置工具...')
  const server = new MiniMcpServer()

  // 1. 无参工具使用空的参数定义，收到调用后读取系统时间。
  server.registerTool({
    name: 'get-current-time',
    description: '获取当前的系统时间',
    inputSchema: { type: 'object', properties: {} },
    handler: () => {
      console.error('[MiniMCP] 工具 get-current-time 被调用（无参数）')
      return new Date().toLocaleString()
    }
  })

  // 2. 四则运算的参数结构供模型构造调用，计算由 calculate() 执行。
  server.registerTool({
    name: 'calculator',
    description: '对两个数字做加减乘除四则运算',
    inputSchema: {
      type: 'object',
      properties: {
        a: { type: 'number', description: '左操作数' },
        b: { type: 'number', description: '右操作数' },
        op: { type: 'string', enum: ['add', 'sub', 'mul', 'div'], description: '运算符' }
      },
      required: ['a', 'b', 'op']
    },
    handler: calculate
  })

  // 3. 通过 Node.js 读取平台、CPU 和运行时信息。
  server.registerTool({
    name: 'get-system-info',
    description: '获取本机系统信息（平台、架构、CPU 核数、Node 版本）',
    inputSchema: { type: 'object', properties: {} },
    handler: () => {
      console.error('[MiniMCP] 工具 get-system-info 被调用（无参数）')
      const info = {
        platform: process.platform,
        arch: process.arch,
        cpuCores: os.cpus().length,
        nodeVersion: process.versions.node
      }
      return JSON.stringify(info, null, 2)
    }
  })

  // 4. 注册与 C++ 版可对照的素数统计工具，输出数量和耗时。
  server.registerTool({
    name: 'prime-count',
    description: '统计 [2, n] 内素数个数（CPU 密集，用于对比 C++ 高性能底座）',
    inputSchema: {
      type: 'object',
      properties: {
        n: { type: 'integer', description: '统计上限（>=2，最大 1 亿）' }
      },
      required: ['n']
    },
    handler: countPrimes
  })

  return server
}

/** 处理 calculator 请求，返回计算结果或业务错误。 */
function calculate(args: Record<string, unknown>): ReturnType<MiniTool['handler']> {
  // 1. 读取两个操作数和运算符。
  const a = args.a as number
  const b = args.b as number
  const op = args.op as string
  console.error('[MiniMCP] 工具 calculator 被调用，参数:', { a, b, op })

  // 2. 按运算符计算，将除零和未知运算符标记为工具错误。
  let result: number
  switch (op) {
    case 'add':
      result = a + b
      break
    case 'sub':
      result = a - b
      break
    case 'mul':
      result = a * b
      break
    case 'div':
      if (b === 0) {
        return { text: '错误：除数不能为 0', isError: true }
      }
      result = a / b
      break
    default:
      return { text: `错误：未知运算符 ${op}`, isError: true }
  }
  // 3. 返回可直接展示的计算式和结果。
  return `${a} ${op} ${b} = ${result}`
}

/** 处理 prime-count 请求，返回用于 Node.js 与 C++ 性能对比的统计文本。 */
function countPrimes(args: Record<string, unknown>): ReturnType<MiniTool['handler']> {
  // 1. 检查统计范围，避免分配超过上限的数组。
  const n = args.n as number
  if (n < 2) return { text: '错误：n 必须 >= 2', isError: true }
  if (n > 100000000) return { text: '错误：n 不能超过 1 亿（避免内存占用过大）', isError: true }
  console.error('[MiniMCP] 工具 prime-count 被调用，n =', n)

  // 2. 用埃拉托斯特尼筛标记倍数，统计 [2, n] 内的素数。
  const start = performance.now()
  const isPrime = new Uint8Array(n + 1).fill(1)
  isPrime[0] = isPrime[1] = 0
  let count = 0
  for (let i = 2; i <= n; i++) {
    if (isPrime[i]) {
      count++
      for (let j = i * i; j <= n; j += i) isPrime[j] = 0
    }
  }
  // 3. 返回统计区间、素数个数和实际计算耗时。
  const ms = Math.round((performance.now() - start) * 1000) / 1000
  return JSON.stringify({ range: `2 ~ ${n}`, 素数个数: count, 耗时毫秒: ms }, null, 2)
}
