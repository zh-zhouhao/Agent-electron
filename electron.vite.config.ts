import { defineConfig, externalizeDepsPlugin } from 'electron-vite'
import { resolve } from 'path'

export default defineConfig({
  main: {
    plugins: [externalizeDepsPlugin()],
    build: {
      rollupOptions: {
        input: {
          index: resolve(__dirname, 'src/main/index.ts'),
          worker: resolve(__dirname, 'src/main/infrastructure/workers/cpu-worker.ts')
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
