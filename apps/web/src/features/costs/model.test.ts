import { describe, expect, it } from 'vitest'
import { dateLabel, dateRange, daysCovered, seriesFor } from './model'

describe('cost reporting', () => {
  it('formats calendar periods in UTC and includes both endpoints', () => {
    expect(dateLabel('2026-02')).toBe('Feb 2026')
    expect(dateRange('2025-12-31', '2026-01-01')).toBe('Dec 31, 2025 – Jan 1, 2026')
    expect(daysCovered({ start: '2024-02-28', end: '2024-03-01' })).toBe(3)
  })
  it('distinguishes missing charges from zeroes and supports literal service names', () => {
    const breakdown = ['EC2.Latency', 'constructor', 'A[1]'].map((service) => ({ service, cost: '5' }))
    const daily = [{ date: '2026-02-01', cost: '5', by_service: { 'EC2.Latency': '0', 'A[1]': '5' } }]
    const { rows } = seriesFor({ breakdown, daily, monthly: [] }, 'daily')
    expect(rows[0]).toMatchObject({ s0: 0, s1: null, s2: 5, total: '5' })
  })
  it('keeps credits and combines the tail in the monthly chart', () => {
    const breakdown = [100, 60, 20, 10, 9, 5, -3].map((value, i) => ({
      service: 'Service ' + i,
      cost: String(value),
    }))
    const monthly = [
      {
        date: '2026-02',
        cost: '201',
        by_service: Object.fromEntries(breakdown.map((r) => [r.service, r.cost])),
      },
    ]
    const { rows, series } = seriesFor({ breakdown, monthly, daily: [] }, 'monthly')
    expect(series).toHaveLength(6)
    expect(rows[0]).toMatchObject({ s5: 2, total: '201' })
  })
})
