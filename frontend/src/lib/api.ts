// URL do backend: definida no build (VITE_API_URL). Vazia = mesmo host.
export const API_URL: string = import.meta.env.VITE_API_URL ?? ''

export function apiUrl(path: string): string {
  return `${API_URL.replace(/\/$/, '')}${path.startsWith('/') ? path : `/${path}`}`
}
