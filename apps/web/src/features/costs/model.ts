import { z } from 'zod'
import { day } from '@/lib/dates'

const amount = z.string().refine((value) => value.trim() && Number.isFinite(Number(value)))
const entry = z.object({ date: z.iso.date(), cost: amount, by_service: z.record(z.string(), amount) })
const forecast = z.object({
  days: z.literal(7),
  cost: amount,
  predictions: z.array(z.object({ date: z.iso.date(), cost: amount })).length(7),
  backtest: z.array(z.object({ date: z.iso.date(), predicted: amount, actual: amount })).length(7),
  mae: amount,
})
export const costReport = z.object({
  source: z.enum(['example', 'upload']),
  start: z.iso.date(),
  end: z.iso.date(),
  minimum: z.iso.date(),
  maximum: z.iso.date(),
  services: z.array(z.string()),
  service: z.string().nullable(),
  currency: z.literal('USD'),
  total: amount,
  daily: z.array(entry),
  monthly: z.array(entry.extend({ date: z.string().regex(/^\d{4}-(0[1-9]|1[0-2])$/) })),
  breakdown: z.array(z.object({ service: z.string(), cost: amount })),
  resources: z.array(
    z.object({
      resource: z.string(),
      service: z.string(),
      days: z.number(),
      cost: amount,
      cpu_p95: z.number(),
      memory_p95: z.number(),
      underused: z.boolean(),
      savings: amount,
    }),
  ),
  savings: amount,
  forecast: forecast.nullable(),
  notices: z.array(z.string()),
})
export type Report = z.infer<typeof costReport>
export type Forecast = z.infer<typeof forecast>
export type Resource = Report['resources'][number]
export type Period = 'daily' | 'monthly'
export type Query = ({ source: 'example' } | { source: 'upload'; csv: string }) & {
  start?: string
  end?: string
  service?: string
}

const dollars = new Intl.NumberFormat('en-US', { style: 'currency', currency: 'USD' })
const compact = new Intl.NumberFormat('en-US', {
  style: 'currency',
  currency: 'USD',
  notation: 'compact',
  maximumFractionDigits: 1,
})
export const usd = (value: string | number) => dollars.format(Number(value))
export const shortUsd = (value: number) => compact.format(value)
const monthly = new Intl.DateTimeFormat('en-US', { month: 'short', year: 'numeric', timeZone: 'UTC' })
export function dateLabel(value: string, year = false) {
  return value.length === 7 ? monthly.format(Date.parse(value + '-01')) : day(value, year)
}
export const daysCovered = (data: Pick<Report, 'start' | 'end'>) =>
  (Date.parse(data.end) - Date.parse(data.start)) / 86400000 + 1

export function dateRange(start: string, end: string) {
  if (start === end) return dateLabel(end, true)
  return dateLabel(start, start.slice(0, 4) !== end.slice(0, 4)) + ' – ' + dateLabel(end, true)
}

export const maxUpload = 1024 * 1024

async function post(path: string, body: Query & { period?: Period }, signal?: AbortSignal) {
  const response = await fetch('/api/v1/costs/' + path, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(body),
    signal: signal ? AbortSignal.any([signal, AbortSignal.timeout(20000)]) : AbortSignal.timeout(20000),
  })
  if (!response.ok) {
    const error = await response.json().catch(() => null)
    if (response.status < 500 && typeof error?.detail === 'string') throw new Error(error.detail)
    throw new Error('Cost data unavailable. Check the local API and try again.')
  }
  return response
}

export async function requestReport(query: Query, signal: AbortSignal) {
  const response = await post('report', query, signal)
  const result = costReport.safeParse(await response.json())
  if (
    !result.success ||
    result.data.source !== query.source ||
    result.data.service !== (query.service ?? null) ||
    (query.start && result.data.start !== query.start) ||
    (query.end && result.data.end !== query.end)
  ) {
    throw new Error('Unexpected cost report. Check that the dashboard and API versions match.')
  }
  return result.data
}
export async function exportCsv(query: Query, period: Period, data: Report) {
  const response = await post('export', { ...query, period })
  if (!response.headers.get('content-type')?.includes('text/csv')) throw new Error('Unexpected file')
  const url = URL.createObjectURL(await response.blob())
  const link = document.createElement('a')
  link.href = url
  link.download = ['cloudpulse-costs', data.source, period, data.start, data.end].join('-') + '.csv'
  link.click()
  setTimeout(() => URL.revokeObjectURL(url), 30000)
}

const colors = ['#548cff', '#2ec5ce', '#a48af8', '#ffb962', '#50d5a1', '#8191ac']
export function seriesFor(data: Pick<Report, 'daily' | 'monthly' | 'breakdown'>, period: Period) {
  // Recharts treats dots and brackets in data keys as paths. Keep imported names as labels only.
  const items = [...data.breakdown].sort((a, b) => Math.abs(Number(b.cost)) - Math.abs(Number(a.cost)))
  const groups = items.slice(0, 5).map(({ service }) => ({ name: service, names: [service] }))
  if (items.length > 5)
    groups.push({ name: 'Other services', names: items.slice(5).map((i) => i.service) })
  const series = groups.map(({ name, names }, i) => ({ key: 's' + i, color: colors[i], name, names }))
  const rows = data[period].map((row) => ({
    date: row.date,
    total: row.cost,
    ...Object.fromEntries(
      series.map(({ key, names }) => {
        const known = names.filter((name) => Object.hasOwn(row.by_service, name))
        return [
          key,
          known.length ? known.reduce((sum, name) => sum + Number(row.by_service[name]), 0) : null,
        ]
      }),
    ),
  }))
  return { series, rows }
}
