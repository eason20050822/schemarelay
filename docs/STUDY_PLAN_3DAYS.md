# 三天研读 · 一条声明的完整生命周期

在根目录用独立 Python 3.10+ 环境安装 `python -m pip install -e ".[dev]"`。跨进程代理另需 Node 24。下面的实验都可直接用归档完成，无需模型权重。

## 第一天 · 读懂裁判与证词

先执行 `schemarelay lint-schema "examples/*.json" --report-html .local/lint.html`。找到 pattern+length 的 JSON Pointer。静态扫描只说明声明值得复核，随后用探针找出真正发生分歧的层。

读 [schema.py](../schemarelay/core/schema.py) 中的 issues 和 [trace.py](../schemarelay/core/trace.py) 中的 build、trace。先自己填写两种真值乘两种决策的四格表，再给“无校验器”单独留一格。

### 实验 1　只换解码策略

```sh
schemarelay trace --schema examples/lookup.json --direction request --proxy healthy --report-html .local/ok.html
schemarelay trace --schema examples/lookup.json --direction request --proxy pattern-first --report-html .local/fail.html
```

预期 0、1。比较 abcd、abcde 和 Ab。只有长度超限且正则仍成立的探针会触发该故障。把最后一层的 CORRECT_REJECT 与第四层的 FALSE_ACCEPT 同时标出。

### 实验 2　让文本差异与行为差异互相分离

```sh
schemarelay trace --schema examples/lookup.json --direction response --proxy equivalent
schemarelay trace --schema examples/lookup.json --direction response --proxy stale
```

预期 0、1。等价组修改了标题。缓存组公开声明没变，生效定义只要求对象。记录哪个探针最早能证明缓存串用。

## 第二天 · 接入进程与 CI

在一个终端启动 `python examples/inventory.py`，另一个终端执行它打印的命令。检查返回的 lookup、batch 以及对应的输入和输出声明。对照 [discovery.py](../schemarelay/discovery.py)，记下初始化后的会话头、第二页游标和 SSE 事件。检查 [HTTP 夹具测试](../tests/test_scan.py) 记录的四条消息。结束后用 Ctrl+C 停止夹具。

读 [proxy.py](../schemarelay/proxy.py) 中的 discover、stdio_tool 和 [report.py](../schemarelay/report.py) 中的 pytest_source。辨认工具发现与工具执行的边界。

### 实验 3　让失败用例变绿

```powershell
schemarelay trace --schema examples/lookup-tool.json --direction response --proxy "node examples/gateway.ts examples/lookup.json --drop-output" --export-ci .local/proxy --junit-xml .local/proxy.xml
python -m pytest -q .local/proxy
$env:RELAY_PROXY = "node examples/gateway.ts examples/lookup.json"
python -m pytest -q .local/proxy
Remove-Item -LiteralPath Env:RELAY_PROXY
```

在新的 PowerShell 会话运行。审计退出 1，第一次 pytest 失败。去掉代理的剥离开关后重新发现声明，测试通过。应能解释为什么缺声明不能打成一次合法放行。

## 第三天 · 验证模型结果

读 [protocol.py](../schemarelay/eval/protocol.py) 中的 behavior、semantic 和 [stats.py](../schemarelay/eval/stats.py) 中的 bootstrap、repair_stats。

### 实验 4　从原始记录复算

```sh
schemarelay bench-layers --check
schemarelay bench-llama --check
schemarelay export-demo --check
python -c "import json,pathlib,collections;rows=json.loads(pathlib.Path('benchmarks/real_llama_matrix.json').read_text(encoding='utf8'))['rows'];print(collections.Counter(r['reason'] for r in rows))"
```

应得到 120 次合法复现、101 次替换、17 次非法复现、1 次其他非法值、1 次无效 JSON。打开[实验室](https://eason20050822.github.io/schemarelay/#/lab)，筛选语义错误，比较 call-13 和 call-16。最后独立写出修复组的触发条件，解释为什么当前样本无法估计字段纠错的条件成功率。

### 实验 5　把一个替换拆到候选 token

执行 `schemarelay bench-v2 --check`。在 [length-01 P4](https://eason20050822.github.io/schemarelay/#/matrix/v2/length-01/3) 切换逐字符和整串 BPE，记录候选 #68 和 #450 对应的文本。对照 [native.py](../schemarelay/study/native.py) 的 path_mask，找出哪一步只检查候选、哪一步才推进语法状态。再检查 [prefix.py](../schemarelay/study/prefix.py) 如何处理缺少语法、合法对照失败和两条路径分歧。

应能解释 101 个实测序列全部被阻断，为什么仍然不能把所有 JSON 等价写法判为不可达。另查 nested-09 的终止原因，防止把 102 个未判定都写进 101 个替换的分母。

### 实验 6　核算字段反馈带来的变化

先读 [四臂协议](PROTOCOL_V2.md) 再看 [hard-25](https://eason20050822.github.io/schemarelay/#/lab/v2/hard-25)、[hard-05](https://eason20050822.github.io/schemarelay/#/lab/v2/hard-05) 和 [hard-30](https://eason20050822.github.io/schemarelay/#/lab/v2/hard-30)。只看重试的最后一条 user 消息，核对盲臂未得到字段信息，字段臂没有收到评分目标。

在 [hard.py](../schemarelay/study/hard.py) 的 summarize 中核对分母。重试后修通看 7/11，重试后联合成功看 5/11，最终整组看 20/30，每个联合成功的用量为 8,258 ÷ 20。对照盲重试的 17/30，找出四胜一负的题号。用配对区间解释为何不能只看 10 个百分点的点估计。
