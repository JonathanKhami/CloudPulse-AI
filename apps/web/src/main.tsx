import { AccessGate } from './components/AccessGate'
import { Component, StrictMode, type ReactNode } from 'react'
import { createRoot } from 'react-dom/client'
import { TooltipProvider } from './components/ui/tooltip'
import App from './App'
import '@fontsource-variable/inter'
import './index.css'

class DashboardBoundary extends Component<{ children: ReactNode }> {
  state = { failed: false }
  static getDerivedStateFromError() {
    return { failed: true }
  }
  render() {
    if (this.state.failed)
      return (
        <main role="alert" className="mx-auto max-w-lg p-10">
          <h1>Dashboard unavailable</h1>
          <p>Reload the dashboard to restart the simulation.</p>
          <button className="text-blue-400" onClick={() => location.reload()}>
            Reload dashboard
          </button>
        </main>
      )
    return this.props.children
  }
}
createRoot(document.getElementById('root')!).render(
  <StrictMode>
    <DashboardBoundary>
      <TooltipProvider delayDuration={350}>
        <AccessGate>
          <App />
        </AccessGate>
      </TooltipProvider>
    </DashboardBoundary>
  </StrictMode>,
)
