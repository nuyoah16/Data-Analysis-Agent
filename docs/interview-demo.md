# 面试现场演示

该演示用于展示从飞书自然语言需求到结构化报告的多 Agent 执行链路。
数据全部为本地 mock SQLite 数据，不连接真实业务数仓。

## 推荐演示：实验增量评估

在飞书中向 Bot 发送：

```text
运行实验评估演示
```

系统会按顺序执行：

1. Planner 创建analysis run、指标口径和任务依赖。
2. SQL Agent 生成80行用户级mock数据，通过只读SQL Guard查询
   `experiment_events`。
3. Analyst 执行字段、缺失值和重复行质检，再使用两比例 Z 检验评估
   `algorithm` 相较 `fixed_task` 的转化增量。
4. Reporter 只读取已登记并通过审阅的证据，生成结构化报告。
5. Main 向飞书返回中文结论、run id 和四个已完成阶段。

预期结果：

- `fixed_task`：4/40，转化率10%。
- `algorithm`：16/40，转化率40%。
- 绝对增量30个百分点，相对增量300%。
- 双侧p值约0.00195，95%置信区间约为[0.1197, 0.4803]。

## 备用演示：异动归因

在飞书中发送：

```text
运行异动归因演示
```

该场景使用8行mock聚合数据，分析`revenue`从210下降到160的维度贡献。
预期定位到`north / organic`下降30，贡献全部降幅的60%。

## 现场讲解要点

- `sessions_spawn` 是 OpenClaw 提供的原生子会话调度工具；项目负责角色、
  Skill、权限和执行契约。
- 四个 Sub-agent 不是分别回答一段话，而是在 Docker 沙箱中运行各自阶段的
  确定性程序。
- Agent之间通过`run/task/attempt`文件交接，Main审阅文件和哈希，不直接
  相信Sub-agent的聊天摘要。
- 现场应主动声明mock数据，不要将演示结论描述成真实业务效果。

## 演示前检查

```bash
colima status
docker image inspect data-analysis-agent-sandbox:bookworm
.venv/bin/python -m unittest tests.test_live_demo_stage -v
```

飞书展示需要当前OpenClaw LaunchAgent使用项目专用配置。切换前备份原服务
配置，演示结束后可恢复。
