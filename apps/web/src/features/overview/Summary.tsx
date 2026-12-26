import type { Server } from '@/data/telemetry'
import { HealthArt, type Art } from './HealthArt'
import { Hint } from '@/components/Controls'

export function Summary({
  servers,
  active,
  onSelect,
}: {
  servers: Server[]
  active: number
  onSelect: (kind: Art) => void
}) {
  const healthy = servers.filter((s) => s.status === 'Healthy').length
  const uptime = servers.reduce((sum, s) => sum + s.uptime, 0) / servers.length
  const cards = [
    {
      name: 'Total servers',
      kind: 'servers',
      value: servers.length,
      description: 'View all servers in this environment',
    },
    { name: 'Healthy servers', kind: 'healthy', value: healthy, description: 'View healthy servers' },
    {
      name: 'Active incidents',
      kind: 'alerts',
      value: active,
      description: 'View unresolved incidents',
    },
    {
      name: 'Avg. uptime',
      kind: 'uptime',
      value: uptime.toFixed(2) + '%',
      description: 'Inspect simulated 30-day uptime by server',
    },
  ] as const
  return (
    <div className="grid grid-cols-2 gap-[var(--gap)] lg:grid-cols-4">
      {cards.map(({ name, kind, value, description }) => (
        <Hint key={name} text={description} side="bottom">
          <button className="panel summary-card" onClick={() => onSelect(kind)}>
            <HealthArt kind={kind} />
            <span>{name}</span>
            <strong>
              {value}
              {kind === 'healthy' && <small> / {servers.length}</small>}
            </strong>
          </button>
        </Hint>
      ))}
    </div>
  )
}
