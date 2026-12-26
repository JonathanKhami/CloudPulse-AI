import { useCallback, useEffect, useRef, useState } from 'react'
import { reportSchema, type Report, type Source, type Rule, type Scenario, type Service } from './model'

export type Controller = ReturnType<typeof useReport>
export function useReport(source: Source) {
  const [report, setReport] = useState<Report>()
  const [offline, setOffline] = useState(false)
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  const ticket = useRef(0)
  const saving = useRef(false)
  const path = '/api/v1/incidents/' + source

  const request = useCallback(
    async (url: string, method = 'GET', body?: object) => {
      const editing = method !== 'GET'
      if (saving.current) return false
      const id = ++ticket.current
      if (editing) {
        saving.current = true
        setBusy(true)
        setError('')
      }
      try {
        const response = await fetch(url, {
          method,
          cache: 'no-store',
          signal: AbortSignal.timeout(6500),
          ...(body
            ? { headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) }
            : {}),
        })
        if (!response.ok) {
          if (editing && [409, 422].includes(response.status)) {
            setError(
              response.status === 409
                ? 'This action is no longer available. Check the latest status and try again.'
                : 'Check the selected values and try again.',
            )
            return false
          }
          throw new Error('Unavailable')
        }
        const data = reportSchema.parse(await response.json())
        if (data.source !== source) throw new Error('Different source')
        if (id !== ticket.current) return false
        setReport(data)
        setOffline(false)
        return true
      } catch {
        if (id === ticket.current) {
          setOffline(true)
          if (editing) setError('Could not confirm this change. Reconnect to check its status.')
        }
        return false
      } finally {
        if (editing) {
          saving.current = false
          setBusy(false)
        }
      }
    },
    [source],
  )

  const refresh = useCallback(() => request(path), [path, request])
  useEffect(() => {
    let active = true
    let timeout: number
    async function poll() {
      if (!active) return
      await refresh()
      if (active) timeout = window.setTimeout(poll, source === 'local' ? 5000 : 1500)
    }
    queueMicrotask(poll)
    return () => {
      active = false
      window.clearTimeout(timeout)
    }
  }, [refresh, source])
  return {
    report: report?.source === source ? report : undefined,
    offline,
    error,
    busy,
    refresh,
    dismiss: () => setError(''),
    save: (rule: Rule) => request(path + '/rules', 'PUT', rule),
    ack: (id: string) => request(path + '/' + encodeURIComponent(id) + '/acknowledge', 'POST'),
    start: (metric: Scenario, service: Service, duration_seconds: number) =>
      request('/api/v1/sandbox/start', 'POST', { metric, service, duration_seconds }),
    stop: () => request('/api/v1/sandbox/stop', 'POST'),
  }
}
