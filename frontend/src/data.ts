import { gunzipSync, strFromU8 } from 'fflate'
import archive from './evidence.b64?raw'

export type State = 'CORRECT_ACCEPT' | 'CORRECT_REJECT' | 'FALSE_ACCEPT' | 'FALSE_REJECT' | 'UNCHECKED'
export type Side = 'request' | 'response'
export type Layer = 'source' | 'proxy' | 'client' | 'decoder' | 'server'
export type Arm = 'prompt' | 'constrained' | 'repair'
export type Family = 'shape' | 'choice' | 'length' | 'pattern' | 'numeric' | 'nested'
export type Mode =
  'live' | 'pattern-first' | 'healthy' | 'equivalent' | 'strip' | 'stale' | 'tighten' | 'skip'
type Schema = Record<string, unknown>
type ErrorRow = { path: string; rule: string; limit: unknown; schema_path: string }
export type Probe = {
  value: unknown
  valid: boolean
  path: string
  first: Layer | null
  checks: { status: State; errors: ErrorRow[]; reason?: string }[]
}
export type Trace = {
  id: string
  direction: Side
  first: Layer | null
  mode: Mode
  tool: string
  loss: string[]
  pytest: string
  layers: { name: Layer; declared: Schema | null; mode: string; effective?: Schema }[]
  probes: Probe[]
}
type Case = {
  id: string
  family: Family
  tool: string
  contract: Schema
  probes: { valid: boolean; value: unknown }[]
}
type Turn = {
  elapsed_ms: number
  status: number
  request: object
  response: {
    usage?: { prompt_tokens: number; completion_tokens: number; total_tokens: number }
    choices?: { message: { content: string } }[]
  }
}
type Analysis = {
  errors: ErrorRow[]
  text: string | null
  value: unknown
  valid: boolean
  output_bpe: number | null
}
type Live = {
  id: string
  probe: number
  input: unknown
  legal: boolean
  status: State
  reason: string
  result: Analysis
  turns: Turn[]
}
type Trial = {
  id: string
  case_id: string
  arm: Arm
  analyses: Analysis[]
  turns: Turn[]
  semantic: boolean
  valid: boolean
  target: unknown
}
type Score = {
  hits: number
  rate: number
  ci: [number, number]
  delta: number
  delta_ci: [number, number]
  wins: number
  losses: number
}
type Stat = {
  count: number
  retries: number
  valid: Score
  semantic: Score
  total_tokens: number
  prompt_tokens: number
  completion_tokens: number
  p95_ms: number
}
type Base = {
  accuracy: number
  hits: number
  controls: number
  faults: number
  false_rate: number
  unknown_rate: number
  delta_vs_endpoint_ci: [number, number]
}
type Session = {
  device: string
  model: string
  version: string
  sha256: string
  port: number
  stopped: boolean
}
export type Arm2 = 'prompt' | 'constrained' | 'blind' | 'field'
type Metric = 'valid' | 'semantic' | 'joint' | 'cost' | 'p95_ms' | 'trigger' | 'repaired' | 'faithful'
type ArmSummary = {
  hits: Record<'valid' | 'semantic' | 'joint' | 'retries' | 'repaired' | 'faithful', number>
  count: number
  metrics: Record<Metric, number>
  ci: Record<Metric, [number, number]>
  total_tokens: number
  prompt_tokens: number
  completion_tokens: number
}
export type Verdict = 'GRAMMAR_BLOCKED' | 'GRAMMAR_LEAK_LATENT' | 'UNOBSERVABLE'
type Counts = Record<Verdict, number>
type Route = { blocked: boolean; step: number; token: number; prefix: string; piece: string }
export type Reach = {
  id: string
  family: Family
  probe: number
  status: Verdict
  reason: string
  text: string
  replacement: unknown
  routes: Partial<Record<'bpe' | 'character', Route>>
}
type Study = {
  tasks: Record<
    string,
    { id: string; tool: string; family: string; prompt: string; schema: object; expected: unknown }
  >
  prefix: {
    rows: Reach[]
    commit: string
    tag: string
    session: Session
    summary: {
      states: Counts
      compiled: number
      families: Record<Family, Counts>
      controls: Record<string, { reachable: number; total: number }>
    }
    compilations: { id: string; response: { generation_settings: { grammar: string } } }[]
    masks: Record<
      string,
      Record<'bpe' | 'character', { ids: number[]; logits: (0 | '-inf')[]; eog: number }>
    >
  }
  hard: {
    session: Session
    rows: (Omit<Trial, 'arm' | 'case_id'> & { arm: Arm2; joint: boolean; family: string })[]
    summary: {
      arms: Record<Arm2, ArmSummary>
      comparisons: Record<string, Record<Metric, { delta: number; ci: [number, number] }>>
    }
  }
}
type Evidence = {
  v2: Study
  cases: Case[]
  traces: Trace[]
  tasks: Record<string, { prompt: string }>
  freeze: string
  tag: string
  baseline: { summary: Record<'text' | 'endpoint' | 'relay', Base> }
  matrix: {
    rows: Live[]
    sessions: Session[]
    commit: string
    summary: {
      leaked: number
      tokens: number
      states: Record<State, number>
      reasons: Record<string, number>
    }
  }
  repair: { rows: Trial[]; sessions: Session[]; summary: Record<Arm, Stat> }
}
export const data: Evidence = JSON.parse(
  strFromU8(gunzipSync(Uint8Array.from(atob(archive.trim()), (c) => c.charCodeAt(0)))),
)
export const families: Record<Family, string> = {
  shape: '必填与额外字段',
  choice: '枚举与常量',
  length: '字符串长度',
  pattern: '正则与组合约束',
  numeric: '数值边界',
  nested: '嵌套与联合类型',
}
export const modes: Record<Mode, string> = {
  live: 'llama.cpp · 实测',
  'pattern-first': '正则优先 · 注入',
  strip: '代理剥离',
  stale: '同 $id 缓存串用',
  tighten: '客户端收紧',
  skip: '末端跳过',
  healthy: '健康链路',
  equivalent: '等价改写',
}
export const sideModes = (d: Side) =>
  (Object.keys(modes) as Mode[]).filter(
    (x) => d === 'request' || !['live', 'pattern-first'].includes(x),
  )
