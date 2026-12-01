# 引用点清点（任务 1.1 产出）

production 代码全部命中（2026-11-16 grep 复核）。逐点处置：

## A. 判定核心（重写）

| 位置 | 现状 | 处置 |
|---|---|---|
| `apps/creation/permissions.py` 全文件 | `_role()` + `_is_member()`（authorized_users）+ 5 处 ADMIN 放行 | 整体重写为 PlayMember 判定 |
| `dvadmin/system/permissions.py` | `IsAdminOnly` / `IsAdminOrProducer` / `IsOwnerOrAdmin` 均读 `_role()==UserRole.ADMIN` | IsAdminOnly 改读 `is_platform_admin`；IsAdminOrProducer 改名语义为 IsAuthenticatedNoViewer→**改读成员/属主由视图层表达**，本变更内收窄为 IsAdminOnly + 备用 IsOwnerOrAdmin 删除 |
| `dvadmin/system/models.py:6` UserRole | 四级枚举 + CustomUser.role | 停读（保留列）；is_platform_admin 新增 |
| `dvadmin/system/views/auth.py:69-82` Register | role 默认 viewer、admin 可指定 | 去除 role 逻辑（新用户一律普通用户） |
| `dvadmin/system/views/auth.py:144-169` ChangeRoleView | PUT role 端点 | 退役（410）；最后一个管理员守卫迁到 is_platform_admin 路径（本期 admin 标记只由数据迁移产生，管理端点族后续变更） |

## B. 业务消费方（改走成员表）

| 位置 | 现状 | 处置 |
|---|---|---|
| `apps/creation/views/play.py:41` create 权限 `IsAdminOrProducer` | producer 才能建剧 | 改 `IsAuthenticated`（决策 2：注册即可建剧） |
| `apps/creation/views/play.py:56-71` authorize/revoke | authorized_users.add/remove | 改成员邀请/移除端点（邀请接受制） |
| `apps/creation/serializers/play.py:158,165` authorized_users 只读透出 | 字段回显 | 改 members 嵌套序列化 |
| `apps/creation/serializers/play.py:182` 配方过滤非 admin 只见自己+模板 | 视图过滤 | 保留语义改读 is_platform_admin |
| `apps/creation/tasks.py:994` `_sfx_accessible` authorized_users 音效授权 | 成员判定 | 改 PlayMember 查询 |
| `apps/creation/views/agent.py:25,34` 配方 admin 全量/非 admin 过滤 | 同上 | 改 is_platform_admin |
| `apps/creation/views/asset.py:36` 素材库 admin 全量 | 同上 | 改 is_platform_admin（审核需要时走审核通道，素材本期无审核需求） |
| `apps/creation/views/base.py` PlayScopedViewSet get_accessible_play_ids | 过滤基类 | 随 permissions 重写自动生效 |
| `apps/creation/assistant/views.py:46` `_is_admin` | GLOBAL 技能库列表 | 改 is_platform_admin |
| `apps/creation/serializers/agent.py:26` 校验 user role | 同上 | 改 is_platform_admin |
| `apps/public_api/serializers.py` 注释提及 authorized_users | 注释 | 更新措辞 |

## C. dvadmin 管理端点族（改读 is_platform_admin）

ai_gateway 8 处 `IsAdminOnly`、distribution analytics 3 处、play 301 行、VoiceProfileViewSet——类内部判定改读标记，调用点零改动。

## D. 测试文件（单列，不在本清单处置范围）

test_* 对 `_role`/authorized_users 的构造集中在 test_auth/test_play/test_permissions 等，随重写逐套更新。
