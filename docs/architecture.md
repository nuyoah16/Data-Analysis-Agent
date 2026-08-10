# 系统架构

## 设计原则

- **Skill 定义 SOP**：说明一类分析任务何时触发、需要哪些输入、如何执行和应当产出什么。
- **Agent 承担角色**：每个 Agent 只获得完成其职责所需的 Skills、工具和数据权限。
- **产物驱动协作**：Agent 之间通过结构化文件传递证据，不依赖不可追溯的自然语言摘要。
- **不覆盖原结果**：复查和重试创建新的 attempt，旧版 SQL、数据和结论始终保留。
- **简单任务不过度编排**：可直接完成的需求由主 Agent 处理，只有复杂需求才启动 Sub-agents。

## Agent 角色

| Agent | 职责 | 核心产物 |
| --- | --- | --- |
| Main | 理解用户需求、判断复杂度、调度任务、审阅结果和对外同步 | `request.json`, `review.json`, 最终回复 |
| Planner | 将宏观问题拆成指标、口径、维度、假设和执行步骤 | `plan.json` |
| SQL | 读取表结构、生成只读 SQL、执行查询并记录数据血缘 | `query.sql`, `query-result.*`, `query-manifest.json` |
| Analyst | 数据质检、统计分析、稳健性验证和业务解读 | `quality.json`, `analysis.json`, 图表 |
| Reporter | 使用已验证的数据和结论生成报告初稿 | `report.md` |

Reporter 只负责生成初稿，Main 负责最终审阅和对用户输出，从而避免“报告 Sub-agent”与“主 Agent 汇总”的职责冲突。

## 任务流程

```text
用户需求
  -> Main 复杂度判断
     -> 简单需求：Main 直接调用 Skill 完成
     -> 复杂需求：Planner 生成分析计划
        -> SQL 获取数据
        -> Analyst 质检、分析和归因
        -> Reporter 生成报告初稿
        -> Main 审阅
           -> 通过：输出报告
           -> 驳回：创建新 attempt 并指定相应 Sub-agent 复查
```

上述流程不是全部并行：SQL、分析和报告之间存在先后依赖。只有独立的分析维度、数据源或假设验证任务适合并行。
`route.json` 将任务依赖转换为受并发上限约束的执行波次，在调用 Sub-agent 前拒绝循环依赖、未知任务和越权角色。

## 运行产物

```text
data-analysis/runs/<run-id>/
  request.json
  manifest.json
  plan.json
  tasks/
    <task-id>/
      attempts/
        001/
          query.sql
          query-manifest.json
          data/
          quality.json
          analysis.json
          report.md
        002/
          review-input.json
          ...
  final/
    report.md
    review.json
```

`manifest.json` 记录任务状态、所属 Agent、产物路径、上游依赖、开始时间、结束时间和错误信息。

## 沙箱与工作区

沙箱解决执行权限和文件可见性问题，工作区解决任务产物管理问题：

- 每个 Sub-agent 在独立沙箱中运行，只获得所需工具和目录权限。
- 每个任务 attempt 使用独立工作区，禁止覆盖已完成的产物。
- 跨 Agent 共享通过明确的产物路径和 manifest 完成，不直接共享完整对话上下文。

## 权限边界

- Main 可调度和读取已登记产物，不直接执行任意 SQL。
- SQL Agent 使用数据库只读凭证，查询工具在执行前校验 SQL 类型、表范围和资源限制。
- Analyst 只读取查询产物，不持有数据库凭证。
- Reporter 只读取通过质检的结构化证据，不使用原始数据进行自由推断。
