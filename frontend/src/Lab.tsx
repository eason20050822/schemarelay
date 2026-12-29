import { useState } from 'react'
import {
  Bar,
  BarChart,
  CartesianGrid,
  ErrorBar,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts'
import { ChevronDown, Cpu, FlaskConical } from 'lucide-react'
import { data, fmt, pct, pretty, type Arm } from './data'
import { Raw } from './shared'

const order: Arm[] = ['prompt', 'constrained', 'repair']
const label = { prompt: 'Prompt', constrained: 'Constrained', repair: 'Repair' }
const scores = data.repair.summary
const baseline = data.baseline.summary
const localNames = { text: 'Text Diff', endpoint: 'End Only', relay: 'Relay' }
const computed = Object.entries(baseline).map(([key, item]) => ({
  ...item,
  name: localNames[key as keyof typeof localNames],
}))
const paired = order.map((k) => {
  const row = scores[k]
  return {
    name: label[k],
    valid: row.valid.rate,
    semantic: row.semantic.rate,
    input: row.prompt_tokens,
    output: row.completion_tokens,
    intervalA: [row.valid.rate - row.valid.ci[0], row.valid.ci[1] - row.valid.rate],
    intervalB: [row.semantic.rate - row.semantic.ci[0], row.semantic.ci[1] - row.semantic.rate],
  }
})
const axis = { tick: { fontSize: 11, fill: '#98adc3' }, axisLine: false, tickLine: false }
const chartKeys = [
  ['accuracy', '定位准确率', '#67debe'],
  ['false_rate', '误报率', '#ff8d7d'],
  ['unknown_rate', '未知率', '#788da9'],
]
const repairKeys = [
  ['valid', '严格合规率', '#67debe', 'intervalA'],
  ['semantic', '参数语义正确率', '#88b5ff', 'intervalB'],
]
const costKeys = [
  ['input', '输入 Token', '#82b8fa'],
  ['output', '生成 Token', '#be9af5'],
]
function Chart({ native = false }: { native?: boolean }) {
  const [cost, setCost] = useState(false)
  const keys = cost ? costKeys : native ? repairKeys : chartKeys
  const display = cost ? fmt : pct
  const chartData: Array<(typeof computed)[number] | (typeof paired)[number]> = native
    ? paired
    : computed
  return (
    <article className="panel chart">
      <header className="panel-head">
        <span>
          {native ? <Cpu size={16} /> : <FlaskConical size={16} />}
          {native ? '7B 工具调用' : '首次分歧定位'}
        </span>
        {native ? (
          <div className="segmented">
            <button aria-pressed={!cost} onClick={() => setCost(false)}>
              质量
            </button>
            <button aria-pressed={cost} onClick={() => setCost(true)}>
              Token 成本
            </button>
          </div>
        ) : (
          <code>480 故障 · 240 对照</code>
        )}
      </header>
      <div className="legend">
        {keys.map(([k, t, c]) => (
          <span key={k}>
            <i style={{ backgroundColor: c }} />
            {t}
          </span>
        ))}
      </div>
      <div className="plot">
        <ResponsiveContainer width="100%" height="100%">
          <BarChart data={chartData} margin={{ left: -20, right: 12, top: 14, bottom: 0 }} barGap={5}>
            <CartesianGrid stroke="#283648" strokeDasharray="3 5" vertical={false} />
            <XAxis dataKey="name" {...axis} interval={0} tickMargin={9} />
            <YAxis
              domain={cost ? [0, 'auto'] : [0, 1]}
              tickCount={5}
              {...axis}
              tickFormatter={display}
            />
            <Tooltip
              cursor={{ fill: '#7b9bb712' }}
              content={({ active, payload, label }) =>
                active && payload?.length ? (
                  <div className="tip">
                    <strong>{label}</strong>
                    {payload.map((p) => (
                      <p key={String(p.name)}>
                        {p.name}　{display(Number(p.value))}
                      </p>
                    ))}
                  </div>
                ) : null
              }
            />
            {keys.map(([key, name, color, ci]) => (
              <Bar
                key={key}
                name={name}
                dataKey={key}
                fill={color}
                radius={[4, 4, 0, 0]}
                isAnimationActive={false}
                maxBarSize={33}
                stackId={cost ? 'usage' : undefined}
              >
                {ci && (
                  <ErrorBar
                    dataKey={ci}
                    width={5}
                    stroke="#f2f6fb"
                    strokeWidth={1.6}
                    isAnimationActive={false}
                  />
                )}
              </Bar>
            ))}
          </BarChart>
        </ResponsiveContainer>
      </div>
      <div className="rates">
        {(native ? paired : computed).map((item) => (
          <div key={item.name}>
            <b>{item.name}</b>
            <span>
              {keys
                .map(([key]) => display(Number(item[key as keyof typeof item])))
                .join(cost ? ' + ' : ' / ')}
            </span>
          </div>
        ))}
      </div>
      <p className="help">
        {cost
          ? '累计服务端用量。每组 30 条首答，包含全部实际重试。'
          : native
            ? '白线为按题配对抽样 5,000 次得到的 95% 区间。'
            : '按声明配对重采样。固定注入位置使样本间定位比例相同。'}
      </p>
    </article>
  )
}
const pp = (v: number) => (v > 0 ? '+' : '') + Number((100 * v).toFixed(1))
export default function Lab() {
  const [arm, choose] = useState<Arm>('repair')
  const [status, filter] = useState('all')
  const rows = data.repair.rows
    .filter(
      (r) =>
        r.arm === arm &&
        (status === 'all' ||
          (status === 'wrong' && !r.semantic) ||
          (status === 'invalid' && !r.valid) ||
          (status === 'retry' && r.turns.length > 1)),
    )
    .sort((a, b) => Number(a.semantic) - Number(b.semantic) || a.id.localeCompare(b.id))
  const server = data.repair.sessions[0]
  const comparison = scores.repair.valid
  return (
    <div className="lab">
      <div className="page-head">
        <h1>定位与修复实验室</h1>
        <span className="device">
          <Cpu size={15} /> Qwen2.5-Coder 7B · Q4_K_M · {server.device.split(': ').pop()}
        </span>
      </div>
      <div className="two-up">
        <Chart />
        <Chart native />
      </div>
      <section className="panel ledger">
        <header className="panel-head">
          <span>三策略用量账本</span>
          <code>
            {data.repair.rows.length} 次首答 · {scores.repair.retries} 次重试
          </code>
        </header>
        <div className="cost-grid cost-title">
          <span>策略</span>
          <span>合规率 · 95% CI</span>
          <span>语义正确率 · 95% CI</span>
          <span>输入 + 输出</span>
          <span>总 Token</span>
          <span>P95</span>
        </div>
        {order.map((k) => {
          const item = scores[k]
          return (
            <div className="cost-grid" key={k}>
              <b>{label[k]}</b>
              {[item.valid, item.semantic].map((m, i) => (
                <span key={i} data-label={i ? '语义' : '合规'}>
                  {m.hits}/{item.count} <small>[{m.ci.map(pct).join(', ')}]</small>
                </span>
              ))}
              <span data-label="分词">
                {fmt(item.prompt_tokens)} + {fmt(item.completion_tokens)}
              </span>
              <span data-label="Token">{fmt(item.total_tokens)}</span>
              <span data-label="P95">{fmt(item.p95_ms)} ms</span>
            </div>
          )
        })}
        <p className="help">
          Repair 相对 Constrained 的合规差值为 {pp(comparison.delta)} 个百分点，95% 区间 [
          {comparison.delta_ci.map(pp).join(', ')}]。
          {scores.repair.retries === 0
            ? '没有触发重试，无法估计纠错收益。'
            : '纠错只使用字段错误，不改动原始契约。'}
        </p>
      </section>
      <section className="panel">
        <div className="toolbar">
          <div className="row">
            <h2>逐题回放</h2>
            <code>{rows.length} / 30</code>
          </div>
          <div className="segmented">
            {order.map((key) => (
              <button key={key} aria-pressed={arm === key} onClick={() => choose(key)}>
                {label[key]}
              </button>
            ))}
          </div>
          <select aria-label="筛选题目" value={status} onChange={(e) => filter(e.target.value)}>
            <option value="all">全部题目</option>
            <option value="wrong">语义错误</option>
            <option value="invalid">约束不合规</option>
            <option value="retry">发生重试</option>
          </select>
        </div>
        {rows.map((row) => (
          <details className="trial" key={row.arm + row.id}>
            <summary>
              <code>{row.id}</code>
              <span>{data.tasks[row.id].prompt}</span>
              <b className={'colored ' + (row.valid ? 'good' : 'fail')}>{row.valid ? '合规' : '违规'}</b>
              <b className={'colored ' + (row.semantic ? 'good' : 'fail')}>
                {row.semantic ? '语义正确' : '语义错误'}
              </b>
              <ChevronDown size={15} />
            </summary>
            <div className="trial-body">
              <div className="two-up">
                <div>
                  <h3>目标参数</h3>
                  <pre>{pretty(row.target)}</pre>
                </div>
                <div>
                  <h3>最终回答</h3>
                  <pre>{row.analyses.at(-1)?.text ?? '无输出'}</pre>
                </div>
              </div>
              {row.turns.map((t, i) => (
                <Raw
                  key={i}
                  label={
                    (i ? '重试' : '首答') +
                    ' · ' +
                    fmt(t.elapsed_ms) +
                    ' ms · ' +
                    (t.response.usage?.total_tokens ?? '—') +
                    ' tokens'
                  }
                  value={{ ...t, validation: row.analyses[i] }}
                />
              ))}
            </div>
          </details>
        ))}
        {!rows.length && <p className="empty">该组没有匹配的记录。</p>}
      </section>
      <Raw label="模型指纹与服务生命周期" value={server} />
    </div>
  )
}
