import { useEffect, useRef, useState } from 'react'
import { ArrowUpRight, Binary, ChevronRight, CornerDownRight, FlaskConical, Search } from 'lucide-react'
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
import { data, families, fmt, native, pct, repo, type Arm2, type Reach, type Verdict } from './data'
import { Raw } from './shared'

const { prefix, hard, tasks } = data.v2
const vLabels: Record<Verdict, string> = {
  GRAMMAR_BLOCKED: '语法阻断',
  GRAMMAR_LEAK_LATENT: '仍可达',
  UNOBSERVABLE: '不可观测',
}
export function Versions({ page, current }: { page: 'matrix' | 'lab'; current: boolean }) {
  const matrix = page === 'matrix'
  return (
    <div className="versions">
      <div className="segmented" aria-label="选择实验版本">
        <a href={'#/' + page} aria-current={!current ? 'page' : undefined}>
          v1 · {matrix ? '解码矩阵' : '定位与修复'}
        </a>
        <a href={'#/' + page + '/v2'} aria-current={current ? 'page' : undefined}>
          Study v2 · {matrix ? '前缀可达性' : '四臂对照'}
        </a>
      </div>
      <a
        href={repo + '/blob/main/docs/' + (current ? 'PROTOCOL_V2' : 'PROTOCOL') + '.md'}
        target="_blank"
        rel="noreferrer"
      >
        实验协议 <ArrowUpRight size={14} />
      </a>
    </div>
  )
}

function Candidate({ item }: { item: Reach }) {
  const [split, choose] = useState<'bpe' | 'character'>('character')
  const mask = prefix.masks[item.id + '/' + item.probe]?.[split]
  const proof = item.routes[split]
  const src = prefix.compilations.find((c) => c.id === item.id)!
  const v1 = native(item.id, item.probe)
  return (
    <section className="panel candidate">
      <div className="panel-head">
        <span>
          <Binary size={16} />
          {item.id} · P{item.probe + 1}
        </span>
        <div className="segmented">
          {(['bpe', 'character'] as const).map((s) => (
            <button key={s} aria-pressed={split === s} onClick={() => choose(s)}>
              {s === 'bpe' ? '整串 BPE' : '逐字符'}
            </button>
          ))}
        </div>
      </div>
      <div className="candidate-in">
        <div className="mask-top">
          <code>{item.status}</code>
          <span>{vLabels[item.status]}</span>
        </div>
        {proof && mask ? (
          <>
            <div className="prefix-box">
              <small>
                {proof.blocked ? '首次阻断' : '可生成至结束符'} · 第 {proof.step + 1} 步
              </small>
              <pre>
                <span>{proof.prefix}</span>
                <mark className={proof.blocked ? 'cut' : 'pass'}>{proof.piece}</mark>
                {item.text.slice(proof.prefix.length + proof.piece.length)}
              </pre>
              <div className="token-tape">
                {mask.logits.map((v, i) => (
                  <code
                    key={i}
                    className={v === '-inf' ? 'cut' : 'pass'}
                    title={'Step ' + (i + 1) + ' · logit ' + v}
                  >
                    {mask.ids[i] ?? mask.eog}
                  </code>
                ))}
              </div>
              <p>
                候选 #{proof.token} <b>logit　0 → {proof.blocked ? '−∞' : '0'}</b>
              </p>
            </div>
            <p className="mask-hint">
              青色为已通过的 token。
              {proof.blocked
                ? '红色候选被语法掩为负无穷，后续字符尚未送入。'
                : '完整目标和结束符均可达。'}
            </p>
          </>
        ) : (
          <p className="mask-hint">{item.reason}</p>
        )}
        <div className="two-up examples">
          <div>
            <h3>v1 非法目标</h3>
            <pre>{item.text}</pre>
          </div>
          <div>
            <h3>v1 模型替换</h3>
            <pre>{JSON.stringify(item.replacement)}</pre>
          </div>
        </div>
        <a className="v1-link" href={'#/trace/' + item.id + '/request/live/' + item.probe + '/decoder'}>
          回看 v1 解码现场 <ArrowUpRight size={14} />
        </a>
      </div>
      <Raw label="原生 GBNF 与编译回执" value={src} />
      <Raw label="两条候选序列与 logit 轨迹" value={prefix.masks[item.id + '/' + item.probe]} />
      <Raw label="v1 原始请求与响应" value={v1.turns[0]} />
    </section>
  )
}

