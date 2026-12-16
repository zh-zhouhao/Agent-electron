import type { ChatHistoryItem } from '../../../../shared/types/session'
import { icon } from '../../utils/icons'
import { renderMarkdown } from '../../utils/markdown'
import { notify } from '../../utils/notice'

/** 回复正文与操作按钮分开。复制使用原始 Markdown，不夹带执行日志或页面样式。 */
export function renderAnswer(answer: HTMLElement, text: string): void {
  answer.className = 'chat-msg chat-msg-assistant'
  answer.innerHTML = renderMarkdown(text)
  const copy = document.createElement('button')
  copy.className = 'icon-button copy-answer'
  copy.setAttribute('aria-label', '复制回答')
  copy.title = '复制回答'
  copy.append(icon('copy'))
  copy.addEventListener('click', async () => {
    try {
      await navigator.clipboard.writeText(text)
      copy.replaceChildren(icon('check'))
      window.setTimeout(() => copy.replaceChildren(icon('copy')), 1400)
    } catch {
      notify('复制失败，请选中文字后手动复制')
    }
  })
  answer.append(copy)
}

interface ChatMessages {
  list: HTMLElement
  hasContent(): boolean
  restore(history: ChatHistoryItem[]): void
  appendQuestion(text: string): void
}

/** 阅读位置只由消息视口管理。流式文本、最终 Markdown 和编辑框高度变化共用同一套规则。 */
export function createChatMessages(): ChatMessages {
  const stage = document.querySelector<HTMLElement>('#chatStage')!
  const viewport = document.querySelector<HTMLElement>('#chatScroll')!
  const list = document.querySelector<HTMLElement>('#chatMessages')!
  const bottom = document.querySelector<HTMLButtonElement>('#chatBottom')!
  let following = true

  // 1. 手动向上翻阅时暂停跟随。回到底部、主动提问、切换会话时才恢复。
  function follow(): void {
    following = true
    bottom.hidden = true
    viewport.scrollTop = viewport.scrollHeight
  }
  function updatePosition(): void {
    const remaining = viewport.scrollHeight - viewport.clientHeight - viewport.scrollTop
    following = remaining <= 24
    bottom.hidden = following
  }
  viewport.addEventListener('scroll', updatePosition)
  bottom.addEventListener('click', follow)
  list.addEventListener('click', (event) => {
    if (event.target instanceof Element && event.target.closest('summary')) following = false
  })

  // 2. 只在布局尺寸真正变化时定位，避免每个 token 强制重排或把阅读位置拉回底部。
  const observer = new ResizeObserver(() => {
    if (following) follow()
    else updatePosition()
  })
  observer.observe(list)
  observer.observe(viewport)

  function message({ role, content }: ChatHistoryItem): HTMLElement {
    const entry = document.createElement('div')
    if (role === 'assistant') renderAnswer(entry, content)
    else {
      entry.className = 'chat-msg chat-msg-user'
      entry.textContent = content
    }
    return entry
  }

  // 3. 批量恢复历史只定位一次。空会话不创建占位消息，也不额外占用滚动高度。
  function restore(history: ChatHistoryItem[]): void {
    list.replaceChildren(...history.map(message))
    stage.classList.toggle('is-empty', history.length === 0)
    follow()
  }
  function appendQuestion(text: string): void {
    stage.classList.remove('is-empty')
    list.append(message({ role: 'user', content: text }))
    follow()
  }
  return { list, hasContent: () => list.childElementCount > 0, restore, appendQuestion }
}
