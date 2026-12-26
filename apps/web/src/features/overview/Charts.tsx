import { lazy, Suspense, type ComponentProps } from 'react'
const Metrics = lazy(() => import('./Metrics'))

function LoadingCharts() {
  return (
    <div role="status" className="chart-grid animate-pulse">
      <span className="sr-only">Loading charts</span>
      {[0, 1, 2, 3].map((key) => (
        <div key={key} className="panel chart">
          <div className="h-[69px] pt-3">
            <div className="h-4 w-32 rounded bg-accent" />
            <div className="mt-4 h-5 w-16 rounded bg-accent" />
          </div>
          <div className="plot rounded-md bg-white/[0.02]" />
        </div>
      ))}
    </div>
  )
}

export function Charts(props: ComponentProps<typeof Metrics>) {
  return (
    <Suspense fallback={<LoadingCharts />}>
      <Metrics {...props} />
    </Suspense>
  )
}
