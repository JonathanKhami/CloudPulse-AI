import { useState } from 'react'
import {
  ArrowDown,
  ArrowRight,
  ArrowUp,
  ArrowUpDown,
  ChevronDown,
  Search,
  Server as ServerIcon,
} from 'lucide-react'
import { Button } from '@/components/ui/button'
import type { Server } from '@/data/telemetry'
import { cn } from '@/lib/utils'

interface ServersProps {
  servers: Server[]
  compact?: boolean
  initialStatus?: Server['status']
  byUptime?: boolean
  onViewAll: () => void
  onSelect: (hostId: number) => void
}

const statusStyles = {
  Healthy: 'bg-emerald-400/10 text-emerald-400',
  Degraded: 'bg-amber-400/10 text-amber-400',
  Critical: 'bg-rose-400/10 text-rose-400',
}

const columns = [
  ['name', 'Server name'],
  ['status', 'Status'],
  ['environment', 'Environment'],
  ['region', 'Region'],
  ['cpu', 'CPU'],
  ['memory', 'Memory'],
  ['uptime', 'Uptime'],
] as const

type Column = (typeof columns)[number][0]
type Sort = { key: Column; ascending: boolean }

function Utilization({ value, metric }: { value: number; metric: 'cpu' | 'memory' }) {
  const color =
    value >= 90
      ? 'bg-rose-400'
      : value >= 85
        ? 'bg-amber-400'
        : metric === 'cpu'
          ? 'bg-blue-400'
          : 'bg-violet-400'
  return (
    <div className="flex items-center gap-2">
      <div
        aria-hidden
        className="h-1.5 w-[clamp(28px,8cqi,68px)] overflow-hidden rounded-full bg-white/10"
      >
        <div
          className={cn('h-full rounded-full transition-[width] duration-500', color)}
          style={{ width: value + '%' }}
        />
      </div>
      {Math.round(value)}%
    </div>
  )
}

