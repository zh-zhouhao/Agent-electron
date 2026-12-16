import { renderMarkdown } from '../../utils/markdown'
import { createChatTurn } from './chat-turn'

/** 负责页面交互和会话切换。每轮回复的渲染与订阅独立管理。 */
export function initChat(): void {
  const messages = document.querySelector<HTMLElement>('#chatMessages')!
  const input = document.querySelector<HTMLInputElement>('#chatInput')!
  const sendButton = document.querySelector<HTMLButtonElement>('#chatSend')!
  const loanExampleButton = document.querySelector<HTMLButtonElement>('#chatLoanExample')!
  const newSessionButton = document.querySelector<HTMLButtonElement>('#chatNew')!
  const clearSessionButton = document.querySelector<HTMLButtonElement>('#chatClear')!
  const sessions = document.querySelector<HTMLElement>('#chatSessions')!

  let sessionId = ''
  let state: 'loading' | 'running' | 'ready' = 'loading'

  // 1. 一个窗口只订阅一轮流式回复。加载历史或生成中禁止更换会话，避免串台。
  function setState(next: typeof state): void {
    state = next
    const running = state === 'running'
    const busy = state !== 'ready'
    sendButton.textContent = running ? '停止' : '发送'
    sendButton.classList.toggle('chat-send-stop', running)
    sendButton.disabled = state === 'loading' || !sessionId
    newSessionButton.disabled = busy
    clearSessionButton.disabled = busy || !sessionId
    loanExampleButton.disabled = busy || !sessionId
    input.disabled = busy || !sessionId
    for (const chip of sessions.querySelectorAll('button')) chip.disabled = busy
    if (!busy && !document.querySelector('dialog[open]')) input.focus()
  }

  /** 仅已完成的模型回复按 Markdown 排版。用户输入和状态提示按纯文本显示。 */
  function appendMessage(role: 'user' | 'assistant' | 'log', text: string): void {
    const entry = document.createElement('div')
    entry.className = `chat-msg chat-msg-${role}`
    if (role === 'assistant') entry.innerHTML = renderMarkdown(text)
    else entry.textContent = text
    messages.append(entry)
    messages.scrollTop = messages.scrollHeight
  }

  async function renderSessions(): Promise<void> {
    const items = await window.api.listSessions()
    sessions.replaceChildren()
    for (const item of items) {
      const chip = document.createElement('button')
      chip.className = 'session-chip'
      chip.disabled = state !== 'ready'
      chip.title = item.title || '新会话'
      chip.textContent = chip.title
      if (item.id === sessionId) {
        chip.classList.add('session-chip-active')
        chip.setAttribute('aria-current', 'true')
      }
      chip.addEventListener('click', () => {
        if (item.id !== sessionId) void loadSession('switch', item.id)
      })
      sessions.append(chip)
    }
  }

  // 刷新会话标题失败不影响已完成的回复，单独展示提示。
  async function refreshSessions(): Promise<void> {
    try {
      await renderSessions()
    } catch (error) {
      appendMessage('log', `会话列表刷新失败，${String(error)}`)
    }
  }

  // 2. 首次进入时打开最近一次会话。新建、清空和切换后统一从主进程恢复历史。
  async function loadSession(
    action: 'initial' | 'create' | 'clear' | 'switch',
    target = sessionId
  ): Promise<void> {
    setState('loading')
    try {
      if (action === 'initial') target = (await window.api.listSessions())[0]?.id
      if (action === 'create' || !target) target = (await window.api.createSession()).id
      if (action === 'clear') await window.api.clearSession(target)
      const history = await window.api.getSessionMessages(target)
      sessionId = target
      messages.replaceChildren()
      for (const message of history) appendMessage(message.role, message.content)
      await refreshSessions()
    } catch (error) {
      appendMessage('log', `会话加载失败，${String(error)}`)
    } finally {
      setState('ready')
    }
  }

  // 3. 先建立监听，再发起请求，确保第一条步骤和第一段文字都能接收到。
  async function send(): Promise<void> {
    const text = input.value.trim()
    if (!text || !sessionId || state !== 'ready') return
    input.value = ''
    setState('running')
    appendMessage('user', text)
    const turn = createChatTurn(messages)
    const unsubscribeToken = window.api.onChatToken(turn.token)
    const unsubscribeStep = window.api.onChatStep(turn.step)

    try {
      const result = await window.api.chat(text, sessionId)
      turn.finish(result)
      if (!result.cancelled) await refreshSessions()
    } catch (error) {
      turn.finish({ reply: `请求失败，${String(error)}`, steps: [] })
    } finally {
      // 4. 正常完成、停止、异常均注销订阅。下一轮只更新自己的气泡。
      unsubscribeToken()
      unsubscribeStep()
      setState('ready')
    }
  }

  sendButton.addEventListener('click', async () => {
    if (state !== 'running') return send()
    try {
      await window.api.cancelChat(sessionId)
    } catch (error) {
      appendMessage('log', `停止生成失败，${String(error)}`)
    }
  })
  input.addEventListener('keydown', (event) => {
    if (event.key === 'Enter' && !event.isComposing) void send()
  })
  // 5. 示例仅填入问题，用户确认后仍通过同一个 send() 发起请求。
  loanExampleButton.addEventListener('click', () => {
    input.value = '请用贷款计算技能，算一下本金 200 万、年利率 3.25%、期限 30 年的等额本息月供。'
    input.focus()
  })
  newSessionButton.addEventListener('click', () => void loadSession('create'))
  clearSessionButton.addEventListener('click', () => void loadSession('clear'))
  void loadSession('initial')
}