export const arms: Record<Arm, string> = {
  prompt: 'Prompt Only',
  constrained: 'Constrained',
  repair: 'Field Repair',
}
export const labels: Record<State, string> = {
  CORRECT_ACCEPT: '正常放行',
  CORRECT_REJECT: '正确拦截',
  FALSE_ACCEPT: '约束漏放',
  FALSE_REJECT: '错误拦截',
  UNCHECKED: '未校验',
}
export const tone = (s: State) => (s === 'UNCHECKED' ? 'warn' : s.startsWith('FALSE') ? 'fail' : 'good')
export const layerNames: Record<Layer, string> = {
  source: '源 Schema',
  proxy: 'MCP 代理',
  client: '客户端',
  decoder: '受限解码',
  server: '服务端校验',
}
export const pct = (x: number) => Number((x * 100).toFixed(1)) + '%'
export const fmt = (n: number) => n.toLocaleString('en-US', { maximumFractionDigits: 1 })
export const repo = 'https://github.com/eason20050822/schemarelay'
export const native = (id: string, p: number) =>
  data.matrix.rows.find((r) => r.id === id && r.probe === p)!
export const getTrace = (id: string, d: Side, m: Mode) =>
  data.traces.find((r) => r.id === id && r.direction === d && r.mode === m)!
export const openTrace = (id: string, d: Side, m: Mode, p: number, layer?: Layer) => {
  location.hash = ['/trace', id, d, m, p, layer || ''].join('/')
}
export const pretty = (obj: unknown) => JSON.stringify(obj, null, 2)
export function short(value: unknown) {
  if (typeof value === 'object' && value && Object.keys(value).length === 1) {
    const field = Object.values(value)[0]
    if (typeof field === 'string') return field || '""'
    return JSON.stringify(field)
  }
  return JSON.stringify(value)
}
