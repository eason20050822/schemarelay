import { useState } from 'react'
import {
  ArrowRight,
  ArrowLeft,
  ArrowUpRight,
  ArrowRightLeft,
  Braces,
  Cable,
  Check,
  ChevronDown,
  CodeXml,
  Cpu,
  Database,
  FileJson2,
  Fingerprint,
  GitCompareArrows,
  ShieldCheck,
  TriangleAlert,
  Unplug,
  X,
} from 'lucide-react'
import {
  data,
  layerNames,
  labels,
  native,
  getTrace,
  modes,
  openTrace,
  repo,
  short,
  sideModes,
  tone,
  type Mode,
  type Probe,
  type Side,
  type Trace,
} from './data'
import { CopyButton, Json, Raw } from './shared'

const icons = { source: FileJson2, proxy: Cable, client: CodeXml, decoder: Cpu, server: ShieldCheck }
const implementation =
  'https://github.com/ggml-org/llama.cpp/blob/3c13a6e30951f860e91391cc898ed1407daa3c73/common/json-schema-to-grammar.cpp#L1005-L1021'
function explanation(run: Trace, row: Probe, index: number) {
  const check = row.checks[index],
    layer = run.layers[index]
  const error = check.errors[0] ?? row.checks[0].errors[0]
  if (layer.name === 'proxy' && run.loss.length)
    return '工具声明缺少 ' + run.loss.join('、') + '，下游无法还原原始输出契约。'
  if (check.reason === 'missing') return '上游没有交付输出声明，客户端跳过了校验。'
  if (check.reason === 'skipped') return '声明仍在，末端未执行校验。'
  if (check.reason === 'substitution') return '输出被替换为另一合法值，无法推断内部语法是否拒绝了原值。'
  if (check.reason === 'other_invalid') return '解码器换了一个值，生成结果依然违反源契约。'
  if (check.status === 'UNCHECKED') return '当前观察不足以证明接受或拒绝。'
  if (layer.mode === 'id-cache') return '客户端复用了相同 $id 的旧校验器，当前声明与生效规则不同。'
  if (check.status === 'FALSE_REJECT') return '新增约束 ' + error?.rule + ' 拒绝了原本合法的输入。'
  if (check.status === 'FALSE_ACCEPT') {
    if (error?.rule === 'maxLength' && typeof row.value === 'object' && row.value) {
      const field = Object.values(row.value)[0]
      if (typeof field === 'string')
        return (
          '实际长度 ' +
          Array.from(field).length +
          '，超过 maxLength = ' +
          error.limit +
          '。' +
          (run.mode === 'live' ? '解码器仍原样生成该值。' : '当前层仍放行该值。')
        )
    }
    return '源契约要求 ' + (error?.rule ?? '遵守声明') + '，当前层放行了非法值。'
  }
  return check.status === 'CORRECT_ACCEPT'
    ? '该值满足原始契约，当前层放行。'
    : '该值违反 ' + (error?.rule ?? '源契约') + '，当前层正确拦截。'
}
function Pipeline({
  run,
  probe,
  selected,
  choose,
}: {
  run: Trace
  probe: Probe
  selected: number
  choose: (index: number) => void
}) {
  return (
    <div className="pipeline">
      {run.layers.map((layer, i) => {
        const Icon = icons[layer.name],
          step = probe.checks[i],
          anchor = layer.name === probe.first
        const title =
          layer.name === 'decoder' && run.mode === 'live' ? 'llama.cpp' : layerNames[layer.name]
        return (
          <button
            key={layer.name}
            className={'step ' + tone(step.status) + (anchor ? ' anchor' : '')}
            aria-pressed={i === selected}
            onClick={() => choose(i)}
            data-stage={layer.name}
          >
            {anchor && (
              <span className="signal">
                <Fingerprint size={13} />
                首次分歧
              </span>
            )}
            <div className="step-label">
              <span>
                <Icon size={19} />
              </span>
              <strong>{title}</strong>
              <small>0{i + 1}</small>
            </div>
            <div className="light">
              <i />
              {step.status === 'UNCHECKED' && layer.mode === 'llama.cpp'
                ? '不可判定'
                : labels[step.status]}
            </div>
            <code>{step.status}</code>
            {i < run.layers.length - 1 && (
              <span className="wire">
                <i />
                <ArrowRight size={15} />
              </span>
            )}
          </button>
        )
      })}
    </div>
  )
}

