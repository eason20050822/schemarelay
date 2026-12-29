# SchemaRelay

[在线诊断台](https://eason20050822.github.io/schemarelay/) · [下载离线 HTML](https://github.com/eason20050822/schemarelay/raw/refs/heads/main/standalone/SchemaRelay.html) · [实验报告](docs/BENCHMARK_REPORT.md) · [CI](https://github.com/eason20050822/schemarelay/actions/workflows/deploy-pages.yml)

`{"code":"abcde"}` 通过了本机 llama.cpp 的约束解码，随即被 Draft 2020-12 拒绝。原始声明里同时有 `pattern: ^[a-z]+$` 和 `maxLength: 4`。这次丢掉的是长度上限。

SchemaRelay 用成对的合法值与非法值追踪工具契约。入参追到解码和服务端，返回值追到客户端。每个分歧都带字段路径、探针、各层判断和可放进 CI 的 pytest 用例。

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

## 三组实测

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
schemarelay export-demo --check
```

离线检查使用归档原始响应，不启动推理服务。重新实测和独立输出目录见[复现说明](docs/BENCHMARK_REPORT.md#重新运行)。前端使用 Node.js 24，在 `frontend` 中运行 `npm ci`、`npm run typecheck`、`npm run build` 和 `npm run build:offline`。执行 `npx playwright install chromium` 后用 `npm run test:e2e` 同时检验站点与离线版。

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
