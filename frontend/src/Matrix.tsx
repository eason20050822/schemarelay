import { useState } from 'react'
import { ArrowUpRight, ChevronRight, Search, X } from 'lucide-react'
import {
  data,
  families,
  getTrace,
  layerNames,
  modes,
  native,
  openTrace,
  sideModes,
  tone,
  type Mode,
  type Side,
  type State,
} from './data'
import { Raw } from './shared'

const stateLabels: Record<State, string> = {
  CORRECT_ACCEPT: '合法放行',
  CORRECT_REJECT: '非法拦截',
  FALSE_ACCEPT: '漏放',
  FALSE_REJECT: '误杀',
  UNCHECKED: '未校验 / 不可判定',
}
const matrix = data.matrix.summary
type Selection = { id: string; probe: number; index: number }
function Inspect({
  selection,
  side,
  mode,
  close,
}: {
  selection: Selection
  side: Side
  mode: Mode
  close: () => void
}) {
  const { id, probe, index } = selection
  const run = getTrace(id, side, mode),
    layer = run.layers[index],
    row = run.probes[probe],
    check = row.checks[index]
  const actual = native(id, probe)
  const live = layer.mode === 'llama.cpp'
  return (
    <div className="inspect">
      <div className="scrim" onClick={close} />
      <section
        role="dialog"
        aria-label="单元格证据"
        aria-modal="true"
        className="panel drawer"
        onKeyDown={(e) => {
          if (e.key === 'Escape') close()
        }}
      >
        <div className="panel-head">
          <span>
            {id} · P{probe + 1} / {layerNames[layer.name]}
          </span>
          <button autoFocus aria-label="关闭证据" onClick={close}>
            <X size={18} />
          </button>
        </div>
        <div className="drawer-inner">
          <h2 className={'colored ' + tone(check.status)}>
            {check.status} · {stateLabels[check.status]}
          </h2>
          <p>原始探针 · {row.valid ? '合法' : '非法'}</p>
          <pre>{JSON.stringify(row.value, null, 2)}</pre>
          <p>当前层 · {modes[mode]}</p>
          <pre>{JSON.stringify(check, null, 2)}</pre>
          {side === 'request' && (
            <>
              <p>{live ? 'llama.cpp 原始输出' : '同一探针的独立 llama.cpp 原始输出'}</p>
              <pre>{actual.result.text ?? '无生成文本'}</pre>
              <Raw label="原始请求、响应与 Token" value={actual.turns[0]} />
              {actual.reason === 'substitution' && (
                <a className="btn prefix-jump" href={'#/matrix/v2/' + id + '/' + probe}>
                  核对原生语法掩码 <ArrowUpRight size={14} />
                </a>
              )}
            </>
          )}
          <Raw label="本层声明及有效规则" value={layer} />
          <button className="btn primary" onClick={() => openTrace(id, side, mode, probe, layer.name)}>
            打开跨层追踪 <ArrowUpRight size={15} />
          </button>
        </div>
      </section>
    </div>
  )
}
export default function Matrix() {
  const [side, setSide] = useState<Side>('request'),
    [mode, setMode] = useState<Mode>('live')
  const [family, pick] = useState('all'),
    [query, search] = useState(''),
    [only, setOnly] = useState(false)
  const [selection, select] = useState<Selection | null>(null)
  const runs = data.cases
    .filter(
      (c) =>
        (family === 'all' || c.family === family) &&
        (c.id + ' ' + c.tool).includes(query.trim().toLowerCase()),
    )
    .map((c) => getTrace(c.id, side, mode))
    .filter((run) => !only || run.first)
  const layers = getTrace(data.cases[0].id, side, mode).layers
  return (
    <>
      <div className="page-head">
        <h1>兼容矩阵</h1>
        <div className="page-actions">
          <div className="segmented">
            {(['request', 'response'] as const).map((s) => (
              <button
                key={s}
                aria-pressed={side === s}
                onClick={() => {
                  setSide(s)
                  setMode(s === 'request' ? 'live' : 'strip')
                }}
              >
                {s === 'request' ? '入参路径' : '返回路径'}
              </button>
            ))}
          </div>
          <select aria-label="矩阵场景" value={mode} onChange={(e) => setMode(e.target.value as Mode)}>
            {sideModes(side).map((m) => (
              <option key={m} value={m}>
                {modes[m]}
              </option>
            ))}
          </select>
        </div>
      </div>
      {mode === 'live' && (
        <div className="metrics">
          {[
            [data.cases.length, '冻结声明'],
            [data.matrix.rows.length, '真实解码'],
            [matrix.leaked, '出现漏放的声明'],
            [matrix.states.FALSE_ACCEPT, '违规输出'],
            [matrix.states.UNCHECKED, '不可判定'],
          ].map(([v, label]) => (
            <div key={label}>
              <span>{label}</span>
              <strong>{v}</strong>
            </div>
          ))}
        </div>
      )}
      <div className="panel heat">
        <div className="toolbar">
          <div className="row">
            <select value={family} onChange={(e) => pick(e.target.value)} aria-label="约束族">
              <option value="all">全部约束族</option>
              {Object.entries(families).map(([k, v]) => (
                <option key={k} value={k}>
                  {v}
                </option>
              ))}
            </select>
            <label className="row">
              <input type="checkbox" checked={only} onChange={(e) => setOnly(e.target.checked)} />
              仅看分歧
            </label>
          </div>
          <label className="find">
            <Search size={14} />
            <input
              type="search"
              aria-label="查找声明"
              placeholder="编号或工具名"
              value={query}
              onChange={(e) => search(e.target.value)}
            />
          </label>
        </div>
        <div className="legend">
          {Object.entries(stateLabels).map(([s, t]) => (
            <span key={s}>
              <i className={'tile ' + s} />
              {t}
            </span>
          ))}
        </div>
        <p className="help">
          每格按阅读顺序排列，前两个探针合法，后两个非法。点击色块查看证据。
          {mode === 'live' ? '仅解码列为原生实测，替换原值不计正确拒绝。' : '当前为受控 MCP 夹具回放。'}
        </p>
        <div className={'matrix-table ' + side}>
          <div className="heat-row heat-head">
            <span>声明 · {runs.length} 份</span>
            {layers.map((l) => (
              <span key={l.name}>{l.mode === 'llama.cpp' ? 'llama.cpp' : layerNames[l.name]}</span>
            ))}
            <span />
          </div>
          {runs.map((run) => (
            <div className="heat-row" key={run.id}>
              <div className="spec-cell">
                <code>{run.id}</code>
                <span>{run.tool}</span>
              </div>
              {run.layers.map((l, n) => (
                <div className="tiles" key={l.name}>
                  {run.probes.map((p, i) => {
                    const status = p.checks[n].status
                    const title = run.id + ' / ' + l.name + ' / P' + (i + 1) + ' / ' + status
                    return (
                      <button
                        key={i}
                        className={'tile ' + status}
                        aria-label={title}
                        title={title}
                        onClick={() => select({ id: run.id, probe: i, index: n })}
                      />
                    )
                  })}
                </div>
              ))}
              <button
                aria-label={'追踪 ' + run.id}
                onClick={() =>
                  openTrace(
                    run.id,
                    side,
                    mode,
                    run.probes.findIndex((p) => p.first) >= 0
                      ? run.probes.findIndex((p) => p.first)
                      : 2,
                  )
                }
              >
                <ChevronRight size={16} />
              </button>
            </div>
          ))}
        </div>
        {!runs.length && <p className="empty">没有符合条件的声明。</p>}
      </div>
      {selection && (
        <Inspect selection={selection} side={side} mode={mode} close={() => select(null)} />
      )}
    </>
  )
}