function StageCard({ run, row, n, probe }: { run: Trace; row: Probe; n: number; probe: number }) {
  const layer = run.layers[n],
    step = row.checks[n]
  const real = layer.mode === 'llama.cpp'
  const actual = native(run.id, probe)
  const turn = actual.turns[0],
    usage = turn.response.usage
  const keyword = (step.errors[0] ?? row.checks[0].errors[0])?.rule
  const reference = run.id.startsWith('pattern') && ['minLength', 'maxLength'].includes(keyword)
  return (
    <article className="panel evidence">
      <header className="panel-head">
        <span>
          <Database size={16} />
          {real ? '解码证据' : layerNames[layer.name] + ' · 生效声明'}
        </span>
        <code>{real ? 'llama.cpp · b13731' : layer.mode}</code>
      </header>
      <div className="inspected">
        {real ? (
          <>
            <div className="output-label">
              模型原始输出 <span>HTTP {turn.status}</span>
            </div>
            <pre className="generation">{actual.result.text ?? '无生成文本'}</pre>
            <div className="meters">
              <span>
                输入 <b>{usage?.prompt_tokens ?? '—'}</b> tokens
              </span>
              <span>
                输出 <b>{usage?.completion_tokens ?? '—'}</b> tokens
              </span>
              <span>
                耗时 <b>{turn.elapsed_ms.toFixed(1)}</b> ms
              </span>
            </div>
            {reference && (
              <div className="source-link">
                <a target="_blank" href={implementation} rel="noreferrer">
                  json-schema-to-grammar.cpp <ArrowUpRight size={14} />
                </a>
                <pre>
                  <i>1007</i> if (!str.pattern.empty()) {'{'}
                  {'\n'}
                  <i>1008</i> <b>return</b> _visit_pattern(str.pattern, rule_name);{'\n'}
                  <i> ···</i>
                  {'\n'}
                  <i>1017</i> if (str.min_length &gt; 0 || str.max_length &gt;= 0) {'{'}
                </pre>
              </div>
            )}
            {!reference && (
              <p className="hint">
                原样生成非法值可证明漏放。生成另一合法值时，黑盒无法给出原值的拒绝证据。
              </p>
            )}
          </>
        ) : layer.declared ? (
          <Json value={layer.effective ?? layer.declared} mark={keyword} />
        ) : (
          <div className="absent">
            <Unplug size={25} />
            <strong>outputSchema 缺失</strong>
            <p>没有可供校验的输出声明。</p>
          </div>
        )}
      </div>
      <Raw
        value={real ? turn : { layer, check: step, loss: run.loss }}
        label={real ? '查看完整请求与响应' : '查看声明与校验结果'}
      />
    </article>
  )
}

