# Tasks

## 1. Serializer

- [ ] 1.1 `PlaySerializer` 增加 `regenerate_outline`（write_only、required=False、default=False），不入库
- [ ] 1.2 在 validate 中校验：`regenerate_outline=true` 时必须同时提交 `synopsis` 变更

## 2. ViewSet

- [ ] 2.1 `PlayViewSet.perform_update`：检测 `regenerate_outline=true` 且 synopsis 变化时，保存后转换状态机并派发 `generate_outline`；旧大纲资产标记 SUPERSEDED
- [ ] 2.2 DRAFT 状态忽略 `regenerate_outline`；在途 OUTLINE 任务返回 409
- [ ] 2.3 `total_episodes` 减少时事务内级联删除超集分集（Episode → Scene → Shot → Asset）；在途任务冲突返回 409 并列出冲突集数
- [ ] 2.4 确认标题/类型/配方等修改无任何隐式生成副作用（保持现状，补回归测试）

## 3. 测试

- [ ] 3.1 修改简介不传 regenerate_outline：大纲不变、无任务派发
- [ ] 3.2 修改简介 + regenerate_outline=true：任务派发、旧大纲 SUPERSEDED
- [ ] 3.3 在途 OUTLINE 任务时重复请求：409 且不重复派发
- [ ] 3.4 DRAFT 传 regenerate_outline：忽略且仅保存字段
- [ ] 3.5 total_episodes 12→10：第 11、12 集级联删除；有在途任务时 409 数据不变
- [ ] 3.6 total_episodes 增加：不自动建分集（现状保持）

## 4. 文档

- [ ] 4.1 `docs/API.md` 更新 PATCH /plays/{id}/：新增 `regenerate_outline` 说明、集数收缩语义、409 错误码
