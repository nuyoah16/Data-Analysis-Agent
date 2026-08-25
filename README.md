# OpenClaw Agentic Data Analyst

基于 OpenClaw 的多 Agent 数据分析工作流 Demo，目标是将可标准化的数据分析 SOP 交给 AI 执行，完成从自然语言需求到结构化报告的可追溯分析闭环。

## 目标能力

1. 构建主 Agent 调度与 Sub-agents 协同的分层编排架构，支持需求拆解、动态路由与多任务协同执行。
2. 将实验评估、异动归因等分析 SOP 封装为可复用 Skills，为各 Sub-agent 创建独立、可复制的沙箱工作区。
3. 通过中间产物共享、主 Agent 审阅和分支复查实现迭代分析，自动生成结构化报告。

## 当前能力

当前已具备：

- 只读 SQL 安全校验、超时与返回行数限制。
- 可追溯的 run/task/attempt 产物协议与状态机。
- 需求规划、SQL 取数、数据质检、实验评估、异动归因和报告生成等专项 Skills。
- 可复现的实验检验、CSV 质量检查和加和指标维度贡献拆解脚本。
- Main 审阅、产物完整性校验、分支复查与结构化报告生成。
- Main、Planner、SQL、Analyst、Reporter 五角色 OpenClaw 配置、Skills 隔离与最小工具权限。
- Main 对 Planner、SQL、Analyst、Reporter 的真实会话调度、四路并行执行与完成回传。
- 无网络 Docker 沙箱、项目只读挂载、运行产物可写挂载与角色工具隔离。
- 实验增量与两层维度异动归因端到端回归案例。
- 飞书单用户白名单、群聊禁用与真实出站进度通知。
- 从自然语言演示请求到 Planner、SQL、Analyst、Reporter 串行执行和飞书结果返回的 mock 展示链路。

## 设计文档

- [系统架构](docs/architecture.md)
- [实施路线图](docs/roadmap.md)
- [OpenClaw 多 Agent 运行时](docs/openclaw-runtime.md)
- [审阅与分支复查](docs/review-and-retry.md)
- [飞书进度与入口权限](docs/feishu-progress.md)
- [面试现场演示](docs/interview-demo.md)
- [验收结果](docs/acceptance.md)

## 本地开发

```bash
cp .env.example .env
./skills/data-analyst/scripts/data-init.sh
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements-dev.txt
.venv/bin/python -m unittest discover -s tests -v
```

`query.sh` 只执行通过本地安全校验的只读 SQL，同时要求数据库账号在数据库侧具有只读权限。

### 创建可追溯分析任务

```bash
python3 data-analysis/scripts/run_manager.py init \
  --source cli \
  --request "评估算法组相较固定任务组是否存在增量"

python3 data-analysis/scripts/run_manager.py create-attempt \
  --run-id <run-id> \
  --task-id experiment-analysis \
  --agent analyst \
  --reason "Initial experiment analysis"
```

运行产物写入`data-analysis/runs/<run-id>/`，该目录不进入Git；产物结构由[data-analysis/contracts](data-analysis/contracts/README.md)定义。

### 生成多 Agent 运行配置

```bash
python3 scripts/provision_openclaw.py \
  --state-dir /path/to/openclaw-state \
  --copy-auth \
  --auth-profile openai-codex:default \
  --model-transport openai-codex/gpt-5.4=sse \
  --validate
```

该命令为 Main、Planner、SQL、Analyst 和 Reporter 生成独立工作区，按角色分配 Skills 与工具权限，并输出一份不含仓库密钥的 OpenClaw 运行配置。

### 运行端到端案例

```bash
python3 examples/run_demo.py --scenario experiment
python3 examples/run_demo.py --scenario anomaly
```

两个案例分别验证实验增量评估和两层维度异动归因，产物包含 SQL、数据、质检、分析、审阅、报告、进度与运行指标。

## 仓库边界

本仓库只跟踪可复用的 Agent 配置、Skills、脚本、文档和脱敏示例。OpenClaw 运行状态、个人上下文、密钥、本地数据和每次分析的运行产物不进入版本库。
