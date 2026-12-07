export const API_BASE_URL = (
  import.meta.env.VITE_API_BASE_URL || 'http://localhost:8000'
).replace(/\/+$/, '')

export const SSE_URL = (
  import.meta.env.VITE_SSE_URL?.trim() || 'http://localhost:8001/events'
)
