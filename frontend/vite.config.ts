import react from '@vitejs/plugin-react'
import { defineConfig } from 'vitest/config'

export default defineConfig({
  plugins: [react()],
  build: {
    // The packages in the bundle ask that their copyright and license go with each
    // copy, and the build strips both from the script. The page links to this file.
    // It has no hash in its name, so it stays out of assets/, which browsers keep
    // for a year. As .txt, it opens in the browser; .md would be downloaded.
    license: { fileName: 'licenses.txt' },
  },
  server: {
    // The dev server forwards API calls to the backend under its own origin,
    // so the backend never has to allow requests from another origin.
    proxy: {
      '/api/': {
        target: 'http://127.0.0.1:8000',
        rewrite: (path) => path.replace(/^\/api/, ''),
      },
    },
  },
  test: {
    environment: 'jsdom',
    setupFiles: ['./src/test/setup.ts'],
  },
})
