# Tasks

## 1. 模型与迁移

- [x] 1.1 全仓清点 `UserRole.` / `_role(` / `role=` 引用点（含 `get_accessible_play_ids` 全部消费方），输出改动清单到变更目录 `design-refs.md`
  - 验证：清单覆盖 production 代码全部命中（grep 复核零遗漏，测试文件单列）
- [x] 1.2 `PlayMember`（play/user/role/status/invited_at/accepted_at + UNIQUE(play,user)）与 `PlayInvitation`（7 天过期）建模，迁移 000X_001
  - 验证：`manage.py makemigrations --check` 干净；建表成功（creation.0011_play_membership）
- [x] 1.3 `AuditLog`（actor/action/target/play/detail/created_at）建模并入 000X_001
  - 验证：同上（同 0011）
- [x] 1.4 `CustomUser.is_platform_admin` 布尔标记 + 数据迁移：`role==ADMIN` → 标记置真（迁移窗口：先回填，代码后停读）
  - 验证：迁移后 admin 账户标记为真（system.0002 回填；真实库 1 个 legacy admin 已置真）
- [x] 1.5 数据迁移 000X_002：`created_by` → owner 行；`authorized_users` 每人 → active editor 行（幂等 get_or_create）
  - 验证：迁移后每剧 owner 行数 = 1 且与 created_by 一致（真实库 1/1）；authorized_users 用户全部有 editor 行
- [x] 1.6 迁移 000X_003 删 `authorized_users` 列
  - 验证：删列成功；1.5 断言在删列前运行通过（creation.0013）

## 2. 判定核心重写

- [x] 2.1 `can_view_play/can_write_play/can_manage_play` 改查 PlayMember：view=active 成员、write=owner/editor、manage=owner；删除全局角色 AND 条件与全部 ADMIN 放行分支
  - 验证：`test_membership.PermissionMatrixTests` + `test_rbac`（owner 三层全过；editor 过 view/write 拒 manage；viewer 过 view 拒 write；非成员全拒；platform admin 业务接口全拒）
- [x] 2.2 `get_accessible_play_ids` 删 admin 全量分支，改"active 成员的剧"；`AssetLibraryPermission` 删 admin 放行
  - 验证：非成员查不到他人剧列表；admin 业务列表为空（`test_membership_static` + `test_rbac.PlatformAdminScopeTests`）
- [x] 2.3 assistant / pipeline / media 越权检查等 `get_accessible_play_ids` 消费方按新语义回归
  - 验证：test_assistant / test_multi_agent / pipeline / production 分批全绿（见 7.2 批次记录）

## 3. 审核通道（admin 放行替换）

- [x] 3.1 `GET /api/admin/plays/{id}/review/`：只读剧快照（结构 + 资产索引，不含下载内容），`is_platform_admin` 判定，**每次调用写 AuditLog**
  - 验证：admin 调用 200 且 AuditLog 落行；普通用户 403；admin 经业务接口读该剧 404（`test_membership.AdminChannelTests`）
- [x] 3.2 `POST /api/admin/plays/{id}/freeze/` `/unfreeze/`（`Play.frozen_reason`），写 AuditLog；冻结后生成/发布类任务入口拒绝（业务码 4003）
  - 验证：冻结后触发生成返回 4003 且附原因（start 与 dispatcher 派发层两条路径）；解冻恢复；无 AuditLog 的路径不存在（事务内写）
- [x] 3.3 业务错误码 4003 登记 docs/API.md 错误码表（与信封 CODE_* 段无冲突：现有信封用 40x0 段，4001/4003/4029 属业务码命名空间）
  - 验证：错误码表更新（业务码命名空间段）；渲染器经 `response.business_code` 输出信封 `code=4003`

## 4. 成员生命周期

- [x] 4.1 邀请：owner-only 端点（按用户名/邮箱寻人）；接受制（`accept/` 建 active 行）；每日每剧上限与成员数上限读配置；过期清理
  - 验证：邀请未接受前无权限；接受后按角色生效；超限 429；过期后 accept 409（`test_membership.InvitationFlowTests`）
- [x] 4.2 移除/退出：成员行 status=removed；其助手会话只读、待处理提案批量作废、在途任务不中断
  - 验证：移除后历史会话 200、发消息 403、PENDING 提案全部 STALE、RUNNING 任务保持运行（`RemovalDispositionTests`）
- [x] 4.3 转让：仅 owner 发起、仅 active editor 接受；事务内 created_by+成员行改写；写 AuditLog
  - 验证：发起只建待接受邀请（不改 created_by）；接受后新旧属主权限对调、审计记录双方；非 active editor 发起即 400（`TransferTests`）
- [x] 4.4 注销校验钩子：有 owner 剧未处置则拒绝注销
  - 验证：有属主剧的账号删除被拒（AccountDeletionBlocked）；非属主注销后成员行自动清理（`AccountDeletionTests`）

## 5. 护栏埋点与配置

- [x] 5.1 写操作事件补 `triggered_by`（成员触发 vs 属主触发），为计费变更的属主告警提供数据；不实现通知
  - 验证：runner 轮次 output_summary 与事件流（proposal/done）含 triggered_by；成员触发为 "member"、属主为 "owner"（`TriggeredByAttributionTests`）
- [x] 5.2 `PLAY_MEMBER_LIMIT` / `PLAY_INVITE_DAILY_LIMIT` / `PLAY_INVITE_EXPIRY_DAYS` 进 settings 与 env.example
  - 验证：改动配置值在邀请用例中生效（`test_member_limit_429`）

## 6. 静态一致性防护（防漏改）

- [x] 6.1 新增静态测试：扫描 production 代码不得再引用 `UserRole.EDITOR/PRODUCER/VIEWER` 与 `authorized_users`（对齐既有 `test_every_flag_read_by_code_is_defined_in_settings` 风格）
  - 验证：`test_membership_static` 3 条全绿（残留引用测试红，移除后绿）

## 7. 集成验证

- [x] 7.1 新增 `test_membership.py`（判定矩阵/邀请/退出/转让/冻结/审核通道/AuditLog）
  - 验证：25 用例全绿
- [x] 7.2 全量回归分批执行（creation/assistant/pipeline/production/ai_gateway/distribution），单次全量会被环境 143 中断，按既有惯例分模块
  - 验证：分批全绿，共 988 用例：
    - A 成员/RBAC/API/review：111（test_membership 25、test_membership_static 3、test_rbac 16、tests 12、test_api_conventions 10、test_review_fixes 45）
    - B 助手族：355（assistant/harness/toolset/prereqs/proposal_tree/agent_review/preview/cost/evaluation/planning/project_memory）
    - C 流水线/生产/Agent：279（pipeline/integration_fixes/review_backlog/production/session_tree/skills/compaction/multi_agent/learning/vision）
    - C2 媒体/渲染：105（media/code_review_max/rendition/derivatives_style/ffmpeg_quality）
    - D 平台族：138（ai_gateway/distribution/public_api/dvadmin.system）
- [x] 7.3 `openspec validate 2026-11-16-backend-play-membership --strict` 与 `validate --all`
  - 验证：均通过
- [ ] 7.4 前端消费清单落前端 openspec（成员管理/邀请/转让/审核工作台/冻结提示五项）
  - 验证：前端仓库出现对应变更目录（由前端 agent 执行；后端仅登记——消费清单已记录于 design.md「Migration / Rollout」节，另含转让改为「发起-接受」流、`members` 序列化回显、4003 冻结提示）
