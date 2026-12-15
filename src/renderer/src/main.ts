// 1. 通过统一入口加载渲染进程的全局样式，避免 HTML 直接依赖构建路径。
// 2. 继续使用原有 renderer.ts 作为聊天页面实现，保持业务行为和事件流不变。
// 3. 让 Vite 从一个明确的 TypeScript 入口开始构建渲染层，方便后续拆分模块。
import '../assets/main.css'
import './renderer'
