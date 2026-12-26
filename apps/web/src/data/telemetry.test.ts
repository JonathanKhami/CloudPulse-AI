import { describe, expect, it } from 'vitest'
import { aggregate, historyFor, serversAt } from './telemetry'
import { environments, fleet, incidents, inventory, windows, type WindowKey } from './fleet'

const timestamp = Date.UTC(2026, 4, 12, 12, 23, 4, 567)

describe('simulated readings', () => {
  for (const key of Object.keys(windows) as WindowKey[]) {
    it(`keeps the ${key} timeline in order with exact endpoints`, () => {
      const data = historyFor('All environments', key, timestamp)
      expect(data[0].time).toBe(timestamp - windows[key].minutes * 60000)
      expect(data.at(-1)?.time).toBe(timestamp)
      expect(data.length).toBeLessThanOrEqual(122)
      expect(data.every((row, i) => i === 0 || row.time > data[i - 1].time)).toBe(true)
    })
  }

  it('keeps historical readings stable when time advances', () => {
    const first = historyFor('Staging', '1h', timestamp)
    const next = historyFor('Staging', '1h', timestamp + 5000)
    expect(first[21]).toEqual(next.find((sample) => sample.time === first[21].time))
    expect(first.at(-1)?.cpu).not.toEqual(next.at(-1)?.cpu)
  })

  it('does not duplicate a reading when the clock lands on a sampling boundary', () => {
    const time = Math.floor(timestamp / 30000) * 30000
    const data = historyFor('Production', '1h', time)
    expect(new Set(data.map((sample) => sample.time)).size).toBe(121)
    expect(data).toHaveLength(121)
  })

  it('uses arithmetic means for resource and response metrics and sums for traffic', () => {
    const [a, b] = serversAt(timestamp)
    const result = aggregate([
      { ...a, cpu: 20, memory: 45, inbound: 10, outbound: 12, latency: 73 },
      { ...b, cpu: 50, memory: 50, inbound: 25, outbound: 9, latency: 107 },
    ])
    expect(result).toEqual({
      cpu: 35,
      memory: 47.5,
      inbound: 35,
      outbound: 21,
      latency: 90,
      time: timestamp,
    })
  })

  it.each(environments)('matches the server table across all time windows for %s', (env) => {
    const servers = serversAt(timestamp).filter(
      (s) => env === 'All environments' || s.environment === env,
    )
    expect(servers.length).toBeGreaterThan(0)
    const expected = aggregate(servers)
    for (const windowKey of Object.keys(windows) as WindowKey[]) {
      expect(historyFor(env, windowKey, timestamp).at(-1)).toEqual(expected)
    }
  })

  it('keeps samples within physical limits', () => {
    const samples = Array.from({ length: 100 }, (_, i) => serversAt(timestamp + i * 173000)).flat()
    expect(
      samples.every(
        (s) =>
          s.cpu >= 0 &&
          s.cpu <= 100 &&
          s.memory >= 0 &&
          s.memory <= 100 &&
          s.uptime >= 0 &&
          s.uptime <= 100 &&
          s.inbound >= 0 &&
          s.outbound >= 0 &&
          s.latency > 0,
      ),
    ).toBe(true)
  })
})

describe('fleet health', () => {
  it('links every incident to a unique, accessible server ID', () => {
    expect(new Set(incidents.map((e) => e.id)).size).toBe(incidents.length)
    expect(fleet.every((host, id) => host.id === id)).toBe(true)
    expect(incidents.every((event) => fleet[event.hostId] !== undefined)).toBe(true)
  })
  it('keeps status and active incident counts in sync for this fixture', () => {
    for (const env of environments) {
      const { hosts, active } = inventory(env)
      const affected = hosts.filter((s) => s.status !== 'Healthy').map((s) => s.id)
      expect(affected.sort()).toEqual(active.map((event) => event.hostId).sort())
    }
    expect(inventory('Development').active).toHaveLength(0)
  })
})
