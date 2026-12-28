import { expect, it } from 'vitest'
import { brief, initialCase, markdown, type Brief } from './model'

const when = '2026-01-15T09:00:00Z'
const sample: Brief = {
  source: 'example',
  generated_at: when,
  mode: 'evidence',
  focus: 'impact',
  incident: {
    id: 'SIM-0001',
    service: 'worker-sandbox',
    metric: 'availability',
    severity: 'critical',
    status: 'open',
    started_at: when,
    detected_at: when,
    acknowledged_at: null,
    resolved_at: null,
    value: 0,
    threshold: 0,
  },
  answer: null,
  findings: [
    { section: 'impact', text: 'Availability at detection was 0%.', sources: ['case-SIM-0001'] },
  ],
  sources: [
    {
      id: 'case-SIM-0001',
      kind: 'incident',
      metric: 'availability',
      incident_id: 'SIM-0001',
      title: 'Service outage',
      time: when,
      text: 'Service availability was 0%.',
    },
  ],
  notices: [],
}
it('rejects foreign, duplicated or missing citations before rendering any answer', () => {
  expect(brief.parse(sample)).toEqual(sample)
  for (const sources of [
    [],
    [...sample.sources, ...sample.sources],
    [{ ...sample.sources[0], incident_id: 'SIM-0002' }],
    [{ ...sample.sources[0], metric: 'disk' }],
  ]) {
    expect(brief.safeParse({ ...sample, sources }).success).toBe(false)
  }
  expect(
    brief.safeParse({ ...sample, answer: { ...sample.findings[0], sources: ['unknown'] } }).success,
  ).toBe(false)
})

it('keeps numbered source references and the simulation label in exports', () => {
  const md = markdown(sample)
  expect(md).toContain('Simulated incident')
  expect(md).toContain('Availability at detection was 0%. [1]')
  expect(md).toContain('[1] Service outage')
})

it('uses only the selected source and never opens host incidents in demo mode', () => {
  expect(initialCase('#assistant?source=local&incident=LOC-0001', false)).toEqual({
    source: 'example',
    id: '',
  })
  expect(initialCase('#assistant?source=local&incident=LOC-0001', true)).toEqual({
    source: 'local',
    id: 'LOC-0001',
  })
  expect(initialCase('#assistant?source=sandbox&incident=SIM-0004', false)).toEqual({
    source: 'sandbox',
    id: 'SIM-0004',
  })
})
