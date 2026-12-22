import fs from 'node:fs';
import react from '@vitejs/plugin-react';
import type { Plugin } from 'vite';
import { defineConfig } from 'vitest/config';

// 库里再夹带的别家代码（three 里的解码器）、抄来的文字，licenses.md 里列不到，写在这份里，跟着网页走
const notices: Plugin = {
  name: 'notices',
  generateBundle() {
    this.emitFile({ type: 'asset', fileName: 'THIRD_PARTY_NOTICES.md', source: fs.readFileSync(new URL('./THIRD_PARTY_NOTICES.md', import.meta.url)) });
  },
};

export default defineConfig({
  plugins: [react(), notices],
  build: { target: 'es2022', license: { fileName: 'licenses.md' } },
  test: { setupFiles: ['tests/setup.ts'], environment: 'jsdom', include: ['tests/**/*.test.{ts,tsx}'] },
});
