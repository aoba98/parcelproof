# ParcelProof

**一次退货，到底建了几张单？** · An offline agent evaluation lab for ambiguous tool timeouts.

用户点了一次“确认退货”。服务端已经写入数据库，回执却在途中丢失。Agent 再试一次，拿到了一个有效单号。回复听起来没问题，订单库里却多了一张单。

ParcelProof 把这个故障做成了可重放实验。可以替换意图路由、切换恢复策略、检查工具轨迹，也可以把模拟后端作为 MCP 工具接到外部 Agent。所有订单、业务规则和问法均为虚构，默认模式无需 API、模型或网络。

[离线回放文件](docs/replay.html) · [复现实验](docs/experiments.md) · [工具与评分规则](docs/design.md) · [原始记录](results)

![直接重试产生两张单。稳定标识与回查只产生一张。](docs/replay.png)

## 三分钟复现

在项目根目录运行，使用 Python 3.10 或更新版本。

```bash
python3 -m parcelproof demo lost-reply.0 --strategy blind
python3 -m parcelproof demo lost-reply.0 --strategy verify
python3 -m parcelproof bench --out var/run
python3 -m parcelproof replay var/run --out var/report.html
python3 -m parcelproof serve
```

浏览器打开 [本机实验台](http://127.0.0.1:8073/)。在底部输入“帮我退货”，按确认键，再问“之前的退货单号”。切换到“回执和回查持续失效”检查转人工的边界。网页服务只在本机监听，单进程共享一笔订单，关闭即清空。若只看回放，下载 [HTML](https://github.com/aoba98/parcelproof/raw/refs/heads/main/docs/replay.html) 后用浏览器打开即可。

## 两个需要拆开回答的问题

**同一套规则路由，如何减少重复建单？** 20 个业务设置分别使用三种问法。每次运行新建 SQLite 数据库，最多调用六次工具，最多尝试写入两次。

| 故障恢复策略 | 完整通过 | 重复建单 | 回复对但库错 | 平均工具调用 |
|---|---:|---:|---:|---:|
| 每次重试生成新标识 | 48/60 | 12 | 6 | 2.45 |
| 复用业务操作标识 | 54/60 | 0 | 0 | 2.45 |
| 复用标识并在超时后回查 | 57/60 | 0 | 0 | 2.75 |

稳定标识控制副作用，回查提供可引用的回执。三个未通过用例共享同一种故障，写入成功、回执连续丢失且查询持续返回旧状态。系统选择转人工。即使最终库里只有一张单，任务仍未完整解决。[规则组原始结果](results/rules/summary.json)

**业务通过率能代表语言能力吗？** 业务集里 45/60 是发起退货，12 种独立问法被重复使用。另设 24 条中英文短句，四类意图各六条，只评意图分类。检索路由共用 12 条独立支持示例。

| 路由 | 业务集不同问法 | 平衡问法 | 固定回查策略下完整通过 |
|---|---:|---:|---:|
| [关键词规则](results/rules/summary.json) | 12/12 | 13/24 | 57/60 |
| [Qwen3-0.6B 四选一](results/mlx/summary.json) | 3/12 | 6/24 | 42/60 |
| [Qwen3 隐层近邻检索](results/retrieval/summary.json) | 7/12 | 11/24 | 37/60 |
| [BGE-M3 近邻检索](results/bge/summary.json) | 11/12 | 18/24 | 55/60 |

四选一在这次量化模型、提示和首词元约束下始终选 A。改做检索后，问法分类变好，业务通过数却可能下降。一条“发起退货”的误判会影响多个故障场景。**只比较总分会把路由能力、类别比例和执行可靠性混在一起。** 这些是小规模自建诊断结果，不能据此推断线上效果或模型通用排名。

## 如何阅读代码

| 入口 | 负责的决定 |
|---|---|
| [planner](parcelproof/planner.py) · [retrieval](parcelproof/retrieval.py) · [dense](parcelproof/dense.py) | 选择办理、咨询、查询或其他。可选本地模型在超时后选择下一步。 |
| [agent](parcelproof/agent.py) · [desk](parcelproof/desk.py) | 从工具观察决定下一步，限定写入、重试、确认与转人工。 |
| [store](parcelproof/store.py) | 在真实 SQLite 提交前后注入故障，模拟丢回执与滞后读取。 |
| [cases](parcelproof/cases.py) · [probes](parcelproof/probes.py) | 独立维护预期结果与平衡问法，模型看不到故障脚本或答案。 |
| [bench](parcelproof/bench.py) | 核对意图、回复结果码、数据库变化、回执来源和权限。 |
| [MCP](parcelproof/mcp_server.py) · [测试客户端](scripts/check_mcp.py) | 用 stdio 暴露三个绑定虚构订单的工具，工具参数不接受用户身份或授权位。 |

```bash
python3 -m unittest discover -s tests -v
python3 -m scripts.audit_archive
```

仓库包含 840 条策略运行记录，来自同一批 60 个用例。默认测试不需要模型权重。[实验手册](docs/experiments.md) 给出本地模型、MCP、故障预算与复核命令。

## 设计参考

- [τ²-bench](https://github.com/sierra-research/tau2-bench) 启发了工具环境与任务结果的分离。这里使用自建订单、单用户会话和固定故障脚本，未使用其题库或官方评分。
- [Anthropic 的 Agent 评测实践](https://www.anthropic.com/research/demystifying-evals-for-ai-agents) 讨论了执行轨迹和环境结果的区别。这里保留两套证据，允许不同的正确工具路径。
- [LangGraph](https://github.com/langchain-ai/langgraph) 提供了有状态编排的参考。本项目用 Python 显式控制状态转换，便于逐行调试。
- [MCP Python SDK](https://github.com/modelcontextprotocol/python-sdk) 用于可选的本地工具服务。
