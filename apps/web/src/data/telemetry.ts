import { fleet, inventory, windows, type Environment, type WindowKey } from './fleet'

export interface Reading {
  time: number
  cpu: number
  memory: number
  inbound: number
  outbound: number
  latency: number
}
export type Metric = Exclude<keyof Reading, 'time'>

const round = (n: number) => Math.round(n * 10) / 10
const clamp = (n: number, low: number, high: number) => Math.max(low, Math.min(n, high))

// Smooth between deterministic values at fixed intervals. Re-visiting a time
// range gives the same reading, including when zooming in on a single spike.
function noise(seconds: number, period: number, seed: number) {
  const sample = (index: number) => {
    const n = Math.sin(index * 12.9898 + seed * 78.233) * 43758.5453
    return 2 * (n - Math.floor(n)) - 1
  }
  const position = seconds / period
  const i = Math.floor(position)
  return sample(i) * (1 - (position - i)) + sample(i + 1) * (position - i)
}

function loadAt(time: number) {
  const t = time / 1000
  const burst = (seed: number) => Math.pow(Math.max(0, noise(t, 95, seed)), 3)
  const jitter = (seed: number) => noise(t, 31, seed) + 0.3 * noise(t, 7, seed)
  const wave = (seed: number) => noise(t, 238, seed)
  return {
    cpu: 40 + 14 * wave(1) + 9 * jitter(2) + 31 * burst(3) + 7 * noise(t, 78, 4) + 23 * burst(18),
    memory: 60 + 11 * wave(5) + 4 * jitter(6) + 8 * noise(t, 103, 7) + 11 * burst(8),
    inbound: 34 + 9 * wave(9) + 6 * jitter(10) + 17 * burst(11),
    outbound: 16 + 5 * wave(12) + 3.4 * jitter(13) + 10 * burst(14),
    latency: 113 + 21 * wave(15) + 22 * jitter(16) + 98 * burst(17) + 28 * burst(3),
  }
}

function hostAt(id: number, time: number, load: ReturnType<typeof loadAt>) {
  const variation = noise(time / 1000, 57, 100 + id)
  const offset = ((id * 7) % 23) - 11
  const weight = id < 12 ? 1.5 : id < 18 ? 0.62 : 0.38
  return {
    ...fleet[id],
    time,
    cpu: round(id === 1 ? 94 + variation * 4 : clamp(load.cpu + offset + 6 * variation, 5, 89)),
    memory: round(id === 14 ? 90 + variation * 4 : clamp(load.memory - offset + 3 * variation, 15, 84)),
    inbound: round(load.inbound * weight * (1 + variation * 0.25)),
    outbound: round(load.outbound * weight * (1 - variation * 0.15)),
    latency: Math.round(id === 3 ? 310 + 34 * variation : load.latency + offset + 8 * variation),
  }
}

export type Server = ReturnType<typeof hostAt>

export function serversAt(time: number) {
  const load = loadAt(time)
  return fleet.map(({ id }) => hostAt(id, time, load))
}

export function aggregate(hosts: Server[]): Reading {
  const sum = (key: Metric) => hosts.reduce((total, host) => total + host[key], 0)
  return {
    time: hosts[0].time,
    cpu: round(sum('cpu') / hosts.length),
    memory: round(sum('memory') / hosts.length),
    inbound: round(sum('inbound')),
    outbound: round(sum('outbound')),
    latency: Math.round(sum('latency') / hosts.length),
  }
}

export function historyFor(env: Environment, windowKey: WindowKey, now: number) {
  const { minutes, step } = windows[windowKey]
  const start = now - minutes * 60_000
  const interval = step * 1000
  const { hosts } = inventory(env)
  function point(time: number) {
    const load = loadAt(time)
    return aggregate(hosts.map(({ id }) => hostAt(id, time, load)))
  }
  const samples = [point(start)]
  for (let time = start + interval - (start % interval); time < now; time += interval) {
    samples.push(point(time))
  }
  samples.push(point(now))
  return samples
}
