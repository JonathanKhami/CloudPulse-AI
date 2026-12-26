import { useState } from 'react'
import {
  ArrowUpDown,
  ArrowUp,
  ArrowDown,
  ArrowRight,
  ChevronLeft,
  ChevronRight,
  Search,
  AppWindow,
  Cpu,
  MemoryStick,
} from 'lucide-react'
import { Button } from '@/components/ui/button'
import { Modal } from '@/components/Controls'
import type { Processes, ProcessRow } from '@/data/local'

const fields = { name: 'Process', pid: 'PID', cpu: 'CPU', memory_mib: 'Memory' } as const
type Column = keyof typeof fields
const columns = Object.keys(fields) as Column[]
const pageSize = 20
export type SelectedTask = { item: ProcessRow; time: number }

function cpuValue(cpu: number | null) {
  return cpu == null ? '—' : cpu.toFixed(1) + '%'
}
function ram(value: number | null) {
  if (value == null) return '—'
  return value >= 1024 ? (value / 1024).toFixed(2) + ' GiB' : value.toFixed(1) + ' MiB'
}
export function TaskDetails({ selection, onClose }: { selection: SelectedTask; onClose: () => void }) {
  const { item, time } = selection
  return (
    <Modal
      title={item.name}
      description={'Process snapshot · ' + new Date(time).toLocaleString()}
      onClose={onClose}
    >
      <dl className="detail-list">
        <dt>Process ID</dt>
        <dd>{item.pid}</dd>
        <dt>CPU usage</dt>
        <dd>{cpuValue(item.cpu)}</dd>
        <dt>Resident memory</dt>
        <dd>{ram(item.memory_mib)}</dd>
      </dl>
      <p className="section-note">
        One fully used CPU core is 100%. A process using multiple cores can exceed 100%. Resident memory
        includes shared pages, so adding up every row can overstate total usage.
      </p>
      <p className="section-note">
        High usage alone cannot tell you whether an app is safe. This view is read-only.
      </p>
    </Modal>
  )
}

