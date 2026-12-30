import { z } from 'zod'

const date = z.iso.date()
const count = z.int().nonnegative()
const reading = z.number().nullable()
const stats = z.object({
  samples: count,
  requests: count,
  rated_requests: count,
  success_rate: reading,
  latency: reading,
  error_rate: reading,
  cpu: reading,
  memory: reading,
  disk: reading,
  incidents: count,
  resolved: count,
  mttd_seconds: reading,
  mttr_seconds: reading,
})
const forecastMetric = z.enum(['cpu', 'memory', 'disk'])
const prediction = z.object({ date, predicted: z.number() })
export const report = z.object({
  source: z.enum(['example', 'local']),
  start: date,
  end: date,
  available_start: date,
  available_end: date,
  service: z.string(),
  services: z.array(z.string()),
  incidents_limited: z.boolean(),
  summary: stats,
  daily: z
    .array(stats.extend({ date, partial: z.boolean() }))
    .min(1)
    .max(90),
  by_service: z.array(stats.extend({ service: z.string() })),
  forecast: z.object({
    metric: forecastMetric,
    status: z.enum(['ready', 'unstable', 'insufficient']),
    reason: z.string().nullable(),
    mae: reading,
    backtest: z.array(prediction.extend({ actual: z.number() })),
    predictions: z.array(prediction),
  }),
  csv: z.string(),
})
export type Report = z.infer<typeof report>
export type Source = Report['source']
export type Period = Pick<Report, 'start' | 'end'>
export const metrics = {
  cpu: 'CPU usage',
  memory: 'Memory usage',
  disk: 'Disk usage',
  latency: 'Response time',
  error_rate: 'Error rate',
}
export type Metric = keyof typeof metrics

type Query = { source: Source; service: string; period?: Period; metric: Metric }
export async function load({ source, service, period, metric }: Query, signal: AbortSignal) {
  const expected = {
    source,
    service,
    ...period,
    metric: metric === 'latency' || metric === 'error_rate' ? 'cpu' : metric,
  }
  const response = await fetch('/api/v1/analytics?' + new URLSearchParams(expected), { signal })
  if (!response.ok) throw new Error()
  const data = report.parse(await response.json())
  if (
    data.source !== source ||
    data.service !== service ||
    data.forecast.metric !== expected.metric ||
    (period && (period.start !== data.start || period.end !== data.end))
  )
    throw new Error()
  return data
}

export function measure(n: number | null, unit = '%', digits = 2) {
  if (n === null) return '—'
  return n.toLocaleString('en-US', { maximumFractionDigits: digits }) + unit
}
export function duration(seconds: number | null) {
  if (seconds === null) return '—'
  if (seconds < 60) return measure(seconds, ' s', 1)
  const rounded = Math.round(seconds)
  const step = rounded >= 3600 ? 3600 : 60
  const rest = Math.floor((rounded % step) / (step / 60))
  return (
    Math.floor(rounded / step) +
    (step === 3600 ? 'h' : 'm') +
    (rest ? ' ' + rest + (step === 3600 ? 'm' : 's') : '')
  )
}

export function series(data: Report, metric: Metric) {
  const { forecast, daily } = data
  const show = metric === forecast.metric
  const test = new Map(show ? forecast.backtest.map((p) => [p.date, p.predicted]) : [])
  const future = show ? forecast.predictions : []
  return [
    ...daily.map((d, i) => ({
      date: d.date,
      actual: d[metric],
      predicted: test.get(d.date),
      // Anchor the dashed line to the final measurement without calling it a forecast.
      future: i === daily.length - 1 && future.length ? d[metric] : null,
      partial: d.partial,
    })),
    ...future.map((p) => ({
      date: p.date,
      actual: null,
      predicted: undefined,
      future: p.predicted,
      partial: false,
    })),
  ]
}

export function download(data: Report) {
  const file = document.createElement('a')
  file.href = URL.createObjectURL(new Blob([data.csv], { type: 'text/csv;charset=utf-8' }))
  file.download = ['cloudpulse', data.source, data.service, data.start, data.end].join('-') + '.csv'
  file.click()
  window.setTimeout(() => URL.revokeObjectURL(file.href), 1000)
}
