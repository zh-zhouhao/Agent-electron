import { renderMarkdown } from './markdown'

export function initChat(): void {
  const messagesEl = document.getElementById('chatMessages')
  const inputEl = document.getElementById('chatInput') as HTMLInputElement | null
  const sendBtn = document.getElementById('chatSend')
  const loanExampleBtn = document.querySelector<HTMLButtonElement>('#chatLoanExample')
  const newBtn = document.getElementById('chatNew')
  const clearBtn = document.getElementById('chatClear')
  const sessionsEl = document.getElementById('chatSessions')

  if (!messagesEl || !inputEl || !sendBtn || !loanExampleBtn || !newBtn || !clearBtn || !sessionsEl)
    return

  let currentSessionId = ''
  let isRunning = false

  // 发送/停止按钮状态切换：生成中禁用输入、按钮变「停止」
  const setRunning = (running: boolean): void => {
    isRunning = running
    sendBtn.textContent = running ? '停止' : '发送'
    sendBtn.classList.toggle('chat-send-stop', running)
    inputEl.disabled = running
    loanExampleBtn.disabled = running
  }

  const cancel = async (): Promise<void> => {
    if (!currentSessionId) return
    await window.api.cancelChat(currentSessionId)
  }

  const scrollBottom = (): void => {
    messagesEl.scrollTop = messagesEl.scrollHeight
  }

  const appendUser = (text: string): void => {
    const div = document.createElement('div')
    div.className = 'chat-msg chat-msg-user'
    div.textContent = text
    messagesEl.appendChild(div)
    scrollBottom()
  }

  const appendAssistant = (markdown: string): void => {
    const div = document.createElement('div')
    div.className = 'chat-msg chat-msg-assistant'
    div.innerHTML = renderMarkdown(markdown)
    messagesEl.appendChild(div)
    scrollBottom()
  }

  const appendLog = (text: string): void => {
    const div = document.createElement('div')
    div.className = 'chat-msg chat-msg-log'
    div.textContent = text
    messagesEl.appendChild(div)
    scrollBottom()
  }

  // 工具调用过程：折叠面板（默认收起，点击展开看每一步）
  const buildStepsDetails = (steps: string[]): HTMLDetailsElement => {
    const details = document.createElement('details')
    details.className = 'chat-msg-log-group'
    const summary = document.createElement('summary')
    summary.textContent = `🔧 工具调用过程（${steps.length} 步）`
    details.appendChild(summary)
    for (const step of steps) {
      const div = document.createElement('div')
      div.className = 'chat-msg-log'
      div.textContent = step
      details.appendChild(div)
    }
    return details
  }

  // 渲染会话列表（当前会话高亮）
  const renderSessions = async (): Promise<void> => {
    const sessions = await window.api.listSessions()
    sessionsEl.textContent = ''
    for (const s of sessions) {
      const chip = document.createElement('button')
      chip.className = 'session-chip' + (s.id === currentSessionId ? ' session-chip-active' : '')
      chip.textContent = s.title || '新会话'
      chip.title = s.title
      chip.addEventListener('click', () => void switchTo(s.id))
      sessionsEl.appendChild(chip)
    }
  }

  // 切换会话：加载其历史消息并重新渲染 UI
  const switchTo = async (sessionId: string): Promise<void> => {
    if (sessionId === currentSessionId) return
    currentSessionId = sessionId
    messagesEl.textContent = ''
    const msgs = await window.api.getSessionMessages(sessionId)
    for (const m of msgs) {
      if (m.role === 'user') appendUser(m.content)
      else appendAssistant(m.content)
    }
    await renderSessions()
  }

  const send = async (): Promise<void> => {
    const text = inputEl.value.trim()
    if (!text) return

    console.log('[Renderer] 用户点击发送，文本 =', text)

    inputEl.value = ''
    setRunning(true)
    appendUser(text)
    appendLog('⏳ agent 思考中…')

    // 流式打字机：token 逐个到达时，动态追加到 assistant 气泡。
    // 用对象包装 assistantEl：对象属性不会被 TS 闭包窄化，闭包内赋值后闭包外仍能读到非空值。
    const state = { assistantEl: null as HTMLDivElement | null }
    let thinkingEl = messagesEl.lastChild as Node | null
    const unsubscribe = window.api.onChatToken((token) => {
      let el = state.assistantEl
      if (!el) {
        // 第一个 token：移除“思考中”占位，创建 assistant 气泡
        if (thinkingEl && thinkingEl.parentNode === messagesEl) {
          messagesEl.removeChild(thinkingEl)
          thinkingEl = null
        }
        el = document.createElement('div')
        el.className = 'chat-msg chat-msg-assistant'
        messagesEl.appendChild(el)
        state.assistantEl = el
      }
      el.textContent += token
      scrollBottom()
    })

    try {
      const result = await window.api.chat(text, currentSessionId)
      console.log('[Renderer] 收到主进程返回的结果:', result)

      // 用户主动停止：保留已生成的流式内容，不做覆盖
      if (result.cancelled) {
        if (state.assistantEl) {
          // 已有一气泡 → 追加「已停止」标记
          state.assistantEl.textContent += '\n（已停止）'
        } else {
          // 还没 token（如还在工具调用阶段）→ 移除思考中，提示已停止
          if (thinkingEl && thinkingEl.parentNode === messagesEl) {
            messagesEl.removeChild(thinkingEl)
          }
          appendLog('（已停止生成）')
        }
        scrollBottom()
        return
      }

      // 工具调用过程：折叠面板插到 assistant 气泡之前
      if (result.steps.length > 0) {
        const details = buildStepsDetails(result.steps)
        if (state.assistantEl) {
          messagesEl.insertBefore(details, state.assistantEl)
        } else {
          messagesEl.appendChild(details)
        }
      }

      if (state.assistantEl) {
        // 流式已展示纯文本，结束后用 markdown 渲染完整回复
        state.assistantEl.innerHTML = renderMarkdown(result.reply)
      } else {
        // 无流式 token（如纯工具调用后无文字），移除“思考中”并展示结果
        if (thinkingEl && thinkingEl.parentNode === messagesEl) {
          messagesEl.removeChild(thinkingEl)
        }
        appendAssistant(result.reply)
      }
      scrollBottom()
      await renderSessions()
    } catch (error) {
      if (thinkingEl && thinkingEl.parentNode === messagesEl) {
        messagesEl.removeChild(thinkingEl)
      }
      if (state.assistantEl) messagesEl.removeChild(state.assistantEl)
      appendLog(`❌ ${String(error)}`)
    } finally {
      unsubscribe()
      setRunning(false)
    }
  }

  sendBtn.addEventListener('click', () => {
    if (isRunning) void cancel()
    else void send()
  })
  inputEl.addEventListener('keydown', (e) => {
    if (e.key === 'Enter' && !isRunning) void send()
  })

  // 填入内置 Skill 的示例问题，用户可以编辑后通过正常聊天流程发送。
  loanExampleBtn.addEventListener('click', () => {
    inputEl.value = '请用贷款计算技能，算一下本金 200 万、年利率 3.25%、期限 30 年的等额本息月供。'
    inputEl.focus()
  })

  // 新建会话
  newBtn.addEventListener('click', async () => {
    const meta = await window.api.createSession()
    currentSessionId = meta.id
    messagesEl.textContent = ''
    await renderSessions()
    inputEl.focus()
  })

  // 清空当前会话（保留会话壳子，清空历史）
  clearBtn.addEventListener('click', async () => {
    if (!currentSessionId) return
    await window.api.clearSession(currentSessionId)
    messagesEl.textContent = ''
    await renderSessions()
  })

  // 初始化：加载会话列表；有历史则切到最近一个，否则新建一个空会话
  void (async () => {
    const sessions = await window.api.listSessions()
    if (sessions.length > 0) {
      currentSessionId = sessions[0].id
      const msgs = await window.api.getSessionMessages(currentSessionId)
      for (const m of msgs) {
        if (m.role === 'user') appendUser(m.content)
        else appendAssistant(m.content)
      }
    } else {
      const meta = await window.api.createSession()
      currentSessionId = meta.id
    }
    await renderSessions()
  })()
}
