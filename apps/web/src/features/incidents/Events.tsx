import { useState } from 'react'
import {
  ArrowRight,
  CircleAlert,
  TriangleAlert,
  CircleCheck,
  ListFilter,
  Server as ServerIcon,
} from 'lucide-react'
import { Button } from '@/components/ui/button'
import { Modal, Choice } from '@/components/Controls'
import { age, fleet, incidents, type Incident } from '@/data/fleet'
import { type Server } from '@/data/telemetry'

type Filter = 'All incidents' | 'Active' | 'Resolved'

export function IncidentList({
  events,
  compact = false,
  initial = 'All incidents',
  elapsed,
  onSelect,
  onViewAll,
}: {
  events: Incident[]
  compact?: boolean
  initial?: Filter
  elapsed: number
  onSelect: (event: Incident) => void
  onViewAll: () => void
}) {
  const [filter, setFilter] = useState<Filter>(initial)
  const matches = compact
    ? events.slice(0, 4)
    : events.filter(
        (event) =>
          filter === 'All incidents' || (filter === 'Resolved') === (event.status === 'Resolved'),
      )
  return (
    <section className="panel min-w-0 overflow-hidden">
      <div className="flex h-14 items-center justify-between px-5">
        <h2>{compact ? 'Recent incidents' : 'Incident history'}</h2>
        {compact ? (
          <Button
            variant="ghost"
            size="sm"
            className="-mr-2.5 text-[13px] text-blue-400 hover:text-blue-300"
            onClick={onViewAll}
          >
            View all <ArrowRight className="size-3.5" />
          </Button>
        ) : (
          <Choice<Filter>
            name="Filter incidents"
            value={filter}
            choices={['All incidents', 'Active', 'Resolved']}
            icon={ListFilter}
            onChange={setFilter}
          />
        )}
      </div>
      {matches.map((event) => {
        const resolved = event.status === 'Resolved'
        const Icon = resolved ? CircleCheck : event.severity === 'Critical' ? CircleAlert : TriangleAlert
        const color = resolved
          ? 'text-emerald-400'
          : event.severity === 'Critical'
            ? 'text-rose-400'
            : 'text-amber-400'
        return (
          <button
            key={event.id}
            onClick={() => onSelect(event)}
            className="flex min-h-[72px] w-full items-center gap-3 border-t px-5 py-3 text-left text-[13px] transition-colors hover:bg-white/[.03]"
          >
            <Icon className={color + ' size-[17px] shrink-0'} />
            <span className="flex flex-col gap-1">
              <strong className="font-medium">{event.title}</strong>
              <span className="text-xs text-muted-foreground">
                {fleet[event.hostId].name}
                {!compact && ' · ' + event.status}
              </span>
            </span>
            <span className="ml-auto text-xs whitespace-nowrap text-muted-foreground">
              {age(event.minutesAgo + elapsed)}
            </span>
          </button>
        )
      })}
      {!matches.length && (
        <p className="border-t px-4 py-10 text-center text-sm text-muted-foreground">
          No matching incidents. Try another filter or environment.
        </p>
      )}
    </section>
  )
}

type DetailsProps = {
  onClose: () => void
  openServer: (id: number) => void
  openEvent: (event: Incident) => void
  start: number
}
export type Selection = { kind: 'server'; id: number } | { kind: 'incident'; event: Incident }

export function Details({
  selected,
  servers,
  start,
  onClose,
  openServer,
  openEvent,
}: DetailsProps & { selected: Selection; servers: Server[] }) {
  if (selected.kind === 'incident') {
    const { event } = selected
    const host = fleet[event.hostId]
    return (
      <Modal title={event.title} description={event.id + ' · Simulated incident'} onClose={onClose}>
        <dl className="detail-list">
          <dt>Severity</dt>
          <dd>{event.severity}</dd>
          <dt>Status</dt>
          <dd>{event.status}</dd>
          <dt>Detected</dt>
          <dd>{new Date(start - event.minutesAgo * 60000).toLocaleString()}</dd>
          <dt>Environment</dt>
          <dd>{host.environment}</dd>
        </dl>
        <p className="text-sm leading-relaxed text-muted-foreground">{event.summary}</p>
        <Button variant="outline" onClick={() => openServer(host.id)}>
          <ServerIcon />
          {host.name} <ArrowRight />
        </Button>
      </Modal>
    )
  }
  const host = servers[selected.id]
  const events = incidents.filter((event) => event.hostId === host.id)
  return (
    <Modal
      title={host.name}
      description={host.environment + ' · ' + host.region + ' · Simulated data'}
      onClose={onClose}
    >
      <dl className="detail-list">
        <dt>Health</dt>
        <dd>{host.status}</dd>
        <dt>CPU utilization</dt>
        <dd>{host.cpu}%</dd>
        <dt>Memory usage</dt>
        <dd>{host.memory}%</dd>
        <dt>Inbound</dt>
        <dd>{host.inbound} Mbps</dd>
        <dt>Outbound</dt>
        <dd>{host.outbound} Mbps</dd>
        <dt>API response time</dt>
        <dd>{host.latency} ms</dd>
        <dt>30-day uptime</dt>
        <dd>{host.uptime.toFixed(2)}%</dd>
      </dl>
      <h2>Related incidents</h2>
      {events.length ? (
        events.map((event) => (
          <Button key={event.id} variant="outline" onClick={() => openEvent(event)}>
            {event.title}
            <ArrowRight />
          </Button>
        ))
      ) : (
        <p className="text-sm text-muted-foreground">No incidents for this server.</p>
      )}
    </Modal>
  )
}
