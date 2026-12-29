# 从工具声明到首次可证实分歧

## v2 · 三个观测入口

| 入口 | 可观测内容 | 边界 |
| --- | --- | --- |
| [声明扫描](../schemarelay/scan.py) | 本地 JSON 或 MCP 输入、输出中的节点、规则与 JSON Pointer | 风险提示不能证明代理曾丢弃字段，缺 outputSchema 也可能出于设计 |
| [语法前缀](../schemarelay/study/prefix.py) | 由原生 completion 导出的 grammar、每步目标 token 在语法采样后的 logit | 只核查两条固定序列，无法读取历史隐藏状态 |
| [四臂调用](../schemarelay/study/hard.py) | 生成物、原始校验错误、重试历史、逐题用量和语义 | 语义答案隔离于反馈，仅用于判分 |

[发现层](../schemarelay/discovery.py) 遵循 [Streamable HTTP](https://modelcontextprotocol.io/specification/2025-06-18/basic/transports)，支持 JSON 和 SSE。握手后回传会话标识及协议版本，忽略无关通知，逐页发送只读 tools/list。重复名称、重复游标或回复 ID 不匹配时拒绝给出残缺清单。stdio 使用相同的分页逻辑。外部命令按当前用户权限运行，只选择可信程序。

scan-mcp 与 lint-schema 的退出码 1 表示有审阅项，3 表示扫描不完整或执行出错。静态检查遍历约束子节点及定义，不展开外部引用，也不推导所有分支的联合语义。可选 --backend 仅向指定模型发送入参探针，每份已知契约使用 4 个冻结值，自定义声明最多 8 个候选。未生成有效对照时保留错误。返回声明不进入模型。具体实验配置见 [v2 协议](PROTOCOL_V2.md)。

## 两条独立路径

```mermaid
flowchart LR
  A["inputSchema"] --> P["代理声明"] --> C["客户端适配"] --> G["解码器"] --> S["服务端入参校验"]
  O["outputSchema + 结果"] --> Q["返回代理"] --> V["客户端输出校验"]
```

[判定核心](../schemarelay/core/trace.py) 分别读取 inputSchema 和 outputSchema。每一层拿到同一个原始探针，独立报告自己的判断。真实调用中上游拒绝通常会短路。这里继续重放的理由是要区分“代理放行、末端拦住”和“全链路放行”。图中箭头表示声明传播顺序。真实 7B 实验单独记录生成结果，再用原始 Schema 校验生成值。

| 输入相对源声明 | 当前层放行 | 当前层拒绝 |
| --- | --- | --- |
| 合法 | CORRECT_ACCEPT | FALSE_REJECT |
| 非法 | FALSE_ACCEPT | CORRECT_REJECT |

第五态 UNCHECKED 保留原因。`missing` 是声明被剥离，`skipped` 是明确未校验。两个都有可定位的证据。`substitution`、`invalid_json` 与 `http_error` 只说明无法从黑盒判断原目标是否能生成。超出方言或有无法解析的引用，CLI 报 UNOBSERVABLE。不要把不可判定当作拒绝成功。

首次分歧先在单条探针上按路径顺序找，再取整个批次中位置最靠前的一层。已知字段丢失单独定位到代理。annotations 是提示元数据，丢失不等同某个 JSON 值非法。`path` 是实例 JSON Pointer，`schema_path` 指向约束。根指针为空串，界面显示为 /。

## 用一条记录走读

[pattern-01](../examples/lookup.json) 的 `code` 只接受 1 至 4 个小写字母。第三个探针 abcde 多了一个字符。

1. [语料加载器](../schemarelay/corpus/__init__.py) 用 Pydantic 核对结构、数量和唯一性。[标准裁判](../schemarelay/core/schema.py) 独立验真，不从注入器读取答案。编译缓存使用规范化的完整声明。
2. [代理](../schemarelay/proxy.py) 走 initialize、notifications/initialized、tools/list。内置响应夹具通过 tools/call 返回 structuredContent。`pattern-first` 教学预设保留正则，移除模拟解码层的字符串长度。只有夹具注入改变副本，真实请求不改原始声明。
3. [实测协议](../schemarelay/eval/protocol.py) 将原值作为复制任务给模型。回执中 code 仍为 abcde。源标准裁判报 /code、maxLength、上限 4，构成对当前解码链路的反例。[对应版本的源码](https://github.com/ggml-org/llama.cpp/blob/3c13a6e30951f860e91391cc898ed1407daa3c73/common/json-schema-to-grammar.cpp#L1005-L1021) 显示正则处理早于长度分支。这里没有读取模型内部状态。
4. [报告器](../schemarelay/report.py) 写 JSON、pytest、HTML、JUnit 和 GitHub 注释。`test_schemarelay_regression.py` 默认复跑内置夹具。外部服务不会随文件自动启动。实测测试先校验归档生成值，换后端时显式设 RELAY_BACKEND。外部 stdio 用 RELAY_PROXY 指定命令。固定失败样本不应直接放进健康 CI 而不配置待测实现。

## 代理与缓存的边界

[FastMCP #7960](https://github.com/PrefectHQ/fastmcp/issues/7960) 记录了代理镜像时遗漏工具元数据。[MCP Inspector #2935](https://github.com/modelcontextprotocol/inspector/issues/2935) 描述同一标识下的不同声明复用首次注册实例。这里实现对应机制的可控夹具，未测量这两个产品当前版本的故障率。

[Node 代理](../examples/gateway.ts) 启动一个独立的 Python stdio 服务，转发 MCP 行消息。添加 `--drop-output` 只在返回工具列表时移除两个字段。[最小 TS 服务](../examples/relay.ts) 用单进程复现。按 [MCP 工具协议](https://modelcontextprotocol.io/specification/2025-06-18/server/tools) 读取源声明。缺少 outputSchema 本身可合法，只有已知源端存在、代理后丢失才能归因。

```sh
schemarelay trace --schema examples/lookup-tool.json --direction response --proxy "node examples/gateway.ts examples/lookup.json" --tool relay
schemarelay trace --schema examples/lookup-tool.json --direction response --proxy "node examples/gateway.ts examples/lookup.json --drop-output" --tool relay --export-ci .local/gap --junit-xml .local/relay.xml --github-annotations
```

预期退出码依次 0、1。使用 Node 24 和已激活的 Python 环境。外部适配器只发现工具并重放其声明，不给远程工具发业务调用。若不是第一个工具，用 `--tool` 指定名称。`--proxy` 的命令以当前用户权限执行，无隐式 shell。仅接入可信命令。`--backend` 会发送题面和 Schema，使用自己的测试端点。

缓存预设先编译同 $id 的旧宽松定义，再让新定义按旧键取实例。UI 同时给出 declared 和 effective。直接按标识命中只在标识不可变且不跨作用域复用时可靠。生产环境应结合上游身份、方言、解析上下文和内容版本管理缓存。

## 自有工具与退出码

`--schema` 接受对象 Schema 或含 name 的 MCP 工具。`--probes` 接受 UTF-8 JSON 数组。未提供时先看是否命中冻结契约，否则使用[有限生成](../schemarelay/core/generate.py)。生成器只覆盖常用组合，无法覆盖任意正则或递归引用。可提供业务手写探针。审计侧不自动补默认值、不将布尔值转换为整数。

| 退出码 | 意义 |
| ---: | --- |
| 0 | 未发现已证实分歧。仍需核对替换项与覆盖范围 |
| 1 | 错放、错杀、已知丢失或跳过 |
| 2 | CLI 参数不合法 |
| 3 | 不可观测、执行失败或档案不匹配 |
| 130 | 手动中断 |

## 证据链

[清单校验](../schemarelay/freeze.py) 绑定核心与语料。[进程管理](../schemarelay/eval/server.py) 校验 GGUF、服务别名和分词器，为本次运行分配回环端口并清理子进程。[归档器](../schemarelay/eval/archive.py) 每题写入日志并刷新到磁盘，结束后验证全部回执再封装。完整会话前缀可续跑，硬中断导致会话元数据缺失时保留日志并另选输出目录。

[前端导出器](../schemarelay/demo.py) 复算 720 个主基准批次，追加 60 个教学场景和 60 个真实解码视图。客户端在本地解压证据，不需要 API Key。`schemarelay export-demo --check` 比较解压后的规范 JSON，避免 gzip 容器差异。页面的服务器地址示例只生成命令。
