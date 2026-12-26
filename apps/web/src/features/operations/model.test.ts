import { test, expect } from 'vitest'
import { elapsed, filterLogs, measure, reportSchema, type Entry } from './model'

test('missing elapsed times and true zero times stay distinct', () => {
  expect(elapsed(null)).toBe('—')
  expect(elapsed(0)).toBe('0s')
  expect(elapsed(12.345)).toBe('12.3s')
  expect(elapsed(75)).toBe('1m 15s')
  expect(elapsed(3700)).toBe('1h 1m')
  expect(measure('availability', 0)).toBe('Down')
  expect(measure('error_rate', 0)).toBe('0%')
  expect(measure('latency', 20)).toBe('20 ms')
})

test('log explorer intersects time, service, severity, query and incident ID', () => {
  const now = Date.now()
  const base: Entry = {
    time: new Date(now - 300000).toISOString(),
    service: 'api-sandbox',
    level: 'warning',
    message: 'CPU breach',
    incident_id: 'SIM-0001',
  }
  const rows = [
    base,
    { ...base, level: 'info' as const },
    { ...base, time: new Date(now - 300001).toISOString() },
    { ...base, incident_id: null },
    { ...base, service: 'db-sandbox' },
    { ...base, message: 'restored' },
  ]
  expect(
    filterLogs(
      rows,
      { service: 'api-sandbox', level: 'warning', query: ' cpu ', minutes: 5, incident: 'SIM-0001' },
      now,
    ),
  ).toEqual([base])
  expect(filterLogs(rows, { service: '', level: '', query: '', minutes: 0, incident: '' }, now)).toEqual(
    rows,
  )
})

test('reports reject malformed data and arbitrary service names', () => {
  const report = {
    source: 'sandbox',
    rules: [],
    incidents: [],
    logs: [],
    readings: [],
    run: null,
    last_run: null,
    mttd_seconds: null,
    mttr_seconds: null,
  }
  expect(reportSchema.safeParse(report).success).toBe(true)
  expect(reportSchema.safeParse({ ...report, source: 'demo' }).success).toBe(false)
  const time = new Date().toISOString()
  expect(
    reportSchema.safeParse({
      ...report,
      run: { service: 'remote', metric: 'cpu', started_at: time, ends_at: time },
    }).success,
  ).toBe(false)
})
