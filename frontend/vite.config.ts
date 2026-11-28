import react from '@vitejs/plugin-react'
import { defineConfig } from 'vite'

// Rotas da API (PLANO, seção 2.5). Em `npm run dev` vão para o FastAPI local; no deploy o
// próprio FastAPI serve o front (FRONTEND_DIR=frontend/dist), então é a mesma origem.
const ROTAS_API = ['/api', '/relatos', '/avaliacao', '/painel', '/decisoes', '/pendencias', '/avisos', '/execucoes', '/replay', '/saude']
const BACKEND = process.env.BACKEND_URL ?? 'http://localhost:8000'

export default defineConfig({
  // caminhos relativos: o build funciona servido em / ou em qualquer subpasta
  base: './',
  plugins: [react()],
  server: {
    proxy: Object.fromEntries(ROTAS_API.map((r) => [r, { target: BACKEND, changeOrigin: true }])),
  },
})
