import react from '@vitejs/plugin-react';
import { defineConfig } from 'vitest/config';

export default defineConfig({
  plugins: [react()],
  build: { target: 'es2022', license: { fileName: 'licenses.md' } },
  test: { setupFiles: ['tests/setup.ts'], environment: 'jsdom', include: ['tests/**/*.test.{ts,tsx}'] },
});
