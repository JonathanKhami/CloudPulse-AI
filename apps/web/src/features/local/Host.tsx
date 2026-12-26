import { Database, Laptop, HardDrive, MemoryStick, ArrowRight, Radio } from 'lucide-react'
import { Button } from '@/components/ui/button'
import { HealthArt } from '@/features/overview/HealthArt'
import { Hint } from '@/components/Controls'
import { duration, size, type Sample } from '@/data/local'
import type { Page } from '@/components/navigation'

type Visit = (page: Page) => void

export function HostSummary({
  point,
  count,
  go,
}: {
  point: Sample
  count: number | undefined
  go: Visit
}) {
  const cards = [
    {
      name: 'Processes',
      kind: 'servers',
      value: count ?? '—',
      link: 'processes',
      description: 'Processes visible for your user account',
    },
    {
      name: 'Disk usage',
      kind: 'disk',
      value: point.disk == null ? '—' : point.disk.toFixed(1) + '%',
      link: 'infrastructure',
      description: 'Used space on your root volume',
    },
    {
      name: 'API error rate',
      kind: 'requests',
      value: point.error_rate == null ? '—' : point.error_rate.toFixed(1) + '%',
      link: 'metrics',
      description: point.requests
        ? '4xx or 5xx responses out of ' + point.requests + ' completed CloudPulse API requests'
        : 'No completed requests in this sample',
    },
    {
      name: 'System uptime',
      kind: 'uptime',
      value: duration(point.uptime_seconds),
      link: 'infrastructure',
      description: 'Time since the operating system started',
    },
  ] as const
  return (
    <div className="grid grid-cols-2 gap-[var(--gap)] lg:grid-cols-4">
      {cards.map((card) => (
        <Hint key={card.name} text={card.description} side="bottom">
          <button className="panel summary-card" onClick={() => go(card.link)}>
            <HealthArt kind={card.kind} />
            <span>{card.name}</span>
            <strong className={card.kind === 'uptime' ? 'duration-stat' : ''}>{card.value}</strong>
          </button>
        </Hint>
      ))}
    </div>
  )
}

export function HostPanel({
  point,
  platform,
  storage,
  go,
  expanded = false,
}: {
  point: Sample
  platform: string
  storage: string
  go: Visit
  expanded?: boolean
}) {
  return (
    <section className="panel">
      <div className="flex h-14 items-center justify-between px-5">
        <h2>Host details</h2>
        {!expanded && (
          <Button
            variant="ghost"
            size="sm"
            className="-mr-2.5 text-[13px] text-blue-400 hover:text-blue-300"
            onClick={() => go('infrastructure')}
          >
            View host <ArrowRight className="size-3.5" />
          </Button>
        )}
      </div>
      <div className="space-y-5 border-t p-5 text-[13px]">
        <div className="flex items-center gap-2">
          <Laptop size={17} className="text-blue-400" />
          Operating system <span className="ml-auto">{platform}</span>
        </div>
        {(['memory', 'disk'] as const).map((key) => {
          const value = point[key]
          const Icon = key === 'memory' ? MemoryStick : HardDrive
          return (
            <div key={key}>
              <div className="mb-2 flex flex-wrap items-center gap-2">
                <Icon size={17} className={key === 'memory' ? 'text-violet-400' : 'text-emerald-400'} />
                {key === 'memory' ? 'Memory' : 'Disk'}{' '}
                <span className="ml-auto text-xs text-muted-foreground">
                  {size(point[`${key}_used_bytes`])} / {size(point[`${key}_total_bytes`])}
                </span>
              </div>
              {value != null && (
                <div className="h-1.5 rounded-full bg-white/10">
                  <div
                    className={
                      key === 'memory'
                        ? 'h-full rounded-full bg-violet-400'
                        : 'h-full rounded-full bg-emerald-400'
                    }
                    style={{ width: value + '%' }}
                  />
                </div>
              )}
            </div>
          )
        })}
        <div className="flex items-center gap-2">
          <Database size={17} className="text-muted-foreground" />
          History <span className="ml-auto">{storage}</span>
        </div>
        <div className="flex items-center gap-2">
          <Radio size={17} className="text-muted-foreground" />
          Last sample{' '}
          <time className="ml-auto tabular-nums">{new Date(point.time).toLocaleTimeString()}</time>
        </div>
        {expanded && (
          <dl className="detail-list">
            <dt>Uptime</dt>
            <dd>{duration(point.uptime_seconds)}</dd>
            <dt>CPU</dt>
            <dd>{point.cpu == null ? '—' : point.cpu.toFixed(1) + '%'}</dd>
            <dt>CloudPulse requests</dt>
            <dd>{point.requests}</dd>
            <dt>API errors</dt>
            <dd>{point.error_rate == null ? '—' : point.error_rate.toFixed(1) + '%'}</dd>
          </dl>
        )}
      </div>
    </section>
  )
}