export default function TraceView({ route }: { route: string[] }) {
  const [caseId, d, m, pos, focus] = route
  const spec = data.cases.find((c) => c.id === caseId) ?? data.cases.find((c) => c.id === 'pattern-01')!
  const side: Side = d === 'response' ? 'response' : 'request'
  const mode = sideModes(side).find((x) => x === m) ?? (side === 'request' ? 'live' : 'strip')
  const probe = /^[0-3]$/.test(pos) ? Number(pos) : 2
  const run = getTrace(spec.id, side, mode)
  const row = run.probes[probe]
  const index = (name: string) => run.layers.findIndex((s) => s.name === name)
  const active =
    index(focus) >= 0 ? index(focus) : index(row.first ?? (mode === 'live' ? 'decoder' : 'client'))
  const [selected, choose] = useState(active)
  const check = row.checks[selected],
    stage = run.layers[selected],
    first = stage.name === row.first
  const rule = (check.errors[0] ?? row.checks[0].errors[0])?.rule
  const schemaKey = side === 'request' ? 'inputSchema' : 'outputSchema'
  const move = (by: number) =>
    openTrace(
      data.cases[(data.cases.indexOf(spec) + by + data.cases.length) % data.cases.length].id,
      side,
      mode,
      probe,
    )
  return (
    <div className="trace">
      <div className="page-head">
        <div className="flex items-center flex-wrap gap-4">
          <h1>跨层追踪台</h1>
          <div className="case-picker">
            <button aria-label="上一份声明" onClick={() => move(-1)}>
              <ArrowLeft size={14} />
            </button>
            <label>
              {spec.id}
              <ChevronDown size={13} />
              <select
                aria-label="选择 Schema"
                value={spec.id}
                onChange={(e) => openTrace(e.target.value, side, mode, probe)}
              >
                {data.cases.map((c) => (
                  <option key={c.id} value={c.id}>
                    {c.id} · {c.tool}
                  </option>
                ))}
              </select>
            </label>
            <button aria-label="下一份声明" onClick={() => move(1)}>
              <ArrowRight size={14} />
            </button>
          </div>
        </div>
        <div className="page-actions">
          <div className="segmented">
            {(['request', 'response'] as const).map((key) => (
              <button
                key={key}
                aria-pressed={side === key}
                onClick={() => openTrace(spec.id, key, key === 'request' ? 'live' : 'strip', probe)}
              >
                {key === 'request' ? <ArrowRight size={15} /> : <ArrowLeft size={15} />}
                {key === 'request' ? '入参路径' : '返回路径'}
              </button>
            ))}
          </div>
          <CopyButton label="复制 pytest 用例" primary text={run.pytest} />
        </div>
      </div>
      <section className="panel canvas">
        <div className="control-row">
          <div className="tool-name">
            <Braces size={18} />
            <strong>{spec.tool}</strong>
            <code>{schemaKey}</code>
          </div>
          <div className="probe-row">
            <span>探针</span>
            {run.probes.map((p, i) => (
              <button
                key={i}
                className={p.valid ? 'valid' : 'invalid'}
                data-probe={i}
                aria-pressed={i === probe}
                onClick={() => openTrace(spec.id, side, mode, i)}
                title={JSON.stringify(p.value)}
              >
                {p.valid ? <Check size={14} /> : <X size={14} />}
                <code>{short(p.value)}</code>
              </button>
            ))}
          </div>
          <label className="mode">
            <ArrowRightLeft size={14} />
            <select
              aria-label="选择追踪场景"
              value={mode}
              onChange={(e) => openTrace(spec.id, side, e.target.value as Mode, probe)}
            >
              {sideModes(side).map((k) => (
                <option key={k} value={k}>
                  {modes[k]}
                </option>
              ))}
            </select>
          </label>
        </div>
        <Pipeline run={run} probe={row} selected={selected} choose={choose} />
        <div className="canvas-foot">
          <span className="truncate" title={JSON.stringify(row.value)}>
            探针输入 <code>{JSON.stringify(row.value)}</code>
          </span>
          <span>
            {mode === 'live'
              ? '解码层为本机实测，其余层独立重放原探针。'
              : mode === 'healthy'
                ? '按各层公开声明独立重放。'
                : 'MCP 夹具 · 独立重放同一探针'}
          </span>
        </div>
      </section>
      <section className={'summary ' + tone(check.status)} role="status">
        <div className="alert-icon">
          {check.status.startsWith('CORRECT') ? <ShieldCheck size={21} /> : <TriangleAlert size={21} />}
        </div>
        <div className="summary-text">
          <b>
            {first ? '首次分歧 · ' : ''}
            {stage.mode === 'llama.cpp' ? 'llama.cpp GBNF' : layerNames[stage.name]}
          </b>
          <code>{row.path || '/'}</code>
          <span>{explanation(run, row, selected)}</span>
        </div>
        <code className="status-code">{check.status}</code>
      </section>
      <div className="two-up">
        <article className="panel contract">
          <header className="panel-head">
            <span>
              <FileJson2 size={16} />
              原始契约
            </span>
            <code>Draft 2020-12</code>
          </header>
          <Json value={spec.contract} mark={rule} />
          <div className="source-note">
            <GitCompareArrows size={14} />
            标准裁判 <code>{row.valid ? 'VALID' : 'INVALID'}</code>
            <span>{rule ?? '符合声明'}</span>
          </div>
        </article>
        <StageCard run={run} row={row} n={selected} probe={probe} />
      </div>
      <div className="panel-links">
        <span>
          <CodeXml size={14} /> {spec.id} · {modes[mode]}
        </span>
        <a href={repo + '/blob/main/docs/PROTOCOL.md'} target="_blank" rel="noreferrer">
          实验协议 <ArrowUpRight size={13} />
        </a>
      </div>
    </div>
  )
}
