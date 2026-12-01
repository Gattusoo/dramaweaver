# Design: 剧内成员体系与权限双层重构

## Context

见 `proposal.md`。技术现状：`UserRole` 四级全局角色挂在 `CustomUser.role`（`dvadmin/system/models.py:6`）；`Play.authorized_users` 无角色 M2M（`apps/creation/models/play.py:111`）；判定核心 `apps/creation/permissions.py` 全部以"全局角色 AND 成员资格"表达，且五个函数对 ADMIN 直接放行。

## D1. PlayMember 模型

```
PlayMember: play FK, user FK, role ∈ {owner, editor, viewer},
            status ∈ {invited, active, removed},
            invited_at / accepted_at,
            UNIQUE(play, user)
```

- owner 行是 `play.created_by` 的镜像：属主即 owner 行。**单一事实来源是 `Play.created_by`**；owner 行只用于统一成员查询（列表含属主）。转让属主 = 事务内更新 `created_by` + 改写两条成员行，写审计。
- 判定函数只查成员表（`play_id, user_id, status=active` 有行即成员），不再读全局角色。
- `get_accessible_play_ids`：admin 分支删除，改为"自己是 active 成员的剧"；管理员全量走审核通道的独立查询。

**为什么不用 `authorized_users` 加 through 模型**：M2M through 改不了"邀请-接受"状态机语义（M2M 的 add/remove 语义与邀请制冲突），显式 FK 表更直白，且迁移删列更干净。

## D2. 迁移（默认 EDITOR，决策 19）

```
000X_001: 建 PlayMember + AuditLog
000X_002: 数据迁移——对每部剧: created_by → owner 行；
          authorized_users 每人 → status=active editor 行
000X_003: 删 authorized_users 列
```

- 数据迁移用 `RunPython`，幂等（按 UNIQUE(play,user) get_or_create）
- `CustomUser.role` 列**物理保留**、代码停读：删列会把"平台管理员判定"一并埋掉（`role=admin` 是当前唯一的管理员标记，见 D3 迁移窗口）

## D3. 平台管理员标记

- 新增 `CustomUser.is_platform_admin`（bool，默认 false）
- 数据迁移：`role == ADMIN` 的用户 → `is_platform_admin = True`
- **迁移顺序硬约束**：先建标记并回填，**之后**才允许任何代码停读 `role`；两步之间不发布
- `UserRole` 枚举缩减为 ADMIN（兼容期）→ 最终删除；所有 `_role(user) == UserRole.EDITOR/PRODUCER/VIEWER` 分支改剧内判定

## D4. admin 放行替换（压测缺口 B4 的落地）

三个层面区分，不做一刀切：

| 路径 | 现状 | 改为 |
|---|---|---|
| 业务 ViewSet（`IsPlayAuthorizedOrAdmin.has_object_permission`） | ADMIN 放行 | 成员资格判定，admin 不放行 |
| 管理员跨剧查看 | 隐式（同一接口） | 专用 `GET /api/admin/plays/{id}/review/`：只读快照 + **强制写 AuditLog** |
| 冻结/解冻 | 不存在 | `POST /api/admin/plays/{id}/freeze/`、`/unfreeze/`（`Play.frozen_reason`），写 AuditLog；冻结后生成/发布类任务拒绝（决策 6） |

- `IsAdminOnly`（dvadmin.system.permissions）保留用于平台管理端点族，判定改读 `is_platform_admin`
- `AssetLibraryPermission`：admin 放行同样删除；公共素材走 `is_public`，私有走 owner——素材的 owner 语义不变

## D5. 审核通道的权限矩阵（压测缺口 B5）

| 动作 | 平台管理员 | 后台角色 | 剧内角色 |
|---|---|---|---|
| 查看任意剧（审核视图） | ✅ 带 AuditLog | 第二期（决策 10） | ❌ |
| 冻结/解冻剧 | ✅ 带 AuditLog | ❌ | ❌ |
| 读剧内容（业务接口） | ❌ | ❌ | viewer+ |
| 写剧内容 | ❌ | ❌ | owner/editor |
| 管理（成员/配方/发布） | ❌ | ❌ | owner |

