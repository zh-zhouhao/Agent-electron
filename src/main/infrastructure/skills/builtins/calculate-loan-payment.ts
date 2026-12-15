import type { MiniTool } from '../../mcp/protocol/types'

/** 等额本息计算工具，由 loan-calculator.md 通过工具名引用。 */
export const calculateLoanPayment: MiniTool = {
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
