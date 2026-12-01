# Proposal: 剧内成员体系与权限双层重构

> 承接 2026-11-01 权限架构访谈决策 1/2/6/12 与 2026-11-16 立项前压测补充决策 19。只做成员与权限层，不含计费与凭证（见另两个变更）。

## Why

现状是**全局四级角色**（`UserRole` 直接挂在 `CustomUser` 上：admin/producer/editor/viewer）+ `authorized_users` 无角色 M2M，两者以 AND 方式耦合（`apps/creation/permissions.py:61`：全局 EDITOR/PRODUCER **且** 是成员才可写）：

- 角色是全局的：用户在 A 剧是编辑、在 B 剂是观众，表达不了；开放注册后给陌生人全局 EDITOR 更是权限外溢
- `authorized_users` 不带层级：被授权即全权（读写都行），无法只拉人来看
- 决策 6 要求"去掉 admin 一律放行"，但现有 `can_view_play/can_write_play/can_manage_play` 与 `AssetLibraryPermission` 全部对 ADMIN 直接返回 True，删除的同时必须补**审核查看入口**（带强制审计日志），否则审核能力一起被删掉
- 决策 12 的成员生命周期（邀请接受制、转让、退出后的会话/提案处置）在 `authorized_users` 上无法表达

## What Changes

### A. 身份双层重构

- **全局层**只分平台管理员（`is_platform_admin`，替代 UserRole.ADMIN 的语义）/ 普通用户；`UserRole` 的 producer/editor/viewer 全局分级**废除**
- **剧内层**新表 `PlayMember`（play / user / role ∈ {owner, editor, viewer} / 邀请与状态字段），owner 即 `play.created_by` 的镜像（单一事实来源为 `created_by`，成员表保持一致行）
- 权限判定改单条件：`can_view = 是成员`、`can_write = role in (owner, editor)`、`can_manage = role == owner`，不再看全局角色
- **数据迁移**：`authorized_users` 现有用户默认迁 **EDITOR**（决策 19：迁移不静默降权；当前库全测试数据，风险敞口为零）；迁移后 `authorized_users` 字段删除
- 每部剧成员数上限进配置（决策 12）

### B. admin 放行分支替换为审核通道

- 删除业务路径上的 admin 放行（成员资格是唯一的业务权限来源）
- 平台管理员的跨剧查看走**专用审核端点**（只读 + 强制审计日志），不经普通业务 ViewSet；冻结/解冻同端点族并写审计
- 管理员需要改用户内容时仍由属主加为成员（决策 6，已有惯例）

### C. 成员生命周期（决策 12）

- 邀请：仅 owner 可邀请；邀请需对方**接受**才生效，7 天过期；每日邀请数有上限（进配置）
- 退出/移除：成员退出或被移除后，其助手会话转**只读**、待处理提案作废、已运行任务跑完不中断
- 转让：仅可转让给现有 editor，需对方接受；属主身份变更写审计
- 注销：须先转让或删除自己是 owner 的剧；参与的剧自动退出

### D. 审计日志表

- 新表 `AuditLog`（actor / action / target_type / target_id / play / detail JSON / created_at）；管理员跨剧查看、冻结/解冻、转让、成员移除等管理动作落审计
- 用户侧敏感操作（成员变更、转让）也落审计

## Capabilities

### New Capabilities

- `auth/membership`：剧内成员表、三层角色判定、邀请接受制生命周期

### Modified Capabilities

- `auth/rbac-roles`：角色定义从四级全局改为全局二元（平台管理员/普通用户）
- `auth/object-permissions`：三层判定不再参考全局角色；admin 放行改为审核通道
- `data-model/play-structure`：`authorized_users` 移除，成员表入 Play 结构

## Impact

- **代码**：`apps/creation/permissions.py` 重写判定核心；`dvadmin/system/models.py` UserRole 枚举缩减（producer/editor/viewer 引用点全改）；所有 `get_accessible_play_ids` 消费方（assistant 技能库 GLOBAL 检查、评估聚合、media 越权检查等）行为变化——admin 不再天然全量可见，改走审核通道
- **迁移**：新增 000X_play_member + 数据迁移（authorized_users → PlayMember EDITOR）+ 删列；`CustomUser.role` 字段退役（保留列暂不物理删除，代码停读）
- **前端**：成员管理 UI、邀请流程 UI、属主转让 UI、admin 审核工作台——落前端 openspec（前端消费清单见 design.md F 节）
- **行为变更**：现有全局 producer/editor 用户若无剧内成员行，对他人剧的权限全部降为无（本库全测试数据，可接受）；admin 对任意剧的"天然"读写变为只读审核视图
- 顺序：本变更是凭证变更与计费变更的前置（两者都按"属主"身份计费/取 Key）

## Non-goals

- 不做工作空间层（决策 1：团队版再插入）
- 不做积分/计费（见 `2026-11-16-backend-billing-wallet`）
- 不做用户凭证/供应商目录去 Key（见 `2026-11-16-backend-user-credentials`）
- 不做 dvadmin3 式后台角色/菜单/按钮体系（决策 10 独立立项，依赖本变更的全局二元身份）
- 不改 assistant 会话/提案的内部实现，只改其权限判定入口与会话只读化触发点