export function PrefixPanel({ route }: { route: string[] }) {
  const [filter, pick] = useState('all'),
    [text, search] = useState('')
  const { controls, states } = prefix.summary
  const rows = prefix.rows.filter(
    (r) =>
      (filter === 'all' || r.family === filter) &&
      (r.id + ' ' + r.text).toLowerCase().includes(text.trim().toLowerCase()),
  )
  const selected =
    rows.find((r) => r.id === route[0] && r.probe === Number(route[1])) ??
    rows.find((r) => r.id === 'length-01' && r.probe === 3) ??
    rows[0]
  const list = useRef<HTMLDivElement>(null)
  useEffect(() => {
    const box = list.current,
      active = box?.querySelector<HTMLElement>('[aria-current]')
    if (box && active) {
      const top = active.getBoundingClientRect().top - box.getBoundingClientRect().top
      if (top < 0 || top + active.offsetHeight > box.clientHeight)
        box.scrollTop += top - (box.clientHeight - active.offsetHeight) / 2
    }
  }, [selected, filter, text])
  return (
    <div className="study">
      <div className="page-head">
        <h1>语法前缀可达性</h1>
        <span className="device">
          <Binary size={15} /> llama.cpp · b13731 · 原生 sampler
        </span>
      </div>
      <div className="metrics v2-metrics">
        {[
          [prefix.summary.compiled, '编译声明'],
          [prefix.rows.length, 'v1 合法替换'],
          [states.GRAMMAR_BLOCKED, '语法阻断'],
          [states.GRAMMAR_LEAK_LATENT, '仍可达'],
          [states.UNOBSERVABLE, '不可观测'],
        ].map(([v, label]) => (
          <div key={label}>
            <span>{label}</span>
            <strong>{v}</strong>
          </div>
        ))}
      </div>
      <div className="checkline">
        <span>
          对照可达　
          <b>
            {controls.echo_valid.reachable}/{controls.echo_valid.total}
          </b>{' '}
          合法值　
          <b>
            {controls.echo_invalid.reachable}/{controls.echo_invalid.total}
          </b>{' '}
          已知漏放
        </span>
        <span>仅检查原属性顺序的紧凑 JSON。截断的 nested-09 不计入。</span>
      </div>
      <div className="probe-layout">
        <section className="panel probe-list">
          <div className="toolbar">
            <select aria-label="前缀约束族" value={filter} onChange={(e) => pick(e.target.value)}>
              <option value="all">全部约束族</option>
              {Object.entries(prefix.summary.families).map(([k, v]) => (
                <option key={k} value={k}>
                  {families[k as keyof typeof families]} · {Object.values(v).reduce((s, n) => s + n, 0)}
                </option>
              ))}
            </select>
            <label className="find">
              <Search size={14} />
              <input
                type="search"
                aria-label="查找原始探针"
                placeholder="编号或原值"
                value={text}
                onChange={(e) => search(e.target.value)}
              />
            </label>
          </div>
          <div className="probe-hd">
            <span>探针 · {rows.length}</span>
            <span>目标 JSON</span>
            <span>候选</span>
            <i />
          </div>
          <div className="probe-scroll" ref={list}>
            {rows.map((r) => (
              <a
                key={r.id + r.probe}
                href={'#/matrix/v2/' + r.id + '/' + r.probe}
                aria-current={selected === r ? 'true' : undefined}
                title={r.text}
              >
                <span>
                  {r.id} <small>P{r.probe + 1}</small>
                </span>
                <code>{r.text}</code>
                <code>{r.routes.character?.piece ?? '—'}</code>
                <ChevronRight size={13} />
              </a>
            ))}
            {!rows.length && <p className="empty">没有符合条件的探针。</p>}
          </div>
        </section>
        {selected && <Candidate key={selected.id + selected.probe} item={selected} />}
      </div>
      <Raw label="编译会话与设备" value={prefix.session} />
    </div>
  )
}

