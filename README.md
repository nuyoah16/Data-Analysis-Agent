# OpenClaw Agentic Data Analyst

基于 OpenClaw 的多 Agent 数据分析工作流 Demo，目标是将可标准化的数据分析 SOP 交给 AI 执行，完成从自然语言需求到结构化报告的可追溯分析闭环。

## 目标能力

1. 构建主 Agent 调度与 Sub-agents 协同的分层编排架构，支持需求拆解、动态路由与多任务协同执行。
2. 将实验评估、异动归因等分析 SOP 封装为可复用 Skills，为各 Sub-agent 创建独立、可复制的沙箱工作区。
3. 通过中间产物共享、主 Agent 审阅和分支复查实现迭代分析，自动生成结构化报告。

## 当前基线

当前已具备：

- OpenClaw 工作区与飞书交互原型。
- 通用数据分析 Skill、SQL 查询脚本和数据质检清单。
- 单 Agent 数据库查询、描述性分析与结构化报告生成样例。

当前尚未完成：

- 专业 Sub-agents 配置与真实任务编排。
- 任务级沙箱工作区及结构化产物协议。
- 主 Agent 审阅、驳回、分支重试和进度同步机制。
- 面向实验评估和异动归因的专项 Skills 与端到端测试。

## 设计文档

- [系统架构](docs/architecture.md)
- [实施路线图](docs/roadmap.md)

## 本地开发

```bash
cp .env.example .env
./skills/data-analyst/scripts/data-init.sh
python3 -m unittest discover -s tests -v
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

## 仓库边界

本仓库只跟踪可复用的 Agent 配置、Skills、脚本、文档和脱敏示例。OpenClaw 运行状态、个人上下文、密钥、本地数据和每次分析的运行产物不进入版本库。
