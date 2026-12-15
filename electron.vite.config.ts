import { defineConfig, externalizeDepsPlugin } from 'electron-vite'
import { resolve } from 'path'

export default defineConfig({
  main: {
    // 手搓 MiniMCP 后不再依赖 SDK/zod，只需常规 externalize（node_modules 依赖当运行时 require）。
    plugins: [externalizeDepsPlugin()],
    build: {
      rollupOptions: {
        input: {
          index: resolve(__dirname, 'src/main/index.ts'),
          worker: resolve(__dirname, 'src/main/infrastructure/workers/cpu-worker.ts'),
          // TypeScript MCP Server 的子进程入口，输出到 out/main/stdio-server.js。
          'stdio-server': resolve(__dirname, 'src/main/infrastructure/mcp/server/stdio-server.ts')
        }
      }
    }
  },
  preload: {},
  renderer: {
    server: {
      host: '127.0.0.1',
      port: 3100,
      strictPort: true
    }
  }
})
