import { expect, test } from 'vitest'
import { duration, mergeTimeline, processSchema, sampleSchema, size } from './local'
import { withGaps } from '../features/overview/timeline'

const wire = {
  time: '2026-01-01T12:34:56.789123Z',
  source: 'local',
  host: 'local',
  cpu: null,
  memory: 30,
  disk: 60,
  memory_used_bytes: 300,
  memory_total_bytes: 1000,
  disk_used_bytes: 600,
  disk_total_bytes: 1000,
  uptime_seconds: 321,
  inbound: null,
  outbound: null,
  latency: null,
  error_rate: null,
  requests: 0,
}
const sample = sampleSchema.parse(wire)

test('preserves unavailable counters, rejects foreign sources and validates timestamps', () => {
  expect(sample.time).toBe(Date.parse('2026-01-01T12:34:56.789Z'))
  expect(sample.cpu).toBeNull()
  for (const invalid of [
    { time: 'yesterday' },
    { source: 'simulated' },
    { host: 'other' },
    { cpu: 101 },
    { disk: -1 },
    { requests: 0.2 },
  ]) {
    expect(sampleSchema.safeParse({ ...wire, ...invalid }).success).toBe(false)
  }
})

test('process CPU can exceed a single core and private fields never reach the UI', () => {
  const task = { pid: 5, cpu: 133.7, memory_mib: null, name: 'Editor' }
  const result = processSchema.parse({ time: wire.time, processes: [{ ...task, cmdline: 'excluded' }] })
  expect(result.processes).toEqual([task])
})

test('merges racing history and live points chronologically, dropping replays and expired samples', () => {
  const latest = { ...sample, time: sample.time + 900000, cpu: 28 }
  const old = { ...sample, time: sample.time - 1 }
  expect(mergeTimeline([sample, old], [latest, sample, latest], '15m')).toEqual([sample, latest])
  expect(mergeTimeline([], [], '1h')).toEqual([])
  const many = Array.from({ length: 600 }, (_, i) => ({ ...sample, time: i * 5000 }))
  expect(mergeTimeline([], many, '7d')).toEqual(many.slice(-540))
})

test('charts break across downtime and preserve the spacing of reduced history', () => {
  const points = [0, 5000, 10000, 90000].map((time) => ({ time, cpu: 28 }))
  expect(withGaps(points)).toEqual([...points.slice(0, 3), { time: 50000 }, points[3]])
  const sparse = [0, 60000, 120000, 180000].map((time) => ({ time, cpu: 28 }))
  expect(withGaps(sparse)).toEqual(sparse)
  expect(withGaps([])).toEqual([])
})

test('formats host sizes, time and missing metrics', () => {
  expect(duration(null)).toBe('—')
  expect(duration(90000)).toBe('1d 1h')
  expect(size(2 ** 40)).toBe('1.0 TiB')
  expect(size(2 ** 30)).toBe('1.0 GiB')
  expect(size(undefined)).toBe('—')
})
