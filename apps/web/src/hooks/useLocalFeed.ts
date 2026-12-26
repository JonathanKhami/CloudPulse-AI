import { useEffect, useState, useEffectEvent } from 'react'
import type { WindowKey } from '@/data/fleet'
import {
  historySchema,
  sampleSchema,
  processSchema,
  mergeTimeline,
  type HistoryResponse,
  type Processes,
  type Sample,
} from '@/data/local'

type FeedStatus = 'Connecting' | 'Live' | 'Reconnecting' | 'Stale' | 'Paused'
type Snapshot = {
  samples: Sample[]
  metadata?: Omit<HistoryResponse, 'samples'>
  tasks?: Processes
  failed: boolean
  refreshing: boolean
  status: FeedStatus
  range: WindowKey
}

function initial(range: WindowKey): Snapshot {
  return { samples: [], failed: false, refreshing: true, status: 'Connecting', range }
}

async function getJson(path: string, signal: AbortSignal) {
  const response = await fetch('/api/v1/' + path, {
    cache: 'no-store',
    signal: AbortSignal.any([signal, AbortSignal.timeout(6000)]),
  })
  if (!response.ok) throw new Error('HTTP ' + response.status)
  return response.json() as Promise<unknown>
}

// Keep one stream per active view. Closing a view or changing the time range
// also cancels its pending HTTP requests and retry timers.
export function subscribe(
  range: WindowKey,
  paused: boolean,
  publish: (snapshot: Snapshot) => void,
  previous?: Snapshot,
) {
  const stop = new AbortController()
  let socket: WebSocket | undefined
  let retry: number | undefined
  let delay = 1000
  let openedAt = Date.now()
  let current = previous?.range === range ? { ...previous, refreshing: true } : initial(range)
  let readingHistory = false
  let taskRequest = 0

  function update(patch: Partial<Snapshot> = {}) {
    if (stop.signal.aborted) return
    current = { ...current, ...patch }
    const last = current.samples.at(-1)?.time
    const stale = last !== undefined && Date.now() - last > 15000
    current.status = paused
      ? 'Paused'
      : stale
        ? 'Stale'
        : socket?.readyState === WebSocket.OPEN && last !== undefined
          ? 'Live'
          : current.failed || retry !== undefined
            ? 'Reconnecting'
            : 'Connecting'
    publish(current)
  }

  async function getProcesses() {
    const number = ++taskRequest
    try {
      const data = processSchema.parse(await getJson('processes', stop.signal))
      if (number === taskRequest) update({ tasks: data })
    } catch {
      if (number === taskRequest) update({ tasks: undefined })
    }
  }

  async function backfill() {
    if (readingHistory || stop.signal.aborted) return
    readingHistory = true
    try {
      const { samples, ...metadata } = historySchema.parse(
        await getJson('metrics?host=local&window=' + range, stop.signal),
      )
      const last = samples.at(-1)?.time ?? -Infinity
      const updates = current.samples.filter((item) => item.time > last)
      update({
        metadata,
        samples: mergeTimeline(samples, updates, range),
        failed: false,
        refreshing: false,
      })
      void getProcesses()
    } catch {
      update({ failed: true, refreshing: false })
    } finally {
      readingHistory = false
    }
  }

  function reconnect() {
    if (stop.signal.aborted || retry !== undefined || paused) return
    retry = window.setTimeout(() => {
      retry = undefined
      connect()
      void backfill()
    }, delay)
    delay = Math.min(delay * 2, 15000)
    update()
  }

  function connect() {
    if (stop.signal.aborted) return
    const url = new URL('/api/v1/metrics/stream', window.location.href)
    url.protocol = window.location.protocol === 'https:' ? 'wss:' : 'ws:'
    const stream = new WebSocket(url)
    socket = stream
    openedAt = Date.now()
    stream.onopen = () => {
      update()
      if (current.failed) void backfill()
    }
    stream.onmessage = (event) => {
      if (stop.signal.aborted || stream !== socket) return
      try {
        const sample = sampleSchema.parse(JSON.parse(event.data))
        delay = 1000
        if (sample.time <= (current.samples.at(-1)?.time ?? -Infinity)) return
        update({ samples: mergeTimeline(current.samples, [sample], range) })
        void getProcesses()
        if (current.samples.length > 450 || current.failed) void backfill()
      } catch {
        stream.close()
      }
    }
    stream.onclose = reconnect
    stream.onerror = () => stream.close()
  }

  // Defer external I/O until after React's initial setup and cleanup cycle.
  queueMicrotask(() => {
    if (stop.signal.aborted) return
    void backfill()
    if (!paused) connect()
  })
  const watchdog = window.setInterval(() => {
    if (stop.signal.aborted || paused) return
    const last = current.samples.at(-1)?.time
    if ((last === undefined || Date.now() - last > 15000) && Date.now() - openedAt > 15000) {
      update()
      if (socket && socket.readyState < 2) socket.close()
      reconnect()
    }
  }, 2000)

  return () => {
    stop.abort()
    window.clearInterval(watchdog)
    window.clearTimeout(retry)
    socket?.close()
  }
}

export function useLocalFeed(range: WindowKey) {
  const [state, setState] = useState(() => initial(range))
  const [paused, setPaused] = useState(false)
  const [restart, setRestart] = useState(0)
  const snapshot = useEffectEvent(() => state)
  useEffect(() => {
    const previous = snapshot()
    // Preserve the visible snapshot on pause. An explicit refresh while
    // paused reloads a single snapshot without starting another live stream.
    if (paused && previous.range === range && !previous.refreshing) return
    return subscribe(range, paused, setState, previous)
  }, [range, paused, restart])
  function refresh() {
    setState((prev) => ({ ...prev, refreshing: true }))
    setRestart((value) => value + 1)
  }
  return {
    ...(range === state.range ? state : initial(range)),
    paused,
    status: paused
      ? ('Paused' as const)
      : state.status === 'Paused'
        ? ('Connecting' as const)
        : state.status,
    refresh,
    toggle: () => setPaused((v) => !v),
  }
}
