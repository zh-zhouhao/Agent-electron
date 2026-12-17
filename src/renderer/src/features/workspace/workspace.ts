/** 窄窗口把左侧会话栏改成抽屉。抽屉临时开关不改变宽窗口下用户保存的偏好。 */
export function initWorkspace(): { closeDrawer: () => void } {
  const workspace = document.querySelector<HTMLElement>('#workspace')!
  const app = document.querySelector<HTMLElement>('#app')!
  const sidebar = document.querySelector<HTMLElement>('#sidebar')!
  const shade = document.querySelector<HTMLElement>('#sidebarShade')!
  const show = document.querySelector<HTMLButtonElement>('#showSessions')!
  const hide = document.querySelector<HTMLButtonElement>('#hideSessions')!
  const search = document.querySelector<HTMLInputElement>('#sessionSearch')!
  const narrow = window.matchMedia('(max-width: 840px)')

  // 1. 抽屉打开时，键盘焦点也应留在抽屉内。
  function setOpen(open: boolean): void {
    sidebar.hidden = !open
    app.classList.toggle('sidebar-hidden', !open)
    show.hidden = open
    workspace.inert = open && narrow.matches
    shade.hidden = !workspace.inert
    if (open && narrow.matches) search.focus()
  }
  function restore(): void {
    setOpen(!narrow.matches && localStorage.getItem('sidebar') !== 'closed')
  }
  function toggle(): void {
    setOpen(sidebar.hidden)
    if (sidebar.hidden) show.focus()
    if (!narrow.matches) localStorage.setItem('sidebar', sidebar.hidden ? 'closed' : 'open')
  }
  restore()
  narrow.addEventListener('change', restore)
  for (const button of [show, hide, shade]) button.addEventListener('click', toggle)

  // 2. 菜单和键盘共用操作入口，禁用状态以页面上的真实按钮为准。
  const dialog = document.querySelector<HTMLDialogElement>('#actionsDialog')!
  const create = document.querySelector<HTMLButtonElement>('#chatNew')!
  const knowledge = document.querySelector<HTMLButtonElement>('#knowledgeOpen')!
  const actions = {
    chatNew: () => create.click(),
    knowledgeOpen: () => knowledge.click(),
    toggleSidebar: toggle,
    sessionSearch: () => {
      setOpen(true)
      search.focus()
      search.select()
    }
  }
  const keys = new Map<string, () => void>()
  const mac = navigator.userAgent.includes('Macintosh')
  for (const label of document.querySelectorAll<HTMLElement>('kbd[data-key]')) {
    label.textContent = (mac ? '⌘ ' : 'Ctrl ') + label.dataset.key
  }
  const commands = dialog.querySelectorAll<HTMLButtonElement>('button[data-button]')
  for (const button of commands) {
    const action = actions[button.dataset.button as keyof typeof actions]
    const key = button.querySelector<HTMLElement>('kbd')!.dataset.key!
    keys.set(key, action)
    button.addEventListener('click', () => {
      dialog.close()
      action()
    })
  }
  function openActions(): void {
    for (const button of commands) {
      button.disabled = button.dataset.button === 'chatNew' && create.disabled
    }
    dialog.showModal()
  }
  document.querySelector('#quickActions')!.addEventListener('click', openActions)
  document.querySelector('#shortcuts')!.addEventListener('click', openActions)
  document.querySelector('#actionsClose')!.addEventListener('click', () => dialog.close())
  document.addEventListener('keydown', (event) => {
    if (event.isComposing || document.querySelector('dialog[open], :popover-open')) return
    if (event.key === 'Escape' && !shade.hidden && !search.value) toggle()
    if (!(mac ? event.metaKey : event.ctrlKey) || event.altKey || event.shiftKey) return
    const action = keys.get(event.key.toUpperCase())
    if (action) {
      event.preventDefault()
      action()
    }
  })

  // 3. 主题仅保存在本机，不随问题发给 Agent。
  const theme = document.querySelector<HTMLButtonElement>('#theme')!
  function setTheme(dark: boolean): void {
    document.documentElement.dataset.theme = dark ? 'dark' : 'light'
    theme.title = dark ? '切换到浅色模式' : '切换到深色模式'
    theme.setAttribute('aria-label', theme.title)
  }
  const savedTheme = localStorage.getItem('theme')
  setTheme(
    savedTheme ? savedTheme === 'dark' : window.matchMedia('(prefers-color-scheme: dark)').matches
  )
  theme.addEventListener('click', () => {
    setTheme(document.documentElement.dataset.theme !== 'dark')
    localStorage.setItem('theme', document.documentElement.dataset.theme!)
  })

  return {
    closeDrawer: () => {
      if (narrow.matches) setOpen(false)
    }
  }
}
