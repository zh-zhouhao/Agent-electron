import { IPC, type ChatEventChannel } from '../../../shared/ipc/channels'
import type { ChatService } from '../../application/chat/chat-service'
import { handleRequest, requireSessionId } from './handle-request'

/** 只连接窗口与应用服务，具体问答流程从 ChatService.send 开始阅读。 */
export function registerChatHandlers(chat: ChatService): void {
  handleRequest('chat', (event, message, sessionId) => {
    // 1. 校验页面输入，避免无效请求占用任务或启动 Agent。
    if (typeof message !== 'string' || !message.trim()) throw new Error('请输入问题')
    const id = requireSessionId(sessionId)

    // 2. 只向发起请求的页面推送分片。窗口关闭后不再操作已销毁的 WebContents。
    const push = (channel: ChatEventChannel, text: string): void => {
      if (!event.sender.isDestroyed()) event.sender.send(channel, text)
    }
    // 3. 实时消息走上面的推送通道，最终回复作为本次 invoke 的返回值。
    return chat.send(message, id, {
      token: (text) => push(IPC.onChatToken, text),
      step: (text) => push(IPC.onChatStep, text)
    })
  })

  handleRequest('cancelChat', (_event, id) => chat.cancel(requireSessionId(id)))
  handleRequest('getTaskStatus', (_event, id) => chat.status(requireSessionId(id)))
}
