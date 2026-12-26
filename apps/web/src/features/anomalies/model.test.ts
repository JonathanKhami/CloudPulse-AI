import { describe, expect, it } from 'vitest'
import { localReport, matches, type Point, type Reading } from './model'

const point: Point = {
  time: '2026-01-15T09:10:00Z',
  severity: 'warning',
  score: 0.62,
  deviations: [],
  readings: { cpu: 70, memory: 55, disk: 34, latency: null, error_rate: null },
}
const alarm: Reading = { point, label: false, rule_alert: false }
const missed: Reading = {
  point: { ...point, severity: 'normal', score: 0.41 },
  label: true,
  rule_alert: true,
}

describe('reading filters', () => {
  it('distinguishes a false alarm from a missed fault', () => {
    expect([alarm, missed].filter((r) => matches(r, 'Model misses'))).toEqual([missed])
    expect([alarm, missed].filter((r) => matches(r, 'False alarms'))).toEqual([alarm])
    expect([alarm, missed].filter((r) => matches(r, 'Disagreements'))).toHaveLength(2)
    expect(matches({ ...alarm, rule_alert: true }, 'Disagreements')).toBe(false)
  })
  it('does not infer ground truth or a rule decision from unlabeled host metrics', () => {
    expect(matches({ point }, 'False alarms')).toBe(false)
    expect(matches({ point: missed.point }, 'Model misses')).toBe(false)
    expect(matches({ point }, 'Disagreements')).toBe(false)
    expect(matches({ point }, 'Model flags')).toBe(true)
    expect(matches({ point: { ...point, severity: 'unavailable', score: null } }, 'Model flags')).toBe(
      false,
    )
  })
})

it('requires a cutoff and a scored window for a ready model', () => {
  const report = {
    status: 'ready',
    reason: '',
    training_count: 60,
    minimum: 60,
    threshold: 0.61,
    features: ['cpu'],
    train_start: '2026-01-15T09:00:00Z',
    train_end: '2026-01-15T09:09:55Z',
    last_sample: point.time,
    points: [point],
    disk_rule_enabled: true,
    forecast: {
      status: 'insufficient',
      reason: 'Waiting',
      current: 34,
      threshold: 90,
      daily_change: null,
      estimated_at: null,
      validated_error: null,
      observed_hours: 0.1,
      points: 1,
    },
  }
  expect(localReport.parse(report).points[0].readings.latency).toBeNull()
  expect(localReport.safeParse({ ...report, threshold: null }).success).toBe(false)
  expect(localReport.safeParse({ ...report, points: [] }).success).toBe(false)
  expect(
    localReport.safeParse({ ...report, status: 'warming', points: [], threshold: null }).success,
  ).toBe(true)
})
