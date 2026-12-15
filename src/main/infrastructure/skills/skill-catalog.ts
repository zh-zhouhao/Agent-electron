import { app } from 'electron'
import { readFileSync, readdirSync, existsSync } from 'fs'
import { join } from 'path'
import type { MiniTool } from '../mcp/protocol/types'

// Node 示例通过此判断回退到源码技能目录。
const electronApp = typeof app === 'object' && app !== null ? app : null

/** Agent 从 Markdown 加载的技能信息，以及在主进程执行的专属工具。 */
export interface Skill {
  name: string
  /** 用于初始系统提示，帮助模型判断何时激活。 */
  description: string
  /** 在模型激活技能时才提供给模型的完整步骤。 */
  instructions: string
  /** 激活后注册到该次 Agent 请求的专属工具。 */
  tools: MiniTool[]
}

/**
 * 贷款 Skill 可以只用 Markdown。设置 `tools: []`，在正文写明公式、代入步骤和输出格式，
 * 激活后由模型自行计算，结果取决于模型如何处理公式和舍入。
 *
 * 需要结果可复现时，可以让 Markdown 通过 `tools` 引用本地工具。模型提取本金、年利率和
 * 年限，Agent 调用下面的 handler，按固定公式和舍入规则计算。
 */
const calculateLoanPayment: MiniTool = {
  name: 'calculate-loan-payment',
  description: '按等额本息方式计算贷款月供、总利息、还款总额',
  inputSchema: {
    type: 'object',
    properties: {
      principal: { type: 'number', description: '贷款本金（元）' },
      annualRate: { type: 'number', description: '年利率（百分比，如 3.25 表示 3.25%）' },
      years: { type: 'number', description: '贷款年限（年）' }
    },
    required: ['principal', 'annualRate', 'years']
  },
  handler: (args) => {
    // 1. 读取贷款本金、年利率和期限，将利率和期限换算为月度单位。
    const p = args.principal as number
    const annualRate = args.annualRate as number
    const years = args.years as number

    const r = annualRate / 12 / 100 // 月利率
    const n = years * 12 // 总期数
    // 2. 零利率直接均摊本金，其余情况用等额本息公式计算月供。
    if (r === 0) {
      return `无息贷款，每月需还 ${(p / n).toFixed(2)} 元`
    }
    const monthly = (p * r * Math.pow(1 + r, n)) / (Math.pow(1 + r, n) - 1)
    // 3. 计算总额和利息，按原有格式输出金额。
    const total = monthly * n
    const interest = total - p
    return JSON.stringify(
      {
        月供: Number(monthly.toFixed(2)),
        还款总额: Number(total.toFixed(2)),
        总利息: Number(interest.toFixed(2))
      },
      null,
      2
    )
  }
}

/** 按工具名将 Markdown 中的引用关联到本地实现。 */
const TOOL_REGISTRY: Record<string, MiniTool> = {
  'calculate-loan-payment': calculateLoanPayment
}

/** 技能目录。支持环境变量覆盖，安装版默认从随包发布的资源读取。 */
const SKILLS_DIR =
  process.env.SKILLS_DIR ??
  (electronApp?.isPackaged
    ? join(process.resourcesPath, 'skills')
    : join(process.cwd(), 'src', 'main', 'infrastructure', 'skills'))

/** 解析工程约定的 Markdown 文件头和正文，返回技能信息和工具名。 */
function parseSkillMd(md: string): {
  name: string
  description: string
  instructions: string
  toolNames: string[]
} {
  // 1. 统一文件内容的换行，再按两个 --- 分隔符提取元数据和正文。
  const normalized = md.replace(/\r\n/g, '\n')
  const match = normalized.match(/^---\n([\s\S]*?)\n---\n?([\s\S]*)$/)
  if (!match) throw new Error('skill md 必须以 YAML frontmatter 开头')
  const [, header, body] = match

  // 2. 解析名称、描述和单行工具列表，去掉空白条目。
  const name = (header.match(/^name:\s*(.+)$/m)?.[1] ?? '').trim()
  const description = (header.match(/^description:\s*(.+)$/m)?.[1] ?? '').trim()
  const toolsRaw = header.match(/^tools:\s*\[(.*)\]$/m)?.[1] ?? ''
  const toolNames = toolsRaw
    .split(',')
    .map((s) => s.trim())
    .filter(Boolean)

  // 3. 保留 Markdown 正文作为激活时提供给模型的操作说明。
  return { name, description, instructions: body.trim(), toolNames }
}

/** 扫描 Markdown 技能文件并关联实际的工具实现。 */
function loadSkills(): Skill[] {
  // 1. 检查技能目录，缺失时记录路径并返回空清单。
  if (!existsSync(SKILLS_DIR)) {
    console.warn(`[Skills] 未找到技能目录：${SKILLS_DIR}`)
    return []
  }
  // 2. 逐个读取 Markdown，解析定义并将已注册的工具绑定到技能。
  return readdirSync(SKILLS_DIR)
    .filter((f) => f.endsWith('.md'))
    .map((f) => {
      const { name, description, instructions, toolNames } = parseSkillMd(
        readFileSync(join(SKILLS_DIR, f), 'utf-8')
      )
      const tools = toolNames.map((n) => TOOL_REGISTRY[n]).filter((t): t is MiniTool => Boolean(t))
      console.log(`[Skills] 加载技能 ${name}（${f}，工具：${tools.map((t) => t.name).join('、')}）`)
      return { name, description, instructions, tools }
    })
}

/** 模块加载时读取技能定义，供后续 Agent 请求复用。 */
export const SKILLS: Skill[] = loadSkills()

/** 生成初始系统提示使用的技能简介，只包含名称和描述。 */
export function buildSkillCatalog(): string {
  if (SKILLS.length === 0) return '（无可用技能）'
  return SKILLS.map((s) => `- ${s.name}：${s.description}`).join('\n')
}

/** 按模型提供的名称查找技能，供激活时读取正文和工具。 */
export function getSkill(name: string): Skill | undefined {
  return SKILLS.find((s) => s.name === name)
}
