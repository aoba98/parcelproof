# 复现实验

## 先核验不需要下载的部分

```bash
python3 -m unittest discover -s tests -v
python3 -m scripts.audit_archive
python3 -m parcelproof bench --out var/fresh
python3 -m parcelproof replay results/bge --out var/bge.html
python3 -m parcelproof demo stale-read.0 --budget 4
python3 -m parcelproof demo stale-read.0 --budget 6
```

相同陈旧读取，预算为 4 时已经执行过写入、看到了暂时缺失的回执，只能转人工。预算为 6 时有机会用同一业务操作标识重试。请检查 `after` 和 `reply` 的差别。

| 变量 | 固定项 | 观察值 |
|---|---|---|
| 恢复策略 | 同一路由、题卡、权限与预算 | 完整通过、重复记录、错误成功判断、工具次数 |
| 意图路由 | 回查策略、相同 60 个任务 | 任务成功数、不同问法分类正确数 |
| 语言探针 | 24 条额外短句，每类六条 | 混淆矩阵及逐条错误，不触发订单工具 |

每个业务设置有直接问法、英文改写和中文问法。`dev` 与 `variants` 共用业务设置，开发期间查看过结果，均属于诊断集。语言探针也是手写的，支持示例与测试文本无逐字交集，允许语义相近。没有独立线上测试。均值统计的是工具调用，不包含模型推理时间。缓存相同问法的路由决策，模型结果未做独立重复采样。

## 可选本地模型

在隔离环境安装需要的依赖，权重留在仓库外。命令中的路径替换为本机模型位置，代码不会尝试下载或调用付费服务。模型未加载会报错，不回退到规则模式。

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -e '.[dense]'
python -m parcelproof bench --planner bge --model /path/to/bge-m3.gguf --out var/bge
python -m parcelproof serve --planner bge --model /path/to/bge-m3.gguf
```

BGE 使用本地 [BGE-M3](https://huggingface.co/BAAI/bge-m3) 的 [GGUF 分发版](https://ollama.com/library/bge-m3)，由 llama-cpp-python 0.3.16 加载。计算归一化向量与 12 个支持样本的内积，取最近句子的类别。没有训练分类头或设置信心阈值。

以下 MLX 命令在 Apple Silicon 上验证。

```bash
python -m pip install -e '.[local]'
python -m parcelproof bench --planner mlx --model /path/to/qwen-mlx --out var/choice
python -m parcelproof bench --planner retrieval --model /path/to/qwen-mlx --out var/nearest
python -m parcelproof demo lost-reply.0 --strategy advised --planner mlx --model /path/to/qwen-mlx
```

[Qwen3-0.6B-4bit](https://huggingface.co/mlx-community/Qwen3-0.6B-4bit) 使用 MLX 0.33.0、mlx-lm 0.32.2、Transformers 5.27.1。`mlx` 模式只比较非思考模板后 A/B/C/D 的下一个词元分数，归一化分数不能当作校准置信度。`retrieval` 对同一模型最后隐层按输入词元取均值，归一化后检索与 BGE 相同的支持样本。两种模式可用 `advised`，让模型从回查、同键重试和停止中选一步。普通 `verify` 将恢复交给固定策略。完整决策和提示收录在各自的 `summary.json` 中。

在这个版本里，BGE 的 `policy.2` 与 `late-policy.2` 都把只咨询的用户识别成办理。服务端依然要求确认与资格检查。不可将 55/60 解读为语言分类准确率。LLM 与检索改动都在开发中观察过，保留了表现较差的版本供对照。

归档环境为 Python 3.12、macOS arm64。权重文件 SHA-256 可用于复查版本。不同量化、模板和后端可能改变边界样本的选择。

- BGE GGUF · `daec91ffb5dd0c27411bd71f29932917c49cf529a641d0168496c3a501e3062c`
- Qwen MLX safetensors · `392e8d466d56100ada00eb82031fb854297fc9e389b7d303eba3af114e87bce2`

## MCP 工具联调

```bash
python -m pip install -e '.[mcp]'
python scripts/check_mcp.py
python -m parcelproof.mcp_server --case lost-reply.0
```

最后一条命令启动 stdio 进程，等待 MCP 客户端输入。测试脚本会自行启动两次服务并完成握手、工具发现与调用，已用 Python SDK 1.30.0 验证。接到本地客户端时使用虚拟环境中 Python 的绝对路径和参数 `["-m","parcelproof.mcp_server","--case","lost-reply.0"]`。省略 `--case` 使用未确认场景。测试顺序是读取订单、查找已有申请、尝试创建、在超时后查回单号。

MCP 演示与内置运行器共用模拟商户，但各自新建数据库。归档分数来自进程内调用，未测外部客户端的推理准确率。
