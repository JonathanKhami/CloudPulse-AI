import { useEffect, useState } from 'react'

export function useHealth() {
  const [health, setHealth] = useState<'Checking API' | 'API connected' | 'API offline'>('Checking API')
  const [attempt, setAttempt] = useState(0)
  function checkHealth() {
    setHealth('Checking API')
    setAttempt((previous) => previous + 1)
  }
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
    window.addEventListener('online', checkHealth)
    return () => {
      window.removeEventListener('online', checkHealth)
      active = false
      controller.abort()
      window.clearTimeout(timer)
    }
  }, [attempt])
  return { health, checkHealth }
}
