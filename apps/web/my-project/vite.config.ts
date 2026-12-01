import { fileURLToPath, URL } from 'node:url'
import { readFileSync } from 'node:fs'

import { defineConfig, loadEnv, type ProxyOptions } from 'vite'
import vue from '@vitejs/plugin-vue'
import vueDevTools from 'vite-plugin-vue-devtools'
import tailwindcss from '@tailwindcss/vite'

const backend = 'http://localhost:8000'
const tokenFile = new URL('./node_modules/.bubi-local/demo-token.txt', import.meta.url)
function apiProxy(target: string, configuredToken: string): Record<string, ProxyOptions> {
  return {
    '^/bubi/v1(?:/|$)': {
      target,
      changeOrigin: true,
      bypass(req) {
        const host = req.headers.host ?? ''
        const localHost = /^(localhost|127\.0\.0\.1|\[::1\])(?::\d+)?$/i.test(host)
        const localPeer = ['127.0.0.1', '::1', '::ffff:127.0.0.1'].includes(
          req.socket.remoteAddress ?? '',
        )
        const origin = req.headers.origin
        if (!localHost || !localPeer || (origin && origin !== 'http://' + host)) {
          return false
        }
        delete req.headers.authorization
        if (configuredToken) {
          req.headers.authorization = 'Bearer ' + configuredToken
          return
        }
        if (target !== backend) return
        try {
          const token = readFileSync(tokenFile, 'utf8').trim()
          if (token) req.headers.authorization = 'Bearer ' + token
        } catch (error) {
          if ((error as NodeJS.ErrnoException).code !== 'ENOENT') throw error
        }
      },
    },
  }
}

// https://vite.dev/config/
export default defineConfig(({ mode }) => {
  const env = loadEnv(mode, fileURLToPath(new URL('.', import.meta.url)), 'BUBI_')
  const target = env.BUBI_API_ORIGIN ? new URL(env.BUBI_API_ORIGIN).origin : backend
  const proxy = apiProxy(target, env.BUBI_DEMO_TOKEN?.trim() ?? '')
  return {
    plugins: [vue(), vueDevTools(), tailwindcss()],
    server: { proxy },
    preview: { proxy },
    resolve: {
      alias: {
        '@': fileURLToPath(new URL('./src', import.meta.url)),
      },
    },
  }
})
