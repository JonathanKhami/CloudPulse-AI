import { z } from 'zod'
import { windows, type WindowKey } from './fleet'

const timestamp = z.iso.datetime({ offset: true }).transform((s) => Date.parse(s))
const amount = z.number().nonnegative().nullable()
const percent = z.number().min(0).max(100).nullable()
export const sampleSchema = z.object({
  time: timestamp,
  source: z.literal('local'),
  host: z.literal('local'),
  cpu: percent,
  memory: percent,
  disk: percent,
  error_rate: percent,
  memory_used_bytes: amount,
  memory_total_bytes: amount,
  disk_used_bytes: amount,
  disk_total_bytes: amount,
  uptime_seconds: amount,
  latency: amount,
  requests: z.int().nonnegative(),
  inbound: amount,
  outbound: amount,
})
export const historySchema = z.object({
  samples: z.array(sampleSchema).max(360),
  backend: z.enum(['sqlite', 'postgresql']),
  interval_seconds: z.number().positive(),
  platform: z.string(),
})
export const processSchema = z.object({
  time: timestamp,
  processes: z.array(
    z.object({
      pid: z.int().nonnegative(),
      name: z.string(),
      cpu: amount,
      memory_mib: amount,
    }),
  ),
})
export type Sample = z.infer<typeof sampleSchema>
export type HistoryResponse = z.infer<typeof historySchema>
export type Processes = z.infer<typeof processSchema>
export type ProcessRow = Processes['processes'][number]

// A REST backfill can finish after newer WebSocket samples. Keep those samples
// and drop any replay at an identical timestamp.
export function mergeTimeline(history: Sample[], updates: Sample[], range: WindowKey): Sample[] {
  const index = new Map<number, Sample>()
  for (const row of [...history, ...updates]) index.set(row.time, row)
  const sorted = [...index.values()].sort((a, b) => a.time - b.time)
  if (!sorted.length) return sorted
  const cutoff = sorted[sorted.length - 1].time - windows[range].minutes * 60000
  return sorted.filter((row) => row.time >= cutoff).slice(-540)
}

export function duration(value: number | null | undefined) {
  if (value == null) return '—'
  const days = Math.floor(value / 86400)
  const hours = Math.floor(value / 3600) % 24
  const minutes = Math.floor(value / 60) % 60
  return days ? `${days}d ${hours}h` : hours ? `${hours}h ${minutes}m` : `${minutes}m ${value % 60}s`
}
export function size(bytes: number | null | undefined) {
  if (bytes == null) return '—'
  const unit = bytes >= 2 ** 40 ? 'TiB' : 'GiB'
  return (bytes / (unit === 'TiB' ? 2 ** 40 : 2 ** 30)).toFixed(1) + ' ' + unit
}