> 决策 10 的后台角色体系（审核员/运营/客服）本期只留 `is_platform_admin` 单开关，矩阵扩展到后台角色属 dvadmin3 改造变更。

## D6. 成员生命周期实现要点

- **邀请**：`PlayInvitation`（play/user-by-identifier、7 天过期、每日每剧上限读配置）；被邀人 `POST .../accept/` 才建 active 成员行——不自动入伙
- **退出/移除后处置**（决策 12）：
  - 助手会话转只读：`AssistantSession` 判定入口收口到 `can_write_play`（现有会话写权限判定改走成员表即自动生效，需补会话级回归）
  - 待处理提案作废：批量 `status → expired`（复用既有过期判定路径，不改提案模型）
  - 在途任务跑完：不主动 revoke Celery 任务；新任务派发入口按新成员表校验
- **转让**：`POST /api/plays/{id}/transfer-ownership/`，仅 owner 发起、仅 active editor 可接、需对方接受（邀请式确认）；事务内 `created_by` + 两条成员行改写 + AuditLog
- **注销**：`CustomUser` 删除前校验"无 owner 剧 or 已转让/删除"；参与的剧删成员行；本变更只落校验与钩子，账号自助注销端点属后台管理范围

## D7. 大额告警护栏（压测缺口 B6 的成员侧半边）

> 完整护栏在计费变更落地（需要流水表）；本变更只在事件层埋点：成员触发的写操作事件带 `triggered_by` 字段，为计费变更的"大额消费通知属主"提供数据。不实现通知。

## D8. 配置项

- `PLAY_MEMBER_LIMIT`（默认 20）
- `PLAY_INVITE_DAILY_LIMIT`（默认 20）
- `PLAY_INVITE_EXPIRY_DAYS`（默认 7）
- 数值进 `conf/env.example.py` 模板

## D9. 已知风险与顺序依赖

- **`_role()` 调用面广**：全仓 `grep _role(user)\|UserRole\.` 清点（设计阶段清单见 tasks 1.1），逐点改剧内判定；漏改点的症状是"权限比预期松"，靠静态测试兜底（见 T9）
- **本变更是凭证/计费的前置**：`budget_of` 与凭证解析都按属主取（决策 3/9），实施顺序 members → credentials → billing
- **与 phase1 修复变更（导航端点权限组 7）的接触面**：`tree/navigate` 的写权限判定改走成员表，两变更在该函数的合并顺序无冲突（改的是判定函数内部，不是调用点）

## Decisions

| # | 决策 | 理由 |
|---|---|---|
| D1 | PlayMember 显式 FK 表，owner 行镜像 created_by | M2M through 表达不了邀请状态机；单一事实来源防属主双写漂移 |
| D2 | authorized_users → EDITOR 迁移 | 决策 19：不静默降权；库内全测试数据 |
| D3 | is_platform_admin 新标记 + 迁移窗口约束 | role=admin 是现役管理员标记，先回填后停读 |
| D4 | 审核通道独立端点 + 强制 AuditLog | 决策 6"可查看用于审核"与"不能改内容"的边界只能靠独立通道表达 |
| D5 | 本期矩阵只有平台管理员一层 | 后台角色属决策 10 的 dvadmin3 改造，避免一次变更管两层 |
| D6 | 邀请接受制（7 天） | 决策 12 原文 |
| D7 | 告警只埋 triggered_by 事件 | 护栏跨变更切分：成员变更不动计费表 |
| D8 | 三个限额进配置 | 决策 12"上限"原文未定数值，可调 |
| D9 | 顺序硬约束 members → credentials → billing | 计费/凭证都解析属主身份 |

## Migration / Rollout

- 三步迁移可分批合入：建表 → 数据回填 → 删列；回填与删列之间任何时刻，旧字段与新表同时可读
- 判定函数切换是单点（permissions.py 核心三个函数 + 视图入口），出问题回滚 = 恢复旧判定函数体
- 前端消费清单（跨仓，落前端 openspec）：成员管理页、邀请流 UI、转让确认流、admin 审核工作台、冻结状态提示
