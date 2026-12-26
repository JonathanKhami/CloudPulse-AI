import { lazy, Suspense } from 'react'
import { localAllowed } from '@/components/navigation'

const Analysis = lazy(() => import('./Analysis'))

export function AnomalyPanel({ local }: { local: boolean }) {
  if (!localAllowed)
    return (
      <section className="panel p-6">
        <h2>Run the analysis on your computer</h2>
        <p className="section-note mt-2">
          The model and synthetic evaluation run in the local API. Start CloudPulse with{' '}
          <code>python3 scripts/dev.py</code> and open Anomaly Detection on localhost.
        </p>
      </section>
    )
  return (
    <Suspense fallback={<p role="status">Loading anomaly detection…</p>}>
      <Analysis local={local} />
    </Suspense>
  )
}
