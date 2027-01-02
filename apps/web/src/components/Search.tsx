import type { Processes } from '@/data/local'
import type { SelectedTask } from '@/features/local/Processes'
import { useRef, useState, type KeyboardEvent } from 'react'
import { AppWindow, ArrowRight, SearchIcon, Server, TriangleAlert } from 'lucide-react'
import { Modal } from './Controls'
import { demoMode, pages, type Page } from './navigation'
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
  const input = useRef<HTMLInputElement>(null)
  const list = useRef<HTMLDivElement>(null)

  function move(event: KeyboardEvent<HTMLElement>) {
    if (
      event.nativeEvent.isComposing ||
      event.altKey ||
      event.ctrlKey ||
      event.metaKey ||
      event.shiftKey
    )
      return
    if (event.key !== 'ArrowDown' && event.key !== 'ArrowUp') return
    const items = Array.from(list.current?.querySelectorAll('button') ?? [])
    if (items.length === 0) return
    event.preventDefault()
    const current = event.currentTarget
    if (current === input.current) {
      items[event.key === 'ArrowDown' ? 0 : items.length - 1].focus()
    } else {
      const index = items.findIndex((button) => button === current)
      const next = items[index + (event.key === 'ArrowDown' ? 1 : -1)]
      if (next) next.focus()
      else input.current?.focus()
    }
  }

  const results = [
    ...Object.entries(pages)
      .filter(([id]) => (showTask || id !== 'processes') && (!demoMode || id !== 'devices'))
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
          ref={input}
          aria-label="Search CloudPulse"
          className="h-10 min-w-0 grow text-sm outline-none"
          type="search"
          value={query}
          placeholder={showTask ? 'Search by name or PID' : 'Search by name or incident ID'}
          onChange={(event) => setQuery(event.target.value)}
          onKeyDown={(event) => {
            if (event.nativeEvent.isComposing) return
            move(event)
            if (event.key === 'Enter') {
              event.preventDefault()
              results[0]?.choose()
            }
          }}
        />
      </div>
      <div className="flex flex-wrap items-center justify-between gap-1 text-xs text-muted-foreground">
        <span role="status">
          {results.length} {results.length === 1 ? 'result' : 'results'}
        </span>
        <span>↑ ↓ to move · Enter to open</span>
      </div>
      <div ref={list} className="h-[min(44vh,350px)] overflow-y-auto">
        {results.map(({ icon: Icon, name, meta, choose }) => (
          <button
            key={name + meta}
            onClick={choose}
            onKeyDown={move}
            className="flex w-full items-center gap-2 rounded-md px-2 py-2.5 text-left text-sm hover:bg-accent focus-visible:-outline-offset-2 focus-visible:bg-accent"
          >
            <Icon size={16} className="text-muted-foreground" />
            <span className="min-w-0 wrap-anywhere">{name}</span>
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
