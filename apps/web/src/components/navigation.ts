import {
  LayoutDashboard,
  Server,
  ListTree,
  Activity,
  TriangleAlert,
  Sparkles,
  ScanLine,
  ChartNoAxesCombined,
  FlaskConical,
  ChartColumn,
  Settings2,
} from 'lucide-react'

export const pages = {
  overview: { name: 'Overview', icon: LayoutDashboard },
  infrastructure: { name: 'Infrastructure', icon: Server },
  processes: { name: 'Processes', icon: ListTree },
  metrics: { name: 'Live Metrics', icon: Activity },
  incidents: { name: 'Incidents', icon: TriangleAlert },
  assistant: { name: 'AI Assistant', icon: Sparkles },
  anomalies: { name: 'Anomaly Detection', icon: ScanLine },
  costs: { name: 'Cost Optimization', icon: ChartNoAxesCombined },
  simulator: { name: 'Failure Simulator', icon: FlaskConical },
  analytics: { name: 'Analytics', icon: ChartColumn },
  settings: { name: 'Settings', icon: Settings2 },
}
export type Page = keyof typeof pages
export const planned: Partial<Record<Page, { phase: number; description: string }>> = {
  assistant: {
    phase: 5,
    description:
      'Ask about an incident and get a read-only explanation grounded in logs and documentation, with citations.',
  },
  anomalies: {
    phase: 4,
    description:
      'Explore Isolation Forest anomaly scores and compare detections against threshold rules on labeled test data.',
  },
  costs: {
    phase: 6,
    description:
      'Explore daily and monthly AWS spending, investigate idle resources and review savings estimates with their assumptions.',
  },
  analytics: {
    phase: 6,
    description:
      'Explore reliability reports and incident trends, forecast resource usage and download CSV reports.',
  },
}
export const groups = [
  { title: 'Monitoring', items: ['overview', 'infrastructure', 'metrics', 'processes', 'incidents'] },
  { title: 'Intelligence', items: ['assistant', 'anomalies', 'costs'] },
  { title: 'Tools', items: ['simulator', 'analytics'] },
] as const
export function currentPage(): Page {
  const route = location.hash.slice(1)
  return Object.hasOwn(pages, route) ? (route as Page) : 'overview'
}

export const localAllowed =
  __LOCAL_FEED__ && ['localhost', '127.0.0.1', '[::1]'].includes(location.hostname)
export type Source = 'local' | 'simulated'
export interface DashboardProps {
  page: Page
  go: (next: Page, preset?: 'healthy' | 'alerts' | 'uptime') => void
  changeSource: (next: Source) => void
}
