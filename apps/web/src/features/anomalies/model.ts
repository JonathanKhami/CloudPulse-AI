import { z } from 'zod'

export const features = ['cpu', 'memory', 'disk', 'latency', 'error_rate'] as const
const metric = z.enum(features)
const time = z.iso.datetime({ offset: true })
const ratio = z.number().min(0).max(1)
const count = z.int().nonnegative()
const measured = z.number().nullable()
const point = z.object({
  time,
  score: ratio.nullable(),
  severity: z.enum(['normal', 'warning', 'critical', 'unavailable']),
  readings: z.record(metric, measured),
  deviations: z
    .array(
      z.object({
        feature: metric,
        value: z.number(),
        median: z.number(),
        low: z.number(),
        high: z.number(),
      }),
    )
    .max(3),
})
const performance = z.object({
  tp: count,
  fp: count,
  tn: count,
  fn: count,
  precision: ratio,
  recall: ratio,
  f1: ratio,
})
const baseline = z.object({
  train_start: time,
  train_end: time,
  training_count: count,
  features: z.array(metric),
  threshold: ratio,
})
export const evaluation = baseline.extend({
  seed: count,
  test_start: time,
  test_end: time,
  model: performance,
  rules: performance,
  points: z
    .array(z.object({ point, label: z.boolean(), scenario: z.string(), rule_alert: z.boolean() }))
    .min(1),
})
export const localReport = baseline
  .extend({
    status: z.enum(['warming', 'waiting', 'ready']),
    reason: z.string(),
    minimum: z.int().positive(),
    threshold: ratio.nullable(),
    train_start: time.nullable(),
    train_end: time.nullable(),
    last_sample: time.nullable(),
    points: z.array(point).max(120),
    disk_rule_enabled: z.boolean(),
    forecast: z.object({
      status: z.enum(['insufficient', 'uncertain', 'stable', 'forecast', 'reached']),
      reason: z.string(),
      threshold: z.number(),
      current: measured,
      daily_change: measured,
      estimated_at: time.nullable(),
      validated_error: measured,
      observed_hours: z.number(),
      points: count,
    }),
  })
  .refine(
    (data) =>
      data.status !== 'ready' ||
      (data.points.length && data.train_start && data.train_end && data.threshold !== null),
  )

export type Point = z.infer<typeof point>
export type Evaluation = z.infer<typeof evaluation>
export type LocalReport = z.infer<typeof localReport>
export type Metric = z.infer<typeof metric>
export type Reading = { point: Point; label?: boolean; scenario?: string; rule_alert?: boolean }
export const flagged = (p: Point) => p.severity === 'warning' || p.severity === 'critical'

export function timeLabel(iso: string, utc: boolean) {
  const date = new Date(iso)
  return utc ? date.toISOString().slice(11, 19) : date.toLocaleTimeString([], { hour12: false })
}
export function localDate(iso: string) {
  return new Date(iso).toLocaleString([], {
    month: 'short',
    day: 'numeric',
    hour: '2-digit',
    minute: '2-digit',
  })
}
export const filters = [
  'All readings',
  'Model flags',
  'Model misses',
  'False alarms',
  'Disagreements',
] as const
export type Filter = (typeof filters)[number]
export function matches(row: Reading, filter: Filter) {
  const flag = flagged(row.point)
  switch (filter) {
    case 'All readings':
      return true
    case 'Model flags':
      return flag
    case 'Model misses':
      return row.label === true && !flag
    case 'False alarms':
      return row.label === false && flag
    case 'Disagreements':
      return row.rule_alert !== undefined && flag !== row.rule_alert
  }
}
