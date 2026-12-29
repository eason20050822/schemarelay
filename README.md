# SchemaRelay

[在线诊断台](https://eason20050822.github.io/schemarelay/) · [下载离线 HTML](https://github.com/eason20050822/schemarelay/raw/refs/heads/main/standalone/SchemaRelay.html) · [实验报告](docs/BENCHMARK_REPORT.md) · [CI](https://github.com/eason20050822/schemarelay/actions/workflows/deploy-pages.yml)

`{"code":"abcde"}` 通过了本机 llama.cpp 的约束解码，随即被 Draft 2020-12 拒绝。原始声明里同时有 `pattern: ^[a-z]+$` 和 `maxLength: 4`。这次丢掉的是长度上限。

SchemaRelay 用成对的合法值与非法值追踪工具契约。入参追到解码和服务端，返回值追到客户端。每个分歧都带字段路径、探针、各层判断和可放进 CI 的 pytest 用例。

**Study v2**　[逐 token 查看语法阻断](https://eason20050822.github.io/schemarelay/#/matrix/v2/length-01/3) · [四臂修复对照](https://eason20050822.github.io/schemarelay/#/lab/v2) · [冻结提交 dfe362a](https://github.com/eason20050822/schemarelay/commit/dfe362af35950817718d50424058963cb14abe67) · [协议](docs/PROTOCOL_V2.md)

![真实离线诊断台。第四层原样生成超长字符串，服务端标准校验拦截。](docs/assets/trace.png)

## 复现一次漏放

在仓库根目录执行 `python -m pip install -e ".[dev]"`，需要 Python 3.10+。下面的命令用确定性夹具复现正则优先的控制流，无需模型和网络。

```sh
schemarelay trace --schema examples/lookup.json --direction request --proxy pattern-first --export-ci .local/case --report-html .local/trace.html
```

预期返回 **1**。查看 `.local/trace.html` 或运行 `python -m pytest -q .local/case`。固定夹具仍有缺陷时测试应失败。运行 `schemarelay audit --suite all --proxy healthy` 验证正常链路。省略 `--proxy healthy` 会连同故障注入一起跑。

- [真实 7B 回执](https://eason20050822.github.io/schemarelay/#/trace/pattern-01/request/live/2/decoder) 可以展开查看原始请求、模型回答和服务端用量。替换为自己的模型服务时用 `--backend` 指向已启动的 llama-server。
- [返回路径](https://eason20050822.github.io/schemarelay/#/trace/pattern-01/response/strip/2/proxy) 展示代理丢失 `outputSchema` 和 `annotations`。接入任意可信 MCP stdio 程序可用 `--proxy "启动命令" --tool 工具名`，详见 [CLI 与 MCP 接入](https://eason20050822.github.io/schemarelay/#/cli)。
- 双击 [standalone/SchemaRelay.html](standalone/SchemaRelay.html) 可断网切换 840 条路径视图。Windows 也可运行 `.\start_local.ps1`。浏览器只回放档案，本地 CLI 负责执行探针。

## 扫描自己的工具

```sh
schemarelay lint-schema "examples/*.json" --junit-xml .local/lint.xml --github-annotations --report-html .local/lint.html
schemarelay scan-mcp --stdio-cmd "python -m schemarelay.proxy --schema examples/lookup.json" --report-html .local/tools.html
```

两个示例都会报告 `pattern+length`，退出 1。试用 Streamable HTTP 时先运行 `python examples/inventory.py`，在另一个终端执行它打印的 `schemarelay scan-mcp --http-url …`。夹具分两页返回工具列表，用 JSON 完成握手，SSE 传递列表。

- MCP 只做初始化与分页发现，不发送 `tools/call`。仅启动可信 stdio 命令。扫描覆盖输入和输出声明，额外字段策略和可选 outputSchema 缺失按审阅项列出。静态风险不等于已观测到漏放。
- 显式添加 `--backend http://127.0.0.1:实际端口` 才会把入参声明和合成探针发给模型。返回声明只做静态检查。处理失败或无法判定返回 3。报告包含声明与完整回执，发布前检查其中的私有信息。

## Study v2 · 两个遗留问题

v1 有 101 次非法目标被替换为合法输出，另有 1 次截断。常规调用题里修复触发 0 次。为拆开这两件事，我直接测了语法掩码，又换了一组更容易触及边界的任务，加入同样可以重试一次的盲对照。

| 实验 | 观察 |
| --- | --- |
| [前缀可达性](benchmarks/v2_prefix_reachability.json) | 用 build 13731 实际导出的 GBNF 重放，101/101 个替换目标在整串 BPE 和逐字符两条路径都被阻断。120 个合法对照、17 个已知原样漏放均能生成至结束符。结论仅限实测序列。 |
| [高难四臂](benchmarks/v2_hard_repair.json) | 30 题，120 次首答、22 次重试。Prompt / Constrained / Blind / Field 合规分别为 19、19、22、26 题，合规且语义正确分别为 15、15、17、20 题。 |

两组重试命中同样 11 题。字段纠错修通 7 题，其中 5 题参数也对。盲重试修通 3 题，其中 2 题参数也对。按全部题算，字段组多答对 3 题，差值 **+10 个百分点，配对 95% 区间 [−3.3, +23.3]**。尚不能确认字段反馈稳定优于盲重试。对照 [hard-25](https://eason20050822.github.io/schemarelay/#/lab/v2/hard-25) 和 [hard-05](https://eason20050822.github.io/schemarelay/#/lab/v2/hard-05) 可以看到相反结果。

## v1 · 三组实测

| 实验 | 观察 |
| --- | --- |
| 确定性跨层定位 | 60 份契约、240 个不同探针、双方向。480 条已知故障路径，逐层探针定位 480 条，文本差异法 240 条，末端法 120 条。健康与等价改写共 240 条对照，逐层误报 0 条。注入位置与难度固定。 |
| llama.cpp 原生约束 | build 13731 在 240 次调用里生成 18 个违反原契约的完整 JSON，涉及 11 份声明。101 次替换和 1 次截断无法判定内部是否拒绝目标。 |
| 30 题调用修复 | Prompt、约束解码、约束加字段修复分别合规 29、30、30 题，语义均正确 28 题。修复触发 0 次，**未证实纠错收益**。 |

[冻结提交 2688446](https://github.com/eason20050822/schemarelay/tree/v1-relay-freeze) · [预注册协议](docs/PROTOCOL.md) · [架构与源码走读](docs/ARCHITECTURE_AND_WALKTHROUGH.md) · [三天研读](docs/STUDY_PLAN_3DAYS.md) · [三套岗位写法与 25 个追问](docs/INTERVIEW_PLAYBOOK.md)

## 验证已发布的记录

```sh
ruff check
python -m pytest -q
schemarelay bench-layers --check
schemarelay bench-llama --check
schemarelay bench-v2 --check
schemarelay export-demo --check
```

离线检查使用归档原始响应，不启动推理服务。v2 原生测量绑定 Windows x64 与同版 DLL，离线检查可在三平台执行。重新实测和独立输出目录见[复现说明](docs/BENCHMARK_REPORT.md#重新运行)。前端使用 Node.js 24，在 `frontend` 中运行 `npm ci`、`npm run typecheck` 和 `npm run build:offline`。执行 `npm run build` 及 `npx playwright install chromium` 后用 `npm run test:e2e` 同时检验站点与离线版。

## 六个项目

| 项目 | 工程问题 | 核验方式 |
| --- | --- | --- |
| [SchemaRelay](https://github.com/eason20050822/schemarelay) | 跨层工具契约失效 | 成对探针、解码回执、字段与语义分开计分 |
| [CutWitness](https://github.com/eason20050822/cutwitness) | 工具输出压缩丢信息 | 反事实碰撞、同步 ddmin、回归用例 |
| [AgentKernel-OS](https://github.com/eason20050822/agentkernel-os) | 长程智能体中断 | 事件重放、断点恢复与分叉 |
| [DeepResearch-Studio](https://github.com/eason20050822/deepresearch-agent-studio) | 多路研究漏查 | 引文核查与二跳补查 |
| [RepoPilot-Agent](https://github.com/eason20050822/repopilot-coding-agent) | 补丁引入回归 | 差异审查、pytest 与回滚 |
| [DataOps-GuardAgent](https://github.com/eason20050822/dataops-guard-agent) | 多轮问数口径漂移 | 语义纠偏与 SQL 安全护栏 |

[MIT](LICENSE) · 分词器按 [Apache-2.0](LICENSE.tokenizer) 分发。见 [NOTICE](NOTICE)。前端构建含依赖与字体许可。仓库不分发模型权重。
