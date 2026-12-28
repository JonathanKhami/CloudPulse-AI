import { z } from 'zod'
import { incident, metric, signals } from '@/features/operations/model'

export const scopeLabel = { example: 'Example', sandbox: 'Sandbox', local: 'Local host' }
const source = z.enum(['example', 'sandbox', 'local'])
export type Scope = z.infer<typeof source>
const time = z.iso.datetime({ offset: true })
export const catalog = z.object({
  source,
  incidents: z.array(incident).max(100),
  index: z.enum(['pgvector', 'memory']),
  model: z.enum(['qwen2.5:3b', 'qwen2.5:0.5b', 'smollm2:135m', 'llama3.2:1b']),
})
export type Catalog = z.infer<typeof catalog>

const passage = z.object({
  id: z.string(),
  kind: z.enum(['incident', 'log', 'guide']),
  title: z.string(),
  text: z.string(),
  time: time.nullable(),
  incident_id: z.string().nullable(),
  metric,
})
const claim = z.object({
  section: z.enum(['timeline', 'impact', 'hypothesis', 'check']),
  text: z.string(),
  sources: z.array(z.string()).min(1),
})
export const brief = z
  .object({
    source,
    incident,
    generated_at: time,
    mode: z.enum(['evidence', 'local_ai', 'fallback']),
    focus: z.enum([
      'overview',
      'duration',
      'trigger',
      'timeline',
      'impact',
      'causes',
      'checks',
      'unsupported',
      'restricted',
    ]),
    answer: claim.nullable(),
    findings: z.array(claim),
    sources: z.array(passage),
    notices: z.array(z.string()),
  })
  .refine((data) => {
    const ids = new Set(data.sources.map((p) => p.id))
    return (
      ids.size === data.sources.length &&
      data.sources.every(
        (p) =>
          p.metric === data.incident.metric &&
          (p.kind === 'guide' ? p.incident_id === null : p.incident_id === data.incident.id),
      ) &&
      [...data.findings, ...(data.answer ? [data.answer] : [])].every((c) =>
        c.sources.every((key) => ids.has(key)),
      )
    )
  })
export type Brief = z.infer<typeof brief>
export type Claim = z.infer<typeof claim>
export type Passage = z.infer<typeof passage>

export function initialCase(hash: string, local: boolean): { source: Scope; id: string } {
  const params = new URLSearchParams(hash.split('?')[1])
  const raw = params.get('source')
  const src = raw === 'sandbox' || (local && raw === 'local') ? raw : 'example'
  const id = params.get('incident') ?? ''
  return { source: src, id: src !== 'example' && /^(LOC|SIM)-[0-9]{4,20}$/.test(id) ? id : '' }
}

export const modes = {
  local_ai: 'Local AI draft',
  evidence: 'Evidence report',
  fallback: 'Evidence fallback',
}
export const headings = {
  timeline: 'Timeline',
  impact: 'Observed impact',
  hypothesis: 'Possible causes',
  check: 'Next checks',
}

export function markdown(data: Brief) {
  const title = signals[data.incident.metric].label
  const cite = (claim: Claim) =>
    claim.text +
    ' ' +
    claim.sources.map((key) => '[' + (1 + data.sources.findIndex((s) => s.id === key)) + ']').join(' ')
  const sections = Object.entries(headings).flatMap(([key, name]) => {
    const rows = data.findings.filter((c) => c.section === key)
    return rows.length ? ['## ' + name, rows.map((row) => '- ' + cite(row)).join('\n')] : []
  })
  return (
    [
      '# ' + title + ' · ' + data.incident.id,
      [
        scopeLabel[data.source],
        data.incident.service,
        data.incident.status,
        modes[data.mode],
        data.generated_at,
      ].join(' · '),
      data.source === 'local'
        ? 'Possible causes are unconfirmed.'
        : 'Simulated incident. Possible causes and checks describe a real-world analogue.',
      ...data.notices,
      ...(data.answer ? [cite(data.answer)] : []),
      ...sections,
      '## Sources',
      ...data.sources.map(
        (s, i) => '[' + (i + 1) + '] ' + s.title + (s.time ? ' · ' + s.time : '') + '\n\n' + s.text,
      ),
    ].join('\n\n') + '\n'
  )
}

export function download(data: Brief) {
  const href = URL.createObjectURL(new Blob([markdown(data)], { type: 'text/markdown;charset=utf-8' }))
  const a = document.createElement('a')
  a.download = 'cloudpulse-' + data.source + '-' + data.incident.id + '.md'
  a.href = href
  a.click()
  window.setTimeout(() => URL.revokeObjectURL(href), 1000)
}
