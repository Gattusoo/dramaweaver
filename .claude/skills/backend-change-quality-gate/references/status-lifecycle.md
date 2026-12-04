# 状态机矩阵检查（RC-3）

> 仅在新增/修改 `TaskStatus` / `PlayStatus` / `ProposalStatus` / `MemberStatus` 等枚举时加载。规则正文见 `CLAUDE.md` R5。

## 分类穷尽

新增状态必须在以下分类中各归一类，且只归一类：

- 终止态：`_TERMINAL` / `is_terminal`
- 等待态：`waiting_task`
- 活跃态：`active_task`

等待态不得被当成成功，也不得被当成可重派。

## 生命周期接线

逐项确认：

- [ ] `_finish` / `resume_run`
- [ ] 过期清扫 / 超时回收
- [ ] views / 序列化器输出
- [ ] 前端契约（状态值、文案、可操作按钮）
- [ ] 指标/事件日志（如适用）

## 回归

补一条**枚举矩阵测试**：遍历所有成员，断言分类与生命周期行为；不要只测新增的那一个成员。
