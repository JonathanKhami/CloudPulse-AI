import { useEffect, useState } from 'react'
import { z } from 'zod'

const percent = z.number().min(0).max(100)
const timestamp = z.iso.datetime({ offset: true })
const reading = z.object({ time: timestamp, cpu: percent, memory: percent, disk: percent })
export const device = z.object({
  id: z.string().regex(/^[a-f0-9]{32}$/),
  name: z.string(),
  status: z.enum(['pending', 'online', 'offline', 'revoked']),
  last_seen: timestamp.nullable(),
  latest: reading.nullable(),
})
export const registry = z.object({ devices: z.array(device) })
export const issued = z.object({ device, token: z.string().regex(/^cpd_[A-Za-z0-9_-]{43}$/) })
export const windows = ['15m', '1h', '24h', '7d'] as const
export const history = z.object({ device, window: z.enum(windows), samples: z.array(reading) })
export type Device = z.infer<typeof device>
export type Reading = z.infer<typeof reading>
export type Period = (typeof windows)[number]
export const path = '/api/v1/devices'

// Never carry a previous device or time range into a new chart. Scope each
// request to its polling loop so a late reply can't undo a manual refresh.
export function usePolling<T>(url: string, schema: z.ZodType<T>, revision: number) {
  const [result, setResult] = useState<{ url: string; data?: T }>()
  useEffect(() => {
    const controller = new AbortController()
    let timer: number
    async function poll() {
      const signal = AbortSignal.any([controller.signal, AbortSignal.timeout(8000)])
      try {
        const response = await fetch(url, { signal, cache: 'no-store' })
        if (!response.ok) throw new Error()
        const data = schema.parse(await response.json())
        if (!controller.signal.aborted) setResult({ url, data })
      } catch {
        if (!controller.signal.aborted) setResult({ url })
      }
      if (!controller.signal.aborted) timer = window.setTimeout(poll, 10000)
    }
    void poll()
    return () => {
      controller.abort()
      window.clearTimeout(timer)
    }
  }, [url, schema, revision])
  return result?.url === url ? result : undefined
}
