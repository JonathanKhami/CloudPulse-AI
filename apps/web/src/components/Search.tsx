import type { Processes } from '@/data/local'
import type { SelectedTask } from '@/features/local/Processes'
import { useState } from 'react'
import { AppWindow, ArrowRight, SearchIcon, Server, TriangleAlert } from 'lucide-react'
import { Modal } from './Controls'
import { pages, type Page } from './navigation'
import { fleet, incidents } from '@/data/fleet'
import type { Selection } from '@/features/incidents/Events'

export function Search({
  onClose,
  go,
  select,
  tasks,
  showTask,
}: {
  onClose: () => void
  go: (page: Page) => void
  select?: (target: Selection) => void
  tasks?: Processes
  showTask?: (item: SelectedTask) => void
}) {
  const [query, setQuery] = useState('')
  const results = [
    ...Object.entries(pages)
      .filter(([id]) => showTask || id !== 'processes')
      .map(([id, p]) => ({
        name: p.name,
        icon: p.icon,
        meta: 'Page',
        choose: () => go(id as Page),
      })),
    ...(showTask && tasks
      ? tasks.processes.map((item) => ({
          name: item.name,
          icon: AppWindow,
          meta: 'PID ' + item.pid,
          choose: () => showTask({ item, time: tasks.time }),
        }))
      : []),
    ...(select
      ? [
          ...fleet.map((host) => ({
            name: host.name,
            icon: Server,
            meta: host.environment,
            choose: () => select({ kind: 'server', id: host.id }),
          })),
          ...incidents.map((event) => ({
            name: event.title,
            icon: TriangleAlert,
            meta: event.id,
            choose: () => select({ kind: 'incident', event }),
          })),
        ]
      : []),
  ].filter((item) => (item.name + ' ' + item.meta).toLowerCase().includes(query.trim().toLowerCase()))
  return (
    <Modal
      title="Search CloudPulse"
      description={
        showTask
          ? 'Find dashboard pages and visible local processes.'
          : 'Find pages, servers and incidents across all demo environments.'
      }
      onClose={onClose}
    >
      <div className="flex items-center gap-2 rounded-md border bg-background px-3 focus-within:border-blue-400">
        <SearchIcon size={17} className="text-muted-foreground" />
        <input
          aria-label="Search CloudPulse"
          className="h-10 min-w-0 grow text-sm outline-none"
          type="search"
          value={query}
          placeholder={showTask ? 'Search by name or PID' : 'Search by name or incident ID'}
          onChange={(event) => setQuery(event.target.value)}
          onKeyDown={(event) => {
            if (event.key === 'Enter') {
              event.preventDefault()
              results[0]?.choose()
            }
          }}
        />
      </div>
      <div className="h-[min(44vh,350px)] overflow-y-auto">
        {results.map(({ icon: Icon, name, meta, choose }) => (
          <button
            key={name + meta}
            onClick={choose}
            className="flex w-full items-center gap-2 rounded-md px-2 py-2.5 text-left text-sm hover:bg-accent"
          >
            <Icon size={16} className="text-muted-foreground" />
            {name}
            <small className="ml-auto text-muted-foreground">{meta}</small>
            <ArrowRight size={14} />
          </button>
        ))}
        {!results.length && (
          <p className="p-3 text-center text-sm text-muted-foreground">
            No results. Try a different name or ID.
          </p>
        )}
      </div>
    </Modal>
  )
}
