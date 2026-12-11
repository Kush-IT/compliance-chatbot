import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'

// In development (npm run dev) API calls go to the FastAPI server on port 8000.
const api = { target: 'http://127.0.0.1:8000', changeOrigin: true }

export default defineConfig({
  plugins: [react()],
  server: { proxy: { '/ask': api, '/feedback': api, '/health': api } },
})
