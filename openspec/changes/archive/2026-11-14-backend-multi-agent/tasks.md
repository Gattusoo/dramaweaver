# Tasks

> 对应主升级计划 `2026-11-11-agent-maturity-upgrade` Phase 2.1。前端协作可视化（原 2.1.10）在 `shortplayweb/openspec` 的 `frontend-assistant-p1-p2-consumption`，不在本变更内。

## 1. 数据模型与种子

- [x] 1.1 新增 `AgentRole` 模型（name/display_name/description/system_prompt/tools/model_config/is_active）并生成迁移
- [x] 1.2 数据迁移预置 writer / critic / director / coordinator 四个角色
- [x] 1.3 新增 `AgentCommunication` 模型（session/task_record/sender/recipient/kind/content/cost）并生成迁移

## 2. 多 Agent 运行时

- [x] 2.1 实现 `Agent`：按角色系统提示与工具白名单执行有界工具循环，结果与用量返回给协调者
- [x] 2.2 实现通信协议写入与 `agent_communication` 事件推送（TASK/RESULT/FEEDBACK/COORDINATION）
- [x] 2.3 实现 `CoordinatorAgent.coordinate()`：分解 → 编剧 → 审稿 → 导演整合
- [x] 2.4 实现 `CriticAgent` 评审：四维度打分 + 改进建议，解析失败时降级为无分数
- [x] 2.5 实现竞争模式：多风格候选 → 审稿逐份打分 → 择优，全部候选落库
- [x] 2.6 多 Agent 成本上限：会话 `max_cost` 与 `max_collab_cost` 双约束，超限提前终止
- [x] 2.7 角色缺失/停用与 LLM 失败的降级路径（不整轮失败）

## 3. API 与循环集成

- [x] 3.1 新增 `POST /api/assistant/sessions/{id}/collaborate/`（写权限、并发轮次、限流、预算校验，异步派发）
- [x] 3.2 runner 集成：显式 `mode=collaborate` 直接走多 Agent；自动模式按复杂度阈值与开关启用
- [x] 3.3 多 Agent 最终文本落为 assistant 消息、同步会话树并推送 `message` / `collaboration` 事件

## 4. 验证

- [x] 4.1 单元测试：角色预设、通信落库、协作编排、审稿降级、竞争择优、成本上限
- [x] 4.2 集成测试：collaborate API 202/权限/限流，runner 自动与显式两条路径
- [x] 4.3 回归：全量后端测试通过；`openspec validate` 通过
