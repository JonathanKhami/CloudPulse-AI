import { z } from 'zod'
import { Cpu, MemoryStick, Timer, CircleAlert, Unplug, HardDrive } from 'lucide-react'

export const signals = {
  cpu: { label: 'CPU spike', short: 'CPU', unit: '%', icon: Cpu, color: '#559bff' },
  memory: { label: 'Memory pressure', short: 'Memory', unit: '%', icon: MemoryStick, color: '#aa8aff' },
  latency: { label: 'High latency', short: 'Latency', unit: 'ms', icon: Timer, color: '#f5b449' },
  error_rate: {
    label: 'API errors',
    short: 'Error rate',
    unit: '%',
    icon: CircleAlert,
    color: '#fa8092',
  },
  availability: {
    label: 'Service outage',
    short: 'Availability',
    unit: '',
    icon: Unplug,
    color: '#36d1cc',
  },
  disk: { label: 'Disk usage', short: 'Disk', unit: '%', icon: HardDrive, color: '#4ad7a9' },
}
export const scenarios = ['cpu', 'memory', 'latency', 'error_rate', 'availability'] as const
export const services = ['api-sandbox', 'worker-sandbox', 'db-sandbox'] as const
export type Scenario = (typeof scenarios)[number]
export type Service = (typeof services)[number]
export type Metric = keyof typeof signals
export type Source = 'local' | 'sandbox'
export const metric = z.enum([...scenarios, 'disk'])
const timestamp = z.iso.datetime({ offset: true })
const severity = z.enum(['warning', 'critical'])
const rule = z.object({
  metric,
  threshold: z.number(),
  consecutive: z.int().min(1).max(5),
  severity,
  enabled: z.boolean(),
})
export const incident = z.object({
  id: z.string(),
  service: z.string(),
  metric,
  severity,
  status: z.enum(['open', 'acknowledged', 'resolved']),
  started_at: timestamp,
  detected_at: timestamp,
  acknowledged_at: timestamp.nullable(),
  resolved_at: timestamp.nullable(),
  value: z.number(),
  threshold: z.number(),
})
const reading = z.object({
  time: timestamp,
  service: z.string(),
  cpu: z.number().nullable(),
  memory: z.number().nullable(),
  latency: z.number().nullable(),
  error_rate: z.number().nullable(),
  availability: z.number().nullable(),
  disk: z.number().nullable(),
})
const log = z.object({
  time: timestamp,
  service: z.string(),
  level: z.enum(['info', 'warning', 'error']),
  message: z.string(),
  incident_id: z.string().nullable(),
})
const runSchema = z
  .object({
    service: z.enum(services),
    metric: z.enum(scenarios),
    started_at: timestamp,
    ends_at: timestamp,
  })
  .nullable()
export const reportSchema = z.object({
  source: z.enum(['local', 'sandbox']),
  rules: z.array(rule),
  run: runSchema,
  last_run: runSchema,
  readings: z.array(reading),
  incidents: z.array(incident),
  logs: z.array(log),
  mttd_seconds: z.number().nullable(),
  mttr_seconds: z.number().nullable(),
})
export const inboxSchema = z.array(
  z.object({
    id: z.string(),
    incident_id: z.string(),
    subject: z.string(),
    body: z.string(),
    time: timestamp,
    recipient: z.string(),
  }),
)
export type Letter = z.infer<typeof inboxSchema>[number]
export type Report = z.infer<typeof reportSchema>
export type Fault = z.infer<typeof incident>
export type Rule = z.infer<typeof rule>
export type Entry = z.infer<typeof log>
export function stamp(iso: string) {
  return new Date(iso).toLocaleString(undefined, {
    month: 'short',
    day: 'numeric',
    hour: '2-digit',
    minute: '2-digit',
    second: '2-digit',
    hourCycle: 'h23',
  })
}
export function measure(metric: Metric, value: number | null) {
  if (value == null) return '—'
  if (metric === 'availability') return value === 0 ? 'Down' : 'Up'
  return Number(value.toFixed(2)) + (metric === 'latency' ? ' ms' : '%')
}
export function elapsed(seconds: number | null) {
  if (seconds === null) return '—'
  if (seconds < 60) return Number(seconds.toFixed(1)) + 's'
  if (seconds >= 3600) return Math.floor(seconds / 3600) + 'h ' + Math.floor((seconds % 3600) / 60) + 'm'
  return Math.floor(seconds / 60) + 'm ' + Math.floor(seconds % 60) + 's'
}
export function filterLogs(
  rows: Entry[],
  filters: { service: string; level: string; minutes: number; query: string; incident: string },
  now: number,
) {
  const term = filters.query.trim().toLowerCase()
  return rows.filter(
    (row) =>
      (!filters.incident || row.incident_id === filters.incident) &&
      (!filters.level || row.level === filters.level) &&
      (!filters.service || row.service === filters.service) &&
      (!filters.minutes || now - Date.parse(row.time) <= filters.minutes * 60000) &&
      (!term || [row.incident_id, row.service, row.message].join(' ').toLowerCase().includes(term)),
  )
}
