import type { ChatSessionMeta } from '../../../../shared/types/session'
import { icon } from '../../utils/icons'

export type SessionAction = 'initial' | 'switch' | 'create' | 'clear' | 'delete'

interface SessionPanel {
  render(items: ChatSessionMeta[], currentId: string): void
  setBusy(busy: boolean, hasContent: boolean): void
  resetSearch(): void
}

/** 左侧会话栏只负责选择操作对象。所有读写由聊天控制器按顺序执行。 */
export function createSessionPanel(
  onAction: (action: SessionAction, id?: string) => void
): SessionPanel {
  const list = document.querySelector<HTMLElement>('#chatSessions')!
  const search = document.querySelector<HTMLInputElement>('#sessionSearch')!
  const empty = document.querySelector<HTMLElement>('#sessionsEmpty')!
  const count = document.querySelector<HTMLElement>('#sessionCount')!
  const create = document.querySelector<HTMLButtonElement>('#chatNew')!
  const menu = document.querySelector<HTMLElement>('#sessionMenu')!
  const clear = document.querySelector<HTMLButtonElement>('#chatClear')!
  const clearCurrent = document.querySelector<HTMLButtonElement>('#clearCurrent')!
  const confirm = document.querySelector<HTMLDialogElement>('#sessionConfirmDialog')!
  let current: ChatSessionMeta | undefined
  let selected: ChatSessionMeta | undefined
  let busy = true

  // 1. 搜索只匹配本地摘要，隐藏未命中的行，不切换正在阅读的会话。
  function filter(): void {
    const query = search.value.trim().toLowerCase()
    let visible = 0
    for (const row of list.querySelectorAll<HTMLElement>('.session-row')) {
      row.hidden = !row.textContent.toLowerCase().includes(query)
      if (!row.hidden) visible++
    }
    count.textContent = String(visible)
    empty.hidden = visible !== 0
  }
  search.addEventListener('input', filter)
  create.addEventListener('click', () => onAction('create'))

  // 2. 菜单独立于可滚动列表，靠近窗口底部时向上展开。
  function showMenu(item: ChatSessionMeta, button: HTMLButtonElement): void {
    selected = item
    clear.disabled = item.id === current?.id ? clearCurrent.disabled : !item.messageCount
    menu.showPopover()
    const rect = button.getBoundingClientRect()
    const below = rect.bottom + 4
    const top =
      below + menu.offsetHeight < window.innerHeight ? below : rect.top - menu.offsetHeight - 4
    menu.style.left = `${rect.right - menu.offsetWidth}px`
    menu.style.top = `${top}px`
    menu.querySelector<HTMLButtonElement>('button:enabled')?.focus()
  }
  list.addEventListener('scroll', () => menu.hidePopover())
  window.addEventListener('resize', () => menu.hidePopover())

  // 3. 确认框捕获打开菜单时的目标，操作其他会话时不会误删当前会话。
  function ask(action: 'clear' | 'delete', target?: ChatSessionMeta): void {
    if (!target || busy) return
    menu.hidePopover()
    const remove = action === 'delete'
    confirm.querySelector('#confirmTitle')!.textContent = remove ? '删除会话？' : '清空会话内容？'
    confirm.querySelector('#confirmDescription')!.textContent = remove
      ? `「${target.title}」及其全部消息将被删除，无法恢复。`
      : `将清空「${target.title}」的全部消息，保留会话。清空后无法恢复。`
    confirm.querySelector('#sessionConfirm')!.textContent = remove ? '确认删除' : '确认清空'
    confirm.returnValue = ''
    confirm.addEventListener(
      'close',
      () => {
        if (confirm.returnValue === 'confirm') onAction(action, target.id)
      },
      { once: true }
    )
    confirm.showModal()
  }
  clear.addEventListener('click', () => ask('clear', selected))
  document.querySelector('#chatDelete')!.addEventListener('click', () => ask('delete', selected))
  clearCurrent.addEventListener('click', () => {
    document.querySelector<HTMLDialogElement>('#actionsDialog')!.close()
    ask('clear', current)
  })

  // 4. 标题来自用户的第一条消息，始终按纯文本展示。
  function render(items: ChatSessionMeta[], currentId: string): void {
    current = items.find((item) => item.id === currentId)
    list.replaceChildren()
    for (const item of items) {
      const row = document.createElement('div')
      row.className = 'session-row'
      row.dataset.sessionId = item.id
      const chip = document.createElement('button')
      chip.className = 'session-chip'
      chip.dataset.sessionId = item.id
      chip.disabled = busy
      chip.title = item.title
      const title = document.createElement('span')
      title.textContent = item.title
      chip.append(icon('chat'), title)
      if (item.id === currentId) {
        chip.classList.add('session-chip-active')
        chip.setAttribute('aria-current', 'true')
      }
      chip.addEventListener('click', () => onAction('switch', item.id))
      const more = document.createElement('button')
      more.className = 'icon-button session-more'
      more.title = '会话操作'
      more.setAttribute('aria-label', `管理会话 ${item.title}`)
      more.setAttribute('aria-controls', 'sessionMenu')
      more.append(icon('more'))
      more.disabled = busy
      more.addEventListener('click', () => showMenu(item, more))
      row.append(chip, more)
      list.append(row)
    }
    filter()
    list.querySelector('.session-chip-active')?.scrollIntoView({ block: 'nearest' })
  }

  function setBusy(next: boolean, hasContent: boolean): void {
    busy = next
    if (busy) menu.hidePopover()
    create.disabled = busy
    clearCurrent.disabled = busy || !hasContent
    for (const button of list.querySelectorAll('button')) button.disabled = busy
  }

  return {
    render,
    setBusy,
    resetSearch: () => {
      search.value = ''
      filter()
    }
  }
}
