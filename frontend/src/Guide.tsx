import { useState } from 'react'
import { Braces, Cable, GitPullRequest, Server, SquareTerminal } from 'lucide-react'
import { CopyButton } from './shared'
import { repo } from './data'

const setup = `git clone https://github.com/eason20050822/schemarelay.git
cd schemarelay
python -m pip install -e ".[dev]"`
const replay = `schemarelay bench-layers --check
schemarelay bench-llama --check
schemarelay bench-v2 --check
schemarelay export-demo --check`
const external = {
  Python:
    'python -m schemarelay.proxy --schema examples/lookup.json --direction response --preset strip',
  TypeScript: 'node examples/gateway.ts examples/lookup.json --drop-output',
}
const ci = `name: Check tool contracts
on: [pull_request]
permissions:
  contents: read
jobs:
  audit:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v7
      - uses: actions/setup-python@v7
        with:
          python-version: "3.11"
      - run: python -m pip install -e .
      - run: >
          schemarelay trace --schema examples/lookup.json
          --direction response
          --proxy "node examples/gateway.ts examples/lookup.json"
          --junit-xml results.xml --github-annotations`
function Snippet({ name, text }: { name: string; text: string }) {
  return (
    <div className="snippet">
      <div className="row">
        <code>{name}</code>
        <CopyButton label={'复制 ' + name} text={text} />
      </div>
      <pre>{text}</pre>
    </div>
  )
}
export default function Guide() {
  const [lang, setLang] = useState<keyof typeof external>('Python')
  const [port, setPort] = useState(''),
    [strategy, pick] = useState('pattern-first')
  const valid = /^\d{1,5}$/.test(port) && Number(port) > 0 && Number(port) <= 65535
  return (
    <>
      <div className="page-head">
        <h1>CLI 与 MCP 接入</h1>
        <p className="device">浏览器只生成命令。外部进程在本地终端执行。</p>
      </div>
      <div className="two-up guides">
        <div>
          <section className="panel">
            <h2>
              <SquareTerminal size={17} />
              安装与验证
            </h2>
            <Snippet name="安装" text={setup} />
            <Snippet name="校验归档" text={replay} />
            <p>Python 3.10+。校验已记录的数据不加载模型。实测时使用独立输出目录。</p>
          </section>
          <section className="panel">
            <h2>
              <Cable size={17} />
              批量契约体检
            </h2>
            <Snippet
              name="lint-schema"
              text='schemarelay lint-schema "examples/*.json" --junit-xml lint.xml --github-annotations --report-html lint.html'
            />
            <Snippet
              name="scan-mcp"
              text={
                'schemarelay scan-mcp --stdio-cmd "' + external[lang] + '" --report-html inventory.html'
              }
            />
            <Snippet
              name="Streamable HTTP"
              text={
                'python examples/inventory.py\n# 在另一个终端运行夹具打印的命令\nschemarelay scan-mcp --http-url http://127.0.0.1:<实际端口>/mcp'
              }
            />
            <p>
              先初始化，逐页读 tools/list。支持 JSON 与 SSE，不发 tools/call。静态风险返回
              1，执行失败返回 3。缺失可选 outputSchema 仅提示覆盖缺口。
            </p>
            <p>显式添加 --backend 才会将入参声明和探针交给模型。只有生成值违反源声明才能确认漏放。</p>
          </section>
          <section className="panel">
            <h2>
              <Braces size={17} />
              单份契约
            </h2>
            <select aria-label="追踪预设" value={strategy} onChange={(e) => pick(e.target.value)}>
              {['pattern-first', 'strip', 'tighten', 'stale', 'skip', 'healthy', 'equivalent'].map(
                (k) => (
                  <option key={k}>{k}</option>
                ),
              )}
            </select>
            <Snippet
              name="trace"
              text={
                'schemarelay trace --schema examples/lookup.json --direction request --proxy ' +
                strategy +
                ' --export-ci cases --report-html trace.html'
              }
            />
            <p>
              用 --probes probes.json 提供一个 JSON
              数组，同时包含合法值与非法值。未指定时先匹配冻结样本，再尝试有限生成。
            </p>
            <Snippet
              name="audit"
              text="schemarelay audit --suite all --junit-xml relay.xml --github-annotations --export-ci regressions"
            />
            <p>
              全套注入预期返回 1。健康基线追加 --proxy healthy。0 表示未发现已证实分歧，2 为参数错误，3
              为执行失败或不支持的方言。
            </p>
          </section>
        </div>
        <div>
          <section className="panel">
            <h2>
              <Cable size={17} />
              标准 MCP stdio
            </h2>
            <div className="segmented">
              {(['Python', 'TypeScript'] as const).map((k) => (
                <button key={k} aria-pressed={lang === k} onClick={() => setLang(k)}>
                  {k}
                </button>
              ))}
            </div>
            <Snippet
              name="MCP"
              text={
                'schemarelay trace --direction response --schema examples/lookup-tool.json --proxy "' +
                external[lang] +
                '" --tool relay'
              }
            />
            <p>
              该夹具剥离 outputSchema 和 annotations。读取
              initialize、tools/list，不调用外部工具。仅运行可信命令。
              <a
                href={
                  repo +
                  '/blob/main/' +
                  (lang === 'Python' ? 'schemarelay/proxy.py' : 'examples/gateway.ts')
                }
                target="_blank"
                rel="noreferrer"
              >
                查看代理代码 ↗
              </a>
            </p>
          </section>
          <section className="panel">
            <h2>
              <Server size={17} />
              本机 llama-server
            </h2>
            <label className="row">
              已启动服务的回环端口{' '}
              <input
                inputMode="numeric"
                aria-label="回环端口"
                value={port}
                placeholder="输入实际端口"
                onChange={(e) => setPort(e.target.value)}
              />
            </label>
            {valid && (
              <Snippet
                name="backend"
                text={
                  'schemarelay trace --schema examples/lookup.json --direction request --backend http://127.0.0.1:' +
                  port +
                  ' --report-html native.html'
                }
              />
            )}
            <Snippet name="重新实测" text="schemarelay bench-llama --output .local/repeat" />
            <Snippet name="Study v2" text="schemarelay bench-v2 --output .local/v2-repeat" />
            <p>
              v2 重测绑定 Windows x64 build 13731 及同包原生库。独立运行可追加 --study prefix 或 --study
              hard。
            </p>
            <p>
              重新实测需冻结标签、本地 GGUF 和 llama-server。使用 SCHEMARELAY_GGUF、SCHEMARELAY_SERVER
              指定文件，端口自动分配。
            </p>
          </section>
          <section className="panel">
            <h2>
              <GitPullRequest size={17} />
              GitHub Actions
            </h2>
            <Snippet name="workflow" text={ci} />
            <p>示例在项目仓库根目录运行。给 Node 命令追加 --drop-output 即可验证 PR 阻断。</p>
          </section>
        </div>
      </div>
    </>
  )
}