interface Props {
  tasks?: Processes
  onSelect: (task: SelectedTask) => void
  viewAll?: () => void
}
export function ProcessTable({ tasks, onSelect, viewAll }: Props) {
  const [query, setQuery] = useState('')
  const [page, setPage] = useState(0)
  const [sort, setSort] = useState<{ by: Column; ascending: boolean }>({ by: 'cpu', ascending: false })
  const { by, ascending } = sort
  const term = query.trim().toLowerCase()
  const rows =
    tasks?.processes
      .filter((row) => row.name.toLowerCase().includes(term) || String(row.pid).includes(term))
      .sort((a, b) => {
        const l = a[by],
          r = b[by]
        if (l == null || r == null) return Number(l == null) - Number(r == null)
        const order =
          typeof l === 'number' && typeof r === 'number' ? l - r : String(l).localeCompare(String(r))
        return (ascending ? order : -order) || a.pid - b.pid
      }) ?? []
  const pages = Math.max(1, Math.ceil(rows.length / pageSize))
  const position = Math.min(page, pages - 1)
  const current = viewAll ? rows.slice(0, 5) : rows.slice(position * pageSize, (position + 1) * pageSize)
  return (
    <section className="panel min-w-0 overflow-hidden">
      <div className="flex min-h-14 flex-wrap items-center justify-between gap-3 px-5 py-2">
        <h2>
          {viewAll ? 'Top processes' : 'Running processes'}
          {tasks && (
            <span className="ml-2 text-xs font-normal text-muted-foreground">{rows.length}</span>
          )}
        </h2>
        {viewAll ? (
          <Button
            variant="ghost"
            size="sm"
            className="-mr-2.5 text-[13px] text-blue-400 hover:text-blue-300"
            onClick={viewAll}
          >
            View all <ArrowRight className="size-3.5" />
          </Button>
        ) : (
          <label className="flex h-9 items-center gap-2 rounded-md border bg-background px-3 text-[13px] focus-within:border-blue-400">
            <Search size={15} className="text-muted-foreground" />
            <input
              type="search"
              aria-label="Filter processes"
              placeholder="Filter by name or PID"
              className="w-44 outline-none"
              value={query}
              onChange={(e) => {
                setPage(0)
                setQuery(e.target.value)
              }}
            />
          </label>
        )}
      </div>
      {!tasks || !current.length ? (
        <div className="border-t px-4 py-10 text-center text-sm text-muted-foreground">
          {!tasks ? (
            'Process snapshot unavailable. Waiting for a fresh reading.'
          ) : term ? (
            <>
              <p>No processes match your search.</p>
              <Button variant="link" onClick={() => setQuery('')}>
                Clear filter
              </Button>
            </>
          ) : (
            'No readable processes for this user.'
          )}
        </div>
      ) : (
        <>
          <div className="@container">
            <table className="process-table" aria-label="Running processes">
              <thead>
                <tr>
                  {columns.map((key) => {
                    const Icon = key === by ? (ascending ? ArrowUp : ArrowDown) : ArrowUpDown
                    return (
                      <th
                        key={key}
                        scope="col"
                        aria-sort={by === key ? (ascending ? 'ascending' : 'descending') : undefined}
                      >
                        <button
                          onClick={() => {
                            setPage(0)
                            setSort({
                              by: key,
                              ascending: key === by ? !ascending : key === 'name' || key === 'pid',
                            })
                          }}
                        >
                          {fields[key]} <Icon size={13} className={by === key ? 'text-blue-400' : ''} />
                        </button>
                      </th>
                    )
                  })}
                </tr>
              </thead>
              <tbody>
                {current.map((item) => {
                  const select = () => onSelect({ item, time: tasks.time })
                  return (
                    <tr key={item.pid} onClick={select}>
                      <td>
                        <button
                          onClick={(e) => {
                            e.stopPropagation()
                            select()
                          }}
                          aria-label={'Inspect ' + item.name + ' PID ' + item.pid}
                          className="flex w-full min-w-0 items-center gap-2 text-left"
                        >
                          <AppWindow size={16} className="text-muted-foreground" />
                          <span className="truncate">
                            {item.name}
                            <small className="block text-[10px] text-muted-foreground @[490px]:hidden">
                              PID {item.pid}
                            </small>
                          </span>
                        </button>
                      </td>
                      <td>{item.pid}</td>
                      <td>
                        <div className="flex items-center justify-end gap-2">
                          {item.cpu != null && (
                            <span className="hidden h-1.5 w-12 rounded bg-white/10 @[525px]:block">
                              <span
                                className="block h-full rounded bg-blue-400"
                                style={{ width: Math.min(item.cpu, 100) + '%' }}
                              />
                            </span>
                          )}
                          {cpuValue(item.cpu)}
                        </div>
                      </td>
                      <td>{ram(item.memory_mib)}</td>
                    </tr>
                  )
                })}
              </tbody>
            </table>
          </div>
          {!viewAll && pages > 1 && (
            <div className="flex items-center justify-end gap-3 border-t px-4 py-3 text-xs text-muted-foreground">
              Page {position + 1} of {pages}
              <Button
                size="icon-sm"
                variant="outline"
                disabled={!position}
                aria-label="Previous page"
                onClick={() => setPage(position - 1)}
              >
                <ChevronLeft />
              </Button>
              <Button
                size="icon-sm"
                variant="outline"
                disabled={position + 1 === pages}
                aria-label="Next page"
                onClick={() => setPage(position + 1)}
              >
                <ChevronRight />
              </Button>
            </div>
          )}
        </>
      )}
      {!viewAll && (
        <div className="flex flex-wrap gap-x-6 gap-y-1 border-t px-5 py-4 text-xs text-muted-foreground">
          <span className="flex items-center gap-2">
            <Cpu size={15} />
            100% CPU per core
          </span>
          <span className="flex items-center gap-2">
            <MemoryStick size={15} />
            Resident memory
          </span>
        </div>
      )}
    </section>
  )
}
