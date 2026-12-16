let dismissTimer: number

/** 短提示独立于消息列表，清空或切换会话后不会把操作结果误当作对话历史。 */
export function notify(text: string): void {
  const notice = document.querySelector<HTMLElement>('#notice')!
  clearTimeout(dismissTimer)
  notice.textContent = text
  notice.hidden = false
  dismissTimer = window.setTimeout(() => {
    notice.hidden = true
  }, 3200)
}