const labels: Record<Arm2, string> = {
  prompt: 'Prompt',
  constrained: 'Constrained',
  blind: 'Blind',
  field: 'Field',
}
const keys = Object.keys(labels) as Arm2[]
const stats = hard.summary.arms
const comparison = hard.summary.comparisons['field-blind']
const ids = Object.keys(tasks)
const trials = (id: string) => keys.map((k) => hard.rows.find((t) => t.id === id && t.arm === k)!)
const pp = (x: number) => (x > 0 ? '+' : '') + Number((x * 100).toFixed(1))
const axis = { tick: { fill: '#96abc2', fontSize: 10 }, tickLine: false, axisLine: false }
function FourChart() {
  const [cost, setCost] = useState(false)
  const series = cost ? (['cost'] as const) : (['valid', 'joint'] as const)
  const rows = keys.map((k) => {
    const { metrics, ci } = stats[k]
    return {
      name: labels[k],
      ...metrics,
      ...Object.fromEntries(
        series.map((m) => [m + 'Err', [metrics[m] - ci[m][0], ci[m][1] - metrics[m]]]),
      ),
    }
  })
  const names = { valid: '严格合规', joint: '合规且语义正确', cost: '每个联合成功的 Token' }
  const colors = { valid: '#65dbbe', joint: '#8eb9ff', cost: '#c3a1fc' }
  const format = cost ? fmt : pct
  return (
    <section className="panel chart">
      <div className="panel-head">
        <span>
          <FlaskConical size={15} />
          四臂对照
        </span>
        <div className="segmented">
          <button aria-pressed={!cost} onClick={() => setCost(false)}>
            质量
          </button>
          <button aria-pressed={cost} onClick={() => setCost(true)}>
            成功成本
          </button>
        </div>
      </div>
      <div className="legend">
        {series.map((m) => (
          <span key={m}>
            <i style={{ background: colors[m] }} />
            {names[m]}
          </span>
        ))}
      </div>
      <div className="plot">
        <ResponsiveContainer width="100%" height="100%">
          <BarChart data={rows} margin={{ left: -17, right: 12, top: 10, bottom: 0 }} barGap={4}>
            <CartesianGrid vertical={false} stroke="#293a4b" strokeDasharray="3 4" />
            <XAxis dataKey="name" {...axis} interval={0} tickMargin={9} />
            <YAxis
              {...axis}
              tickCount={5}
              domain={cost ? [0, 'auto'] : [0, 1]}
              tickFormatter={format}
            />
            <Tooltip
              cursor={{ fill: '#ffffff08' }}
              content={({ active, label, payload }) =>
                active && payload?.length ? (
                  <div className="tip">
                    <strong>{label}</strong>
                    {payload.map((p) => (
                      <p key={String(p.name)}>
                        {p.name}　{format(Number(p.value))}
                      </p>
                    ))}
                  </div>
                ) : null
              }
            />
            {series.map((m) => (
              <Bar
                key={m}
                dataKey={m}
                name={names[m]}
                fill={colors[m]}
                radius={[4, 4, 0, 0]}
                maxBarSize={44}
                isAnimationActive={false}
              >
                <ErrorBar
                  dataKey={m + 'Err'}
                  stroke="#edf5ff"
                  width={5}
                  strokeWidth={1.6}
                  isAnimationActive={false}
                />
              </Bar>
            ))}
          </BarChart>
        </ResponsiveContainer>
      </div>
      <p className="help">
        白线为按题配对重采样 5,000 次的 95% 区间。
        {cost ? '包含失败调用和历史重送。' : '语义按独立目标值核对。'}
      </p>
    </section>
  )
}

