export const environments = ['All environments', 'Production', 'Staging', 'Development'] as const
export type Environment = (typeof environments)[number]
export type HostEnvironment = Exclude<Environment, 'All environments'>
export type Health = 'Healthy' | 'Degraded' | 'Critical'

export const windows = {
  '15m': { label: 'Last 15 minutes', minutes: 15, step: 10 },
  '1h': { label: 'Last 1 hour', minutes: 60, step: 30 },
  '6h': { label: 'Last 6 hours', minutes: 360, step: 180 },
  '24h': { label: 'Last 24 hours', minutes: 1440, step: 720 },
  '7d': { label: 'Last 7 days', minutes: 10080, step: 5040 },
}
export type WindowKey = keyof typeof windows

interface Host {
  id: number
  name: string
  region: string
  environment: HostEnvironment
  status: Health
  uptime: number
}

export type IncidentStatus = 'Investigating' | 'Monitoring' | 'Resolved'
export interface Incident {
  id: string
  title: string
  hostId: number
  severity: 'Critical' | 'Warning' | 'Info'
  status: IncidentStatus
  minutesAgo: number
  summary: string
}

// All IDs refer to the fixtures below. Times are relative to the start of a demo session.
export const incidents: Incident[] = [
  {
    id: 'INC-1042',
    title: 'High CPU utilization',
    hostId: 1,
    severity: 'Critical',
    status: 'Investigating',
    minutesAgo: 4,
    summary:
      'The API worker exceeded 90% CPU utilization. The simulated team is checking request volume and worker saturation.',
  },
  {
    id: 'INC-1041',
    title: 'Elevated API latency',
    hostId: 3,
    severity: 'Warning',
    status: 'Investigating',
    minutesAgo: 18,
    summary:
      'The API response time exceeded 250 ms. The demo shows a partial slowdown while requests continue to complete.',
  },
  {
    id: 'INC-1040',
    title: 'Memory pressure',
    hostId: 14,
    severity: 'Warning',
    status: 'Monitoring',
    minutesAgo: 42,
    summary:
      'Memory usage crossed 85% on the staging worker. The simulated team is monitoring the next batch of jobs.',
  },
  {
    id: 'INC-1039',
    title: 'Network throughput spike',
    hostId: 0,
    severity: 'Info',
    status: 'Resolved',
    minutesAgo: 86,
    summary: 'Inbound traffic returned to its typical range after a short-lived increase.',
  },
  {
    id: 'INC-1038',
    title: 'Cache eviction rate elevated',
    hostId: 4,
    severity: 'Warning',
    status: 'Resolved',
    minutesAgo: 125,
    summary: 'Cache evictions returned to baseline after the demo workload finished.',
  },
  {
    id: 'INC-1037',
    title: 'Slow database queries',
    hostId: 2,
    severity: 'Warning',
    status: 'Resolved',
    minutesAgo: 167,
    summary: 'Query latency fell below the warning threshold after a simulated reporting job finished.',
  },
  {
    id: 'INC-1036',
    title: 'Worker queue backlog',
    hostId: 23,
    severity: 'Info',
    status: 'Resolved',
    minutesAgo: 386,
    summary: 'The development worker finished processing queued jobs.',
  },
]

const names = [
  'web-prod-01',
  'api-prod-01',
  'db-prod-01',
  'api-prod-02',
  'cache-prod-01',
  'web-prod-02',
  'worker-prod-01',
  'db-prod-02',
  'queue-prod-01',
  'web-prod-03',
  'proxy-prod-01',
  'worker-prod-02',
  'web-stg-01',
  'api-stg-01',
  'worker-stg-01',
  'db-stg-01',
  'queue-stg-01',
  'cache-stg-01',
  'web-dev-01',
  'api-dev-01',
  'db-dev-01',
  'cache-dev-01',
  'queue-dev-01',
  'worker-dev-01',
]
export const fleet: Host[] = names.map((name, id) => {
  const active = incidents.find((incident) => incident.hostId === id && incident.status !== 'Resolved')
  return {
    id,
    name,
    region: ['us-east-1', 'us-east-1', 'us-west-2', 'eu-west-1'][id % 4],
    environment: id < 12 ? 'Production' : id < 18 ? 'Staging' : 'Development',
    status: !active ? 'Healthy' : active.severity === 'Critical' ? 'Critical' : 'Degraded',
    uptime: 100 - (active ? (id === 1 ? 0.16 : 0.08) : (id % 3) * 0.01),
  }
})

export function inventory(env: Environment) {
  const hosts = fleet.filter((host) => env === 'All environments' || host.environment === env)
  const events = incidents.filter((event) => hosts.some((host) => host.id === event.hostId))
  return { hosts, events, active: events.filter((event) => event.status !== 'Resolved') }
}

export function age(minutes: number) {
  if (minutes < 60) return `${minutes}m ago`
  if (minutes < 1440) return `${Math.floor(minutes / 60)}h ago`
  return `${Math.floor(minutes / 1440)}d ago`
}
