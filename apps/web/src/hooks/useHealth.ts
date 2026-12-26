import { useEffect, useState } from 'react'

export function useHealth() {
  const [health, setHealth] = useState<'Checking API' | 'API connected' | 'API offline'>('Checking API')
  useEffect(() => {
    let active = true
    let timer: number
    const controller = new AbortController()
    async function poll() {
      try {
        const response = await fetch('/health', {
          cache: 'no-store',
          signal: AbortSignal.any([controller.signal, AbortSignal.timeout(4500)]),
        })
        const body = await response.json()
        if (!response.ok || body.status !== 'ok' || body.service !== 'cloudpulse-api')
          throw new Error('Unavailable')
        if (active) setHealth('API connected')
      } catch {
        if (active) setHealth('API offline')
      } finally {
        if (active) timer = window.setTimeout(poll, 30000)
      }
    }
    void poll()
    return () => {
      active = false
      controller.abort()
      window.clearTimeout(timer)
    }
  }, [])
  return health
}
