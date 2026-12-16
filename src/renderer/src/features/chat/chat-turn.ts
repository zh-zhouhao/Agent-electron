import type { ChatReply } from '../../../../shared/types/chat'
import { renderMarkdown } from '../../utils/markdown'

const STEP_PREVIEW_LENGTH = 46

interface ChatTurn {
  token: (text: string) => void
  step: (text: string) => void
  finish: (result: ChatReply) => void
}

/** 单步结果只做文本展示，工具返回的 HTML 和 Markdown 均不作为页面代码执行。 */
function stepRow(text: string): HTMLDivElement {
  const row = document.createElement('div')
  row.className = 'chat-msg-log'
  row.textContent = text
  return row
}

/** 管理一轮回答的步骤面板和回复气泡，两类事件可交错到达。 */
export function createChatTurn(messages: HTMLElement): ChatTurn {
  // 1. 预留面板位置。没有工具步骤时保持隐藏，第一条步骤到达后再显示。
  const details = document.createElement('details')
  details.className = 'chat-msg-log-group'
  details.hidden = true
  const summary = document.createElement('summary')
  const rows = document.createElement('div')
  details.append(summary, rows)
  const answer = document.createElement('div')
  answer.className = 'chat-msg chat-msg-log'
  answer.setAttribute('role', 'status')
  answer.setAttribute('aria-busy', 'true')
  answer.textContent = '正在处理…'
  messages.append(details, answer)

  // 分片可能密集到达，一帧内只读取一次布局，避免每个 token 都触发重排。
  let scrollQueued = false
  function scrollBottom(): void {
    if (scrollQueued) return
    scrollQueued = true
    requestAnimationFrame(() => {
      scrollQueued = false
      if (answer.isConnected) messages.scrollTop = messages.scrollHeight
    })
  }
  scrollBottom()

  // 2. 展示最新一步的简短预览，用户可展开查看完整的参数、结果和来源。
  function step(text: string): void {
    rows.append(stepRow(text))
    details.hidden = false
    const preview =
      text.length > STEP_PREVIEW_LENGTH ? text.slice(0, STEP_PREVIEW_LENGTH) + '…' : text
    summary.textContent = `执行中（${rows.childElementCount} 步） ${preview}`
    scrollBottom()
  }

  // 3. 首个分片抵达时移除占位文本。完整 Markdown 仅在收到终态后渲染。
  const partial = document.createTextNode('')
  function token(text: string): void {
    if (!partial.parentNode) {
      answer.className = 'chat-msg chat-msg-assistant'
      answer.replaceChildren(partial)
    }
    partial.appendData(text)
    scrollBottom()
  }

  function finish(result: ChatReply): void {
    // 4. 使用最终快照校准步骤，保留展开状态。停止或异常时仍保留已收到的步骤。
    if (result.steps.length) rows.replaceChildren(...result.steps.map(stepRow))
    if (rows.childElementCount) {
      details.hidden = false
      summary.textContent = `执行过程（${rows.childElementCount} 步）`
    } else {
      details.remove()
    }

    // 5. 主动停止时保留部分回复，正常结束时用最终回答覆盖流式文本。
    if (result.cancelled) {
      if (partial.length) partial.appendData('\n（已停止）')
      else answer.textContent = '（已停止生成）'
    } else {
      answer.className = 'chat-msg chat-msg-assistant'
      answer.innerHTML = renderMarkdown(result.reply)
    }
    answer.setAttribute('aria-busy', 'false')
    scrollBottom()
  }

  return { token, step, finish }
}
