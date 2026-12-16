import { notify } from '../../utils/notice'
import { createChatMessages } from './chat-messages'
import { createChatTurn } from './chat-turn'
import { createSessionPanel, type SessionAction } from './session-panel'

/** 一个窗口只接收一轮流式回复。会话变更与发送互斥，避免把分片写到另一条对话。 */
export function initChat(closeDrawer: () => void): void {
  const input = document.querySelector<HTMLTextAreaElement>('#chatInput')!
  const sendButton = document.querySelector<HTMLButtonElement>('#chatSend')!
  const loan = document.querySelector<HTMLButtonElement>('#chatLoanExample')!
  const tools = document.querySelector<HTMLButtonElement>('#chatToolExample')!
  const messages = createChatMessages()
  const panel = createSessionPanel(loadSession)
  const drafts = new Map<string, string>()
  let sessionId = ''
  let state: 'loading' | 'running' | 'ready' = 'loading'

  function updateSendButton(): void {
    const running = state === 'running'
    sendButton.classList.toggle('chat-send-stop', running)
    sendButton.setAttribute('aria-label', running ? '停止生成' : '发送')
    sendButton.title = running ? '停止生成' : '发送 (Enter)'
    sendButton.disabled = !running && (input.disabled || !input.value.trim())
  }

  function setState(next: typeof state): void {
    state = next
    const busy = state !== 'ready'
    input.disabled = busy || !sessionId
    loan.disabled = tools.disabled = input.disabled
    panel.setBusy(busy, messages.hasContent())
    updateSendButton()
    if (!busy && !document.querySelector('dialog[open]')) input.focus({ preventScroll: true })
  }

  // 1. 草稿仅留在当前窗口，切换会话时各自恢复。删除会话时一并回收。
  async function openSession(id: string): Promise<void> {
    const history = await window.api.getSessionMessages(id)
    if (sessionId && sessionId !== id) {
      if (input.value) drafts.set(sessionId, input.value)
      else drafts.delete(sessionId)
    }
    sessionId = id
    input.value = drafts.get(id) ?? ''
    messages.restore(history)
    closeDrawer()
  }

  // 2. 先完成持久化，再更新视图。管理其他会话时保留当前的草稿、步骤和滚动位置。
  async function loadSession(action: SessionAction, target = sessionId): Promise<void> {
    if (action !== 'initial' && state !== 'ready') return
    if (action === 'switch' && target === sessionId) {
      closeDrawer()
      input.focus()
      return
    }
    setState('loading')
    try {
      if (action === 'delete') {
        await window.api.deleteSession(target)
        drafts.delete(target)
        if (sessionId === target) {
          sessionId = ''
          input.value = ''
          messages.restore([])
        }
        notify('会话已删除')
      }
      if (action === 'clear') {
        await window.api.clearSession(target)
        if (sessionId === target) messages.restore([])
        notify('已清空会话内容')
      }

      // 3. 删除当前会话后优先打开最近一条。列表为空时始终提供一个可用的会话。
      let items = await window.api.listSessions()
      if (action === 'create' || items.length === 0) {
        const created = await window.api.createSession()
        items = [created, ...items]
      }
      if (action === 'create' || !sessionId) await openSession(items[0].id)
      else if (action === 'switch') await openSession(target)
      if (action !== 'clear') panel.resetSearch()
      panel.render(items, sessionId)
    } catch (error) {
      notify(`会话操作失败，${String(error)}`)
    } finally {
      setState('ready')
    }
  }

  // 4. 先订阅再发送。/clear 复用清空接口，不把命令或确认提示留在聊天记录中。
  async function send(): Promise<void> {
    const text = input.value.trim()
    if (!text || !sessionId || state !== 'ready') return
    input.value = ''
    drafts.delete(sessionId)
    if (text === '/clear') return loadSession('clear')
    setState('running')
    messages.appendQuestion(text)
    const turn = createChatTurn(messages.list)
    const unsubscribeToken = window.api.onChatToken(turn.token)
    const unsubscribeStep = window.api.onChatStep(turn.step)

    try {
      const result = await window.api.chat(text, sessionId)
      turn.finish(result)
      if (!result.cancelled) {
        try {
          panel.render(await window.api.listSessions(), sessionId)
        } catch (error) {
          notify(`会话列表刷新失败，${String(error)}`)
        }
      }
    } catch (error) {
      turn.finish({ reply: `请求失败，${String(error)}`, steps: [] })
    } finally {
      // 5. 正常完成、停止、异常均注销订阅。下一轮只更新自己的回复。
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
      notify(`停止生成失败，${String(error)}`)
    }
  })
  input.addEventListener('input', updateSendButton)
  input.addEventListener('keydown', (event) => {
    if (event.key !== 'Enter' || event.shiftKey || event.isComposing) return
    event.preventDefault()
    void send()
  })

  // 6. 示例只填入文本。已有草稿时另起一行，保留用户尚未发送的内容。
  function insertExample(example: string): void {
    if (!input.value.endsWith(example)) {
      input.value += (input.value.trim() ? '\n' : '') + example
    }
    input.focus()
    updateSendButton()
  }
  loan.addEventListener('click', () =>
    insertExample('请用贷款计算技能，算一下本金 200 万、年利率 3.25%、期限 30 年的等额本息月供。')
  )
  tools.addEventListener('click', () =>
    insertExample('请调用 calculator 计算 123 × 456，再用 get-current-time 告诉我现在几点。')
  )
  void loadSession('initial')
}
