import { defineConfig } from '@playwright/test'

const local = 'http://127.0.0.1:31423'
const remote = process.env.RELAY_SITE
export default defineConfig({
  testDir: 'tests',
  workers: 1,
  reporter: 'list',
  use: {
    baseURL: remote || local,
    viewport: { width: 1440, height: 960 },
    permissions: ['clipboard-read', 'clipboard-write'],
    trace: 'retain-on-failure',
  },
  webServer:
    remote || process.env.RELAY_OFFLINE_ONLY
      ? undefined
      : {
          command:
            'node node_modules/vite/bin/vite.js preview --host 127.0.0.1 --port 31423 --strictPort',
          url: local,
          reuseExistingServer: false,
        },
})
