import {
  LayoutDashboard,
  MonitorSmartphone,
  GitBranch,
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
  devices: { name: 'Devices', icon: MonitorSmartphone },
  deployments: { name: 'Deployments', icon: GitBranch },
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
export const groups = [
  {
    title: 'Monitoring',
    items: ['overview', 'infrastructure', 'devices', 'metrics', 'processes', 'incidents'],
  },
  { title: 'Intelligence', items: ['assistant', 'anomalies', 'costs'] },
  { title: 'Tools', items: ['simulator', 'analytics', 'deployments'] },
] as const
export function currentPage(): Page {
  const route = location.hash.slice(1).split('?')[0]
  return Object.hasOwn(pages, route) ? (route as Page) : 'overview'
}

export const localAllowed =
  __LOCAL_FEED__ && ['localhost', '127.0.0.1', '[::1]'].includes(location.hostname)
export const demoMode = localAllowed && __SANDBOX_DEMO__
export type Source = 'local' | 'simulated'
export interface DashboardProps {
  page: Page
  go: (next: Page, preset?: 'healthy' | 'alerts' | 'uptime') => void
  changeSource: (next: Source) => void
}
