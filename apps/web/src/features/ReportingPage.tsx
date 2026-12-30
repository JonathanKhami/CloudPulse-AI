import { lazy, memo, Suspense } from 'react'
import { localAllowed, pages } from '@/components/navigation'

const Costs = lazy(() => import('./costs/Costs'))
const Analytics = lazy(() => import('./analytics/Analytics'))

// Live telemetry updates in the shell should not redraw a historical report.
export const ReportingPage = memo(function ReportingPage({
  page,
  local,
}: {
  page: 'analytics' | 'costs'
  local: boolean
}) {
  if (!localAllowed)
    return (
      <>
        <h1>{pages[page].name}</h1>
        <section className="panel p-6">
          <h2>Open reports on your computer</h2>
          <p className="section-note mt-2">
            Reports and CSV imports use the local API. Start CloudPulse with{' '}
            <code>python3 scripts/dev.py</code> and open {pages[page].name} on localhost.
          </p>
        </section>
      </>
    )
  return (
    <Suspense fallback={<p role="status">Loading {pages[page].name}…</p>}>
      {page === 'costs' ? <Costs /> : <Analytics local={local} />}
    </Suspense>
  )
})
