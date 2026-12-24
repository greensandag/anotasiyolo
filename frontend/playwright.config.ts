import { mkdtempSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import { defineConfig } from '@playwright/test'

const port = 8799
const python = process.platform === 'win32' ? 'python' : 'python3'

export default defineConfig({
  testDir: 'e2e',
  // Satu server dan satu SQLite dipakai bersama.
  workers: 1,
  use: {
    baseURL: `http://127.0.0.1:${port}`,
    // Opsional: pakai Chromium yang sudah ada, bukan unduhan Playwright.
    launchOptions: { executablePath: process.env.PLAYWRIGHT_CHROMIUM_PATH },
  },
  webServer: {
    command: `${python} run.py --no-browser --port ${port}`,
    cwd: '..',
    url: `http://127.0.0.1:${port}/health`,
    // Folder data sementara, supaya tes tidak pernah menyentuh data asli.
    env: { ANOTASIYOLO_DATA_DIR: mkdtempSync(join(tmpdir(), 'anotasiyolo-')) },
    timeout: 120_000,
  },
})
