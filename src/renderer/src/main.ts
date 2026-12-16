// 1. index.html 从这里进入，Vite 负责加载页面样式和各业务模块。
import './styles/main.css'
import { initIcons } from './utils/icons'
import { initWorkspace } from './features/workspace/workspace'
import { initChat } from './features/chat/chat-controller'
import { initKnowledge } from './features/knowledge/knowledge-controller'

// 2. 等页面元素就绪，再分别绑定聊天窗口和知识库面板的交互事件。
window.addEventListener('DOMContentLoaded', () => {
  initIcons()
  const { closeDrawer } = initWorkspace()
  initChat(closeDrawer)
  initKnowledge()
})