function Outcome({ id }: { id: string }) {
  const [, , blind, field] = trials(id)
  if (blind.joint === field.joint) return null
  return (
    <a href={'#/lab/v2/' + id} className={field.joint ? 'plus' : 'minus'}>
      {field.joint ? '+' : '−'} {id}
    </a>
  )
}
export function RepairPanel({ current }: { current?: string }) {
  const [group, setGroup] = useState('all')
  const filtered = ids.filter((id) => {
    const [, , b, f] = trials(id)
    return (
      group === 'all' ||
      (group === 'change' && b.joint !== f.joint) ||
      (group === 'retry' && f.turns.length > 1) ||
      (group === 'wrong' && f.valid && !f.semantic)
    )
  })
  const id =
    current && filtered.includes(current)
      ? current
      : filtered.includes('hard-25')
        ? 'hard-25'
        : filtered[0]
  const task = tasks[id],
    diff = comparison.joint
  return (
    <div className="lab study">
      <div className="page-head">
        <h1>高难边界修复</h1>
        <span className="device">Qwen2.5-Coder 7B · Q4_K_M · 30 题</span>
      </div>
      <div className="two-up">
        <FourChart />
        <section className="panel delta">
          <div className="panel-head">
            <span>字段纠错 − 盲重试</span>
            <code>主终点 · 联合成功率</code>
          </div>
          <div className="delta-in">
            <div className="estimate">
              <strong>{pp(diff.delta)}</strong> 个百分点{' '}
              <small>95% CI　[{diff.ci.map(pp).join(', ')}]</small>
            </div>
            <p>
              盲重试和字段纠错各触发 {stats.field.hits.retries} 次。字段反馈多答对{' '}
              {stats.field.hits.joint - stats.blind.hits.joint} 题，区间跨过零，尚不能确认有稳定增益。
            </p>
            <div
              className="pair-tags"
              onClick={(e) => {
                if ((e.target as Element).closest('a')) {
                  setGroup('all')
                  document.querySelector('.trial-compare')?.scrollIntoView()
                }
              }}
            >
              {ids.map((k) => (
                <Outcome id={k} key={k} />
              ))}
            </div>
            <small>点击题号对照回执。绿色仅字段组答对，红色仅盲重试答对。</small>
          </div>
        </section>
      </div>
      <section className="panel ledger">
        <header className="panel-head">
          <span>逐臂账本</span>
          <code>
            {hard.rows.length} 首答 · {hard.rows.reduce((s, r) => s + r.turns.length - 1, 0)} 重试
          </code>
        </header>
        <div className="cost-grid cost-title v2-grid">
          {[
            '策略',
            '严格合规',
            '语义正确',
            '修通 / 触发',
            '联合成功 / 触发',
            '输入 + 输出',
            'Token / 成功',
            'P95 (ms)',
          ].map((k) => (
            <span key={k}>{k}</span>
          ))}
        </div>
        {keys.map((k) => {
          const a = stats[k],
            h = a.hits
          return (
            <div key={k} className="cost-grid v2-grid">
              <b>{labels[k]}</b>
              {(['valid', 'semantic'] as const).map((m) => (
                <span key={m} data-label={m === 'valid' ? '合规' : '语义'}>
                  {h[m]}/{a.count}
                  <small>[{a.ci[m].map(pct).join(', ')}]</small>
                </span>
              ))}
              <span data-label="修通">{h.retries ? h.repaired + '/' + h.retries : '—'}</span>
              <span data-label="保真">{h.retries ? h.faithful + '/' + h.retries : '—'}</span>
              <span data-label="分词">
                {fmt(a.prompt_tokens)} + {fmt(a.completion_tokens)}
              </span>
              <span data-label="Token / 成功">{fmt(a.metrics.cost)}</span>
              <span data-label="P95 ms">{fmt(a.metrics.p95_ms)}</span>
            </div>
          )
        })}
        <p className="help">
          修通只检查 Schema，联合成功还要答对参数。两项条件比例都以实际重试题为分母。P95 包括冷请求。
        </p>
        <Raw label="所有指标、配对差值与 95% 区间" value={hard.summary} />
      </section>
      <section className="panel trial-compare">
        <div className="toolbar">
          <div className="row">
            <h2>逐题对照</h2>
            <code>
              {filtered.length} / {ids.length}
            </code>
          </div>
          <select aria-label="筛选四臂样本" value={group} onChange={(e) => setGroup(e.target.value)}>
            <option value="all">全部题目</option>
            <option value="retry">触发字段纠错</option>
            <option value="change">两种重试结果翻转</option>
            <option value="wrong">字段组合法但答错</option>
          </select>
        </div>
        <div className="question-strip">
          {filtered.map((key) => (
            <a
              key={key}
              aria-label={key}
              title={tasks[key].tool}
              aria-current={id === key ? 'true' : undefined}
              href={'#/lab/v2/' + key}
            >
              {key.slice(-2)}
            </a>
          ))}
        </div>
        {task && (
          <>
            <div className="question">
              <code>
                {id}　/　{task.tool}
              </code>
              <p>{task.prompt}</p>
              <pre>目标　{JSON.stringify(task.expected)}</pre>
            </div>
            <div className="arms">
              {trials(id).map((t) => (
                <article key={id + t.arm}>
                  <div className="row">
                    <b>{labels[t.arm]}</b>
                    <span className={'colored ' + (t.joint ? 'good' : t.valid ? 'warn' : 'fail')}>
                      {t.joint ? '联合成功' : t.valid ? '合法但答错' : '违规'}
                    </span>
                  </div>
                  {t.analyses.map((a, i) => (
                    <div key={i} className="attempt">
                      <small>
                        {i ? '重试' : '首答'}　{fmt(t.turns[i].elapsed_ms)} ms
                      </small>
                      <pre>{a.text ?? '—'}</pre>
                      {a.errors.map((e, n) => (
                        <code key={n}>
                          <CornerDownRight size={11} /> {e.path || '/'} · {e.rule}
                        </code>
                      ))}
                    </div>
                  ))}
                  <Raw label={'完整回执 · ' + t.turns.length + ' 轮'} value={t.turns} />
                </article>
              ))}
            </div>
            <Raw label="原始约束与判分目标" value={task} />
          </>
        )}
      </section>
      <Raw label="模型指纹与服务生命周期" value={hard.session} />
    </div>
  )
}
