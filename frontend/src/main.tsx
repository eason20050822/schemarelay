import { useEffect, useState } from 'react'
import { createRoot } from 'react-dom/client'
import {
  Route,
  Grid3X3,
  ChartNoAxesCombined,
  SquareTerminal,
  ArrowUpRight,
  GitBranch,
  Radio,
} from 'lucide-react'
import { data, repo } from './data'
import TraceView from './TraceView'
import Matrix from './Matrix'
import Lab from './Lab'
import Guide from './Guide'
import { PrefixPanel, RepairPanel, Versions } from './Study'
import './style.css'
import './study.css'

const nav = [
  ['trace', '跨层追踪', Route],
  ['matrix', '兼容矩阵', Grid3X3],
  ['lab', '实验室', ChartNoAxesCombined],
  ['cli', 'CLI 与 MCP', SquareTerminal],
] as const
function App() {
  const [hash, setHash] = useState(location.hash)
  const [slug, ...args] = hash.replace(/^#\/?/, '').split('/')
  const page = nav.find(([key]) => slug === key) ?? nav[0]
  const v2 = args[0] === 'v2' && (page[0] === 'matrix' || page[0] === 'lab')
  const record = v2 ? data.v2.prefix : data.matrix
  const tag = v2 ? data.v2.prefix.tag : data.tag
  useEffect(() => {
    const update = () => setHash(location.hash)
    window.addEventListener('hashchange', update)
    return () => window.removeEventListener('hashchange', update)
  }, [])
  useEffect(() => {
    document.title = page[1] + ' · SchemaRelay'
    window.scrollTo(0, 0)
  }, [page, v2])
  useEffect(() => {
    if (!v2 || page[0] !== 'lab' || !args[1]) return
    const handle = requestAnimationFrame(() =>
      document.querySelector('.trial-compare')?.scrollIntoView(),
    )
    return () => cancelAnimationFrame(handle)
  }, [hash])
  return (
    <>
      <header className="mast">
        <div className="wrap head">
          <a href="#/trace" className="brand" aria-label="SchemaRelay 首页">
            <svg width="34" height="35" viewBox="0 0 36 36" fill="none" aria-hidden>
              <path d="M29 9 18 3 5 10v7l13 7 5-3-12-7v-1l7-4 6 3" fill="#75ead1" />
              <path d="m7 27 11 6 13-7v-7l-13-7-5 3 12 7v1l-7 4-6-3" fill="#8fbaff" />
              <circle cx="29" cy="9" r="3" fill="#75ead1" />
              <circle cx="7" cy="27" r="3" fill="#8fbaff" />
            </svg>
            SchemaRelay
          </a>
          <nav aria-label="诊断面板">
            {nav.map(([key, label, Icon]) => (
              <a key={key} href={'#/' + key} aria-current={page[0] === key ? 'page' : undefined}>
                <Icon size={16} />
                {label}
              </a>
            ))}
          </nav>
          <aside className="head-end">
            <span>
              <Radio size={15} />
              {location.protocol === 'file:' ? '离线归档' : '实测归档'}
            </span>
            <a href={repo} target="_blank" rel="noreferrer">
              GitHub <ArrowUpRight size={15} />
            </a>
          </aside>
        </div>
      </header>
      <main className="wrap">
        {(page[0] === 'matrix' || page[0] === 'lab') && <Versions page={page[0]} current={v2} />}
        {page[0] === 'trace' ? (
          <TraceView key={hash} route={args} />
        ) : page[0] === 'matrix' ? (
          v2 ? (
            <PrefixPanel route={args.slice(1)} />
          ) : (
            <Matrix />
          )
        ) : page[0] === 'lab' ? (
          v2 ? (
            <RepairPanel current={args[1]} />
          ) : (
            <Lab />
          )
        ) : (
          <Guide />
        )}
      </main>
      <footer className="wrap">
        <a href={repo + '/tree/' + tag} target="_blank" rel="noreferrer">
          <GitBranch size={14} />
          {tag} · {record.commit.slice(0, 7)}
        </a>
        <span>
          Draft 2020-12 <i /> MIT
        </span>
      </footer>
    </>
  )
}
createRoot(document.getElementById('root')!).render(<App />)
