# 三天研读 · 一条声明的完整生命周期

在根目录用独立 Python 3.10+ 环境安装 `python -m pip install -e ".[dev]"`。跨进程代理另需 Node 24。以下四个实验无需模型权重。

## 第一天 · 读懂裁判与证词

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
