# 字段 / 开关 / 错误码接线（RC-1）

> 仅在新增字段、`ENABLE_*` 开关或错误码时加载。规则正文见 `CLAUDE.md` R6。

## 七处接线

对每个新增字段/开关/错误码逐项确认：

- [ ] settings / 模型 / 迁移
- [ ] 序列化器（读 + 写）
- [ ] 运行时消费方
- [ ] API 文档（`docs/API.md`）
- [ ] 前端契约
- [ ] 端到端测试：从 API 入口提交，运行时能读到
- [ ] 激活测试：开关开 → 副作用确实发生；开关关 → 零行为变化

## 命名与一致性

- [ ] flag 名与 settings 定义逐字一致；禁止 `SMART_CACHE_ENABLED` vs `ENABLE_SMART_CACHE` 这类漂移。
- [ ] 错误码在渲染器 / 信封 / 文档 / 测试四处一致（如 402→4001、4029）。
- [ ] 不用 `getattr(settings, "X", False)` 掩盖未定义开关；`quality_gate.py` 的 FLAG-* 必须 0 error。