export function Servers({
  servers,
  compact = false,
  initialStatus,
  byUptime = false,
  onViewAll,
  onSelect,
}: ServersProps) {
  const [search, setSearch] = useState('')
  const [status, setStatus] = useState<string>(initialStatus ?? '')
  const [sort, setSort] = useState<Sort | null>(byUptime ? { key: 'uptime', ascending: true } : null)
  const query = search.trim().toLowerCase()
  const rows = compact
    ? servers.slice(0, 5)
    : servers.filter(
        (host) =>
          (!status || status === host.status) &&
          [host.name, host.environment, host.region].some((field) =>
            field.toLowerCase().includes(query),
          ),
      )
  if (sort && !compact) {
    const { key, ascending } = sort
    rows.sort((a, b) => {
      const left = a[key]
      const right = b[key]
      const result =
        typeof left === 'number' && typeof right === 'number'
          ? left - right
          : String(left).localeCompare(String(right))
      return ascending ? result : -result
    })
  }
  const filtered = !compact && Boolean(status || query)

  return (
    <section className="panel min-w-0 overflow-hidden">
      <div className="flex h-14 items-center justify-between px-5">
        <h2>Infrastructure status</h2>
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
          <span role="status" className="text-[13px] text-muted-foreground">
            {filtered && `${rows.length} of `}
            {servers.length} {servers.length === 1 ? 'server' : 'servers'}
          </span>
        )}
      </div>
      {!compact && (
        <div className="flex flex-wrap gap-3 px-5 pb-4 text-[13px]">
          <label className="relative min-w-0 flex-[1_1_210px] sm:max-w-sm">
            <Search className="pointer-events-none absolute top-2.5 left-3 size-4 text-muted-foreground" />
            <input
              type="search"
              aria-label="Search servers"
              placeholder="Search servers, regions or environments"
              className="h-9 w-full rounded-md border border-border bg-black/10 pr-2 pl-9 placeholder:text-muted-foreground focus:outline-2 focus:outline-blue-400"
              value={search}
              onChange={(event) => setSearch(event.target.value)}
            />
          </label>
          <label className="relative">
            <select
              aria-label="Filter by status"
              value={status}
              onChange={(event) => setStatus(event.target.value)}
              className="h-9 cursor-pointer appearance-none rounded-md border border-border bg-black/10 pr-9 pl-3 scheme-dark focus:outline-2 focus:outline-blue-400"
            >
              <option value="">All statuses</option>
              {Object.keys(statusStyles).map((label) => (
                <option key={label}>{label}</option>
              ))}
            </select>
            <ChevronDown className="pointer-events-none absolute top-2.5 right-3 size-4 text-muted-foreground" />
          </label>
          {filtered && (
            <Button
              variant="ghost"
              className="text-[13px] text-blue-400"
              onClick={() => {
                setSearch('')
                setStatus('')
              }}
            >
              Clear filters
            </Button>
          )}
        </div>
      )}
      {rows.length === 0 ? (
        <p className="border-t border-border px-5 py-12 text-center text-sm text-muted-foreground">
          {filtered
            ? 'No servers match these filters. Try another search or clear the filters.'
            : 'No servers available in this environment.'}
        </p>
      ) : (
        <div className={cn('@container overflow-x-auto', compact && 'compact-table')}>
          <table
            aria-label="Infrastructure status"
            className="w-full text-left text-[13px] whitespace-nowrap tabular-nums [&_tr>*]:pr-4 [&_tr>*:first-child]:pl-5 [&_tr>*:last-child]:pr-5 [&_tr>*:last-child]:text-right"
          >
            <thead className="border-t border-border bg-white/[.02] text-[12px] text-muted-foreground">
              <tr className="h-9">
                {columns.map(([key, label]) => {
                  if (compact && (key === 'environment' || key === 'region')) return null
                  const active = !compact && sort?.key === key
                  const Icon = active ? (sort.ascending ? ArrowUp : ArrowDown) : ArrowUpDown
                  return (
                    <th
                      key={key}
                      scope="col"
                      className="font-medium"
                      aria-sort={active ? (sort.ascending ? 'ascending' : 'descending') : undefined}
                    >
                      {compact ? (
                        label
                      ) : (
                        <button
                          className={cn(
                            'inline-flex h-8 cursor-pointer items-center gap-1.5 rounded hover:text-foreground focus-visible:outline-blue-400',
                            active && 'text-blue-400',
                          )}
                          onClick={() => setSort({ key, ascending: !active || !sort.ascending })}
                        >
                          {label} <Icon className="size-3.5" />
                        </button>
                      )}
                    </th>
                  )
                })}
              </tr>
            </thead>
            <tbody>
              {rows.map((host) => (
                <tr
                  key={host.id}
                  onClick={() => onSelect(host.id)}
                  className="group h-[50px] cursor-pointer border-t border-border transition-colors hover:bg-white/[.03] focus-within:bg-white/[.03]"
                >
                  <th scope="row" className="font-medium">
                    <button
                      className="flex h-9 cursor-pointer items-center gap-2 rounded transition-colors group-hover:text-blue-400 focus-visible:outline-blue-400"
                      onClick={(event) => {
                        event.stopPropagation()
                        onSelect(host.id)
                      }}
                    >
                      <ServerIcon className="size-4 text-muted-foreground" />
                      {host.name}
                    </button>
                  </th>
                  <td>
                    <span
                      className={cn(
                        'inline-flex items-center gap-1.5 rounded-full px-2 py-0.5 text-[12px] font-medium',
                        statusStyles[host.status],
                      )}
                    >
                      <span className="size-1.5 rounded-full bg-current" />
                      {host.status}
                    </span>
                  </td>
                  {!compact && <td>{host.environment}</td>}
                  {!compact && <td>{host.region}</td>}
                  <td>
                    <Utilization value={host.cpu} metric="cpu" />
                  </td>
                  <td>
                    <Utilization value={host.memory} metric="memory" />
                  </td>
                  <td>{host.uptime.toFixed(2)}%</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </section>
  )
}
