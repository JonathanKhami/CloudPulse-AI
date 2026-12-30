import { useState } from 'react'
import { ChevronRight, CircleHelp, Server } from 'lucide-react'
import { Modal } from '@/components/Controls'
import { Button } from '@/components/ui/button'
import { dateRange, daysCovered, usd, type Report, type Resource } from './model'

function Meter({ value, cutoff }: { value: number; cutoff: number }) {
  return (
    <div className="cost-meter">
      <span className="cost-track">
        <span style={{ width: value + '%', background: value < cutoff ? '#36ceaf' : '#779bee' }} />
      </span>
      {Number(value.toFixed(1))}%
    </div>
  )
}

function Explanation() {
  return (
    <div className="space-y-3 text-[13px] leading-relaxed text-muted-foreground">
      <p>
        CloudPulse needs a CPU and a memory reading for every day in the selected period, with at least
        14 days, positive total spend and no credits on the resource.
      </p>
      <p>
        The 95th percentile (p95) is the value at or below which 95% of daily readings fall. We flag a
        resource when CPU p95 is below 20% and memory p95 is below 40%.
      </p>
      <p>
        Potential savings assume a 30% lower rate for the same period. Check peak traffic, storage,
        network load, availability requirements and existing discounts before changing a resource.
        CloudPulse never changes your AWS configuration.
      </p>
    </div>
  )
}

export function Resources({ data }: { data: Report }) {
  const [details, show] = useState<Resource | 'method' | null>(null)
  const [only, toggle] = useState(false)
  const rows = data.resources.filter((r) => !only || r.underused)
  const span = daysCovered(data)
  const status = (r: Resource) =>
    r.underused ? 'Review' : r.days < 14 || r.days < span ? 'Limited data' : 'Unflagged'
  return (
    <section className="panel cost-resources">
      <div className="cost-row">
        <div className="flex flex-wrap items-center gap-2">
          <h2>Resource utilization</h2>
          <button aria-label="How savings are estimated" onClick={() => show('method')}>
            <CircleHelp size={15} />
          </button>
        </div>
        {data.resources.length > 0 && (
          <div className="cost-segment" role="group" aria-label="Resource review">
            <button aria-pressed={!only} onClick={() => toggle(false)}>
              All resources
            </button>
            <button aria-pressed={only} onClick={() => toggle(true)}>
              Underused
            </button>
          </div>
        )}
      </div>
      {!data.resources.length ? (
        <div className="px-5 py-6 text-center text-[13px] text-muted-foreground">
          No utilization readings. Import a resource CSV to check for potential savings.
        </div>
      ) : (
        <>
          <div role="table" aria-label="Resource utilization" className="cost-table">
            <div role="row" className="cost-line">
              {['Resource', 'CPU p95', 'Memory p95', 'Spend', 'Est. savings', 'Status'].map((label) => (
                <div role="columnheader" key={label}>
                  {label}
                </div>
              ))}
            </div>
            {rows.map((r) => (
              <div role="row" className="cost-line" key={JSON.stringify([r.service, r.resource])}>
                <div role="cell">
                  <button onClick={() => show(r)} aria-label={'Inspect ' + r.resource}>
                    <Server size={16} />
                    <span>
                      <b>{r.resource}</b>
                      <small>{r.service}</small>
                    </span>
                  </button>
                </div>
                <div role="cell" data-title="CPU p95">
                  <Meter value={r.cpu_p95} cutoff={20} />
                </div>
                <div role="cell" data-title="Memory p95">
                  <Meter value={r.memory_p95} cutoff={40} />
                </div>
                <div role="cell" data-title="Spend">
                  {usd(r.cost)}
                </div>
                <div
                  role="cell"
                  data-title="Est. savings"
                  className={r.underused ? 'text-emerald-400' : ''}
                >
                  {r.underused ? usd(r.savings) : '—'}
                </div>
                <div role="cell">
                  <span className={r.underused ? 'cost-flag' : ''}>{status(r)}</span>
                  <ChevronRight size={15} />
                </div>
              </div>
            ))}
          </div>
          {!rows.length && (
            <div className="py-8 text-center text-sm text-muted-foreground">
              No resources meet the review criteria.
            </div>
          )}
          <footer>
            Estimates assume a 30% lower rate on flagged resources.{' '}
            <button onClick={() => show('method')}>How it works</button>
          </footer>
        </>
      )}
      {details && (
        <Modal
          title={details === 'method' ? 'How savings are estimated' : details.resource}
          description={
            dateRange(data.start, data.end) + (details === 'method' ? '' : ' · ' + details.service)
          }
          onClose={() => show(null)}
        >
          {details !== 'method' && (
            <div className="grid gap-2 rounded-lg border bg-background p-4 text-[13px]">
              <h2>{details.underused ? 'Review for a smaller size' : status(details)}</h2>
              <p>
                {details.days} of {span} days recorded · {usd(details.cost)} spend
              </p>
              <p>
                CPU p95 {details.cpu_p95.toFixed(1)}% · Memory p95 {details.memory_p95.toFixed(1)}%
              </p>
              {details.underused && (
                <p className="text-emerald-400">
                  Estimated savings of {usd(details.savings)} over this period.
                </p>
              )}
            </div>
          )}
          <Explanation />
          <Button className="justify-self-end" onClick={() => show(null)}>
            Done
          </Button>
        </Modal>
      )}
    </section>
  )
}
