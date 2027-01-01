import react from '@vitejs/plugin-react'
import { defineConfig } from 'vitest/config'

const backend = 'http://127.0.0.1:8750'
// GitHub Pages cannot send headers, so the browser edition carries its policy in the page. The engine's worker makes the outside requests.
const POLICY = "default-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data: blob:; base-uri 'none'; form-action 'none'; object-src 'none'"

export default defineConfig(({ mode }) => {
  const browser = mode === 'browser'
  return {
    base: browser ? './' : '/', // a project site lives under a folder
    plugins: [react(), browser && {
      name: 'browser-edition-head',
      transformIndexHtml: () => [
        { tag: 'meta', attrs: { 'http-equiv': 'Content-Security-Policy', content: POLICY }, injectTo: 'head-prepend' as const },
        { tag: 'meta', attrs: { name: 'referrer', content: 'no-referrer' }, injectTo: 'head' as const },
      ],
    }],
    worker: { format: 'es' as const },
    build: { chunkSizeWarningLimit: 700, outDir: browser ? 'dist-browser' : 'dist' },
    server: { proxy: { '/api': backend, '/ws': { target: backend, ws: true } } },
    test: { environment: 'jsdom', include: ['src/**/*.test.{ts,tsx}'] },
  }
})
