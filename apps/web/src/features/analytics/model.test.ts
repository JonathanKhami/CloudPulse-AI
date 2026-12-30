import { describe, expect, it } from 'vitest'
import { day, recent } from '@/lib/dates'
import { duration, measure, series, type Report } from './model'

describe('UTC reports', () => {
  it('includes both endpoints through leap days and daylight saving changes', () => {
    expect(recent('2024-03-01', 2)).toBe('2024-02-29')
    expect(recent('2026-03-12', 7)).toBe('2026-03-06')
    expect(day('2026-01-01', true)).toBe('Jan 1, 2026')
  })
  it('distinguishes zero from missing measurements', () => {
    expect(measure(null)).toBe('—')
    expect(measure(0)).toBe('0%')
    expect(duration(null)).toBe('—')
    expect(duration(0)).toBe('0 s')
    expect(duration(783.44)).toBe('13m 3s')
    expect(duration(3601)).toBe('1h')
  })
  it('overlays only the matching metric, keeping later estimates separate from observations', () => {
    const data = {
      daily: [{ date: '2026-03-31', cpu: 46, latency: 110, partial: false }],
      forecast: {
        metric: 'cpu',
        backtest: [{ date: '2026-03-31', actual: 46, predicted: 45 }],
        predictions: [{ date: '2026-04-01', predicted: 47 }],
      },
    } as Report
    expect(series(data, 'cpu')).toMatchObject([
      { actual: 46, predicted: 45, future: 46 },
      { date: '2026-04-01', actual: null, future: 47 },
    ])
    expect(series(data, 'latency')).toMatchObject([{ actual: 110, predicted: undefined, future: null }])
  })
})
