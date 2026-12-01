# Design

## Context

动机见 proposal.md。现状与约束：

- 单应用 `shortplay`，模型 44 个类（含 25 个枚举）集中在 `models.py`，助手模型在 `assistant/models.py` 并由 `models.py` 末尾导入。`AUTH_USER_MODEL = 'shortplay.CustomUser'`。
- 约 300 项测试，大量 `patch("shortplay.tasks._download")` 一类按模块路径打桩（`tasks` 41 处、`pipeline.dispatcher.send_task` 18 处），以及约 44 行断言 `response.data`。
- Celery 任务用显式 `name="shortplay.tasks.xxx"` 注册，`dispatcher.TASK_NAME_MAP` 按名字派发。
- 本地环境：Django 5.2.18 定制版（索引必须放 `Meta.indexes`）；Windows cp936，子进程必须显式 `encoding="utf-8"`；完整测试套件含 ffmpeg 渲染，耗时较长。
- 项目不是 git 仓库；另有前端会话在改 `shortplayweb`，可能还有会话在改后端。

## Goals / Non-Goals

**Goals:**
- 目录、模块归属、入口改到新骨架后，现有测试除路径与分页字段名外不改断言即可全部通过。
- 统一响应格式在一处实现（渲染层 + 异常处理 + 分页器），视图代码基本不动。

**Non-Goals:**
- 不改任何业务规则、权限规则、URL、模型字段与 Celery 任务名。
- 不把 `tasks.py`（1800 行）按领域拆成多个文件：测试按 `apps.creation.tasks.<函数>` 打桩，拆分会让桩打到错误模块而静默失效，留到各期按需拆。

## Decisions

### D1 目录与模块归属

```
application/            settings.py urls.py celery.py asgi.py wsgi.py
conf/env.example.py     （env.py 不入库）
dvadmin/utils/          models.CoreModel  viewset  serializers  renderers  pagination
                        exception  middleware(request_id)  media.py  storage.py  url_safety.py
dvadmin/system/         models.CustomUser  views/auth.py  permissions.py(IsAdminOnly 等角色类)
                        management/commands/init.py  fixtures/
apps/creation/          models/（play 树、资产、配方、任务/审核记录、助手）
                        views/ serializers/ 按资源分文件；permissions.py（短剧三层权限）
                        tasks.py  pipeline/  assistant/  tests/
apps/ai_gateway/        models.py（AIProvider、AIModel、CostRecord）  adapters 等现有模块  views.py  tests/
apps/distribution/      models.py（SubtitleTrack、DistributionChannel、Publication）
                        subtitles  publication  rendition  analytics  views/  tests/
```

- `media.py`、`storage.py`、`url_safety.py` 被创作和分发共用，放 `dvadmin/utils`。
- `AgentConfig` 是生产配方、被 `Play` 引用，归 creation；它引用 `AIModel`，creation 依赖 ai_gateway。
- `CostRecord` 由网关调用写入，归 ai_gateway；它反向引用 `Play` / `TaskRecord`，用字符串外键 `"creation.Play"`，迁移依赖由 Django 解析。
- `TaskRecord`、`ReviewLog` 归 creation；分发的渲染任务同样写 `TaskRecord`，distribution 依赖 creation。
- 枚举跟随所属模型放在同一模块，跨应用按需导入，不建公共 `choices` 模块（避免出现一个新的"什么都放"的大文件）。
- 依赖方向：`system ← ai_gateway ← creation ← distribution`，只有 `CostRecord` 的字符串外键反向。代码层面不允许 ai_gateway 顶层导入 creation 的模块；需要时在函数内延迟导入。
- 替代方案：按 dvadmin3 放 `plugins/` 下并在 settings 里逐个导入插件配置 —— 业务是核心而非可插拔扩展，不采用（已与用户确认）。

### D2 用户模型先只搬家

`CustomUser` 原样移到 `dvadmin/system`，保留 `role` 字段与四角色，`AUTH_USER_MODEL = 'system.CustomUser'`。第 1 期再改成"平台人员标记 + 后台角色"。迁移重置后不存在中途更换用户模型的问题。

### D3 统一响应格式在渲染层实现

- `JSONRenderer` 子类在序列化 JSON 时包装：成功（2xx）→ `{code: 2000, msg: "ok", data}`；分页结果（含 `page/limit/total/results` 四个键）→ 把 `results` 放进 `data`，其余三项提到顶层；错误（4xx/5xx）→ `code` 取 `response.business_code`，否则按 HTTP 状态映射（400→4000、401→4010、403→4030、404→4040、405→4050、409→4090、429→4290、5xx→5000），`msg` 取 `detail`，没有 `detail` 时视为字段错误：`msg` 为"参数校验失败"，原字典放进 `data.errors`。
- 异常处理器在 DRF 默认处理之上补两件事：未预期异常转成 500 + `request_id`（细节只进日志）；带 `business_code` 的自定义异常把码挂到 response 上。
- 理由：测试和视图读写的是渲染前的 `response.data`，包装放在渲染层，原有视图里 `Response({"detail": ...}, status=409)` 的写法和约 44 行断言都不用改。
- 替代方案：在每个视图里返回 `DetailResponse` / `ErrorResponse`（dvadmin3 做法）—— 要改全部视图和断言，且容易漏；不采用。
- 文件下载返回 `HttpResponse`，SSE 返回 `StreamingHttpResponse`，都不经过 DRF 渲染器，天然不包装。
- `204` 无响应体，不包装。

### D4 分页

`CustomPagination(PageNumberPagination)`：`page_query_param="page"`、`page_size_query_param="limit"`、默认 20、上限 200；越界页返回空列表（重写 `paginate_queryset` 捕获 `NotFound`）。`get_paginated_response` 返回 `{page, limit, total, results}`，由 D3 的渲染器提升。测试中断言 `count` / `results` 的地方改为 `total` / `results`（渲染前键名）。

### D5 配置加载

`application/settings.py` 开头 `from conf import env`，`conf/env.py` 不存在时使用 `conf/env.example.py` 的默认值（`DEBUG=False`）；每一项都允许环境变量覆盖。`SECRET_KEY` 缺失且 `DEBUG=False` 时抛 `ImproperlyConfigured`；`DEBUG=True` 时生成进程内临时密钥并告警。本机生成一份 `conf/env.py`（`DEBUG=True`、随机密钥），加入忽略清单。现有 `FFMPEG_BIN`、字体、Redis、存储、`SAFE_FETCH_ALLOWED_HOSTS` 等配置的查找逻辑原样迁入。

### D6 Celery 与任务名

Celery 应用移到 `application/celery.py`（`Celery("application")`，`autodiscover_tasks()` 扫描 `apps.*`）。任务的显式 `name="shortplay.tasks.xxx"` **保持不变**：名字只是消息路由键，和模块路径解耦；改名会让 broker 里残留的消息找不到处理函数，且对本期没有收益。

### D7 迁移重置

先把 `db.sqlite3`、`media/` 备份到 `backup/2026-11-01/`，删除 `shortplay/migrations/` 与根目录 `default_*.sqlite3`，按 system → ai_gateway → creation → distribution 顺序 `makemigrations`。表名沿用现有 `db_table`（如 `shortplay_aiprovider`），不在本期改名，降低本期改动面。

### D8 `init` 命令

`python manage.py init --admin-username X --admin-password Y`（也可读配置）。数据来自各应用 `fixtures/init_*.json`，按唯一键 `update_or_create`；已存在用户不改密码。本期只灌超级管理员与系统配方模板；菜单、按钮、后台角色在第 1 期加入。

### D9 测试位置

测试按所属应用移到 `apps/<app>/tests/`、`dvadmin/system/tests/`（均为包）。`manage.py test` 无参数时按发现规则全部运行。打桩路径一次性批量改写，改写后 grep 确认代码中不再出现 `shortplay.`（Celery 任务名字符串除外）。

## Risks / Trade-offs

- [打桩路径改漏，桩打到不存在的属性] → `patch()` 对不存在的属性会直接报错，不会静默；改写后全量运行测试。禁止为旧路径保留 `shortplay` 兼容包，否则桩会打在兼容包上而真实代码不受影响。
- [前端因格式变更全部失效] → `docs/API.md` 增加"响应格式与错误码"章节和新旧对照，交给前端会话一次性适配；本变更合入前先通知前端会话。
- [另一个会话同时改 `shortplay/`，搬家后改动丢失或冲突] → 开工前确认没有其他会话在改后端；项目不是 git 仓库，开工前把整个后端源码打包备份到 `backup/2026-11-01/src.zip` 作为回退点。
- [循环导入（creation ↔ ai_gateway）] → 模型层只用字符串外键；服务层跨应用导入一律放函数内；每移动一个应用跑一次 `manage.py check`。
- [完整测试慢，ffmpeg 测试在高负载下超时] → 搬迁过程中按应用分批跑测试，最后跑一次全量。

## Migration Plan

1. 备份：源码打包、`db.sqlite3`、`media/`。
2. 建骨架与 `dvadmin/utils` 基类，此时旧应用照常运行。
3. 依次搬 system → ai_gateway → creation → distribution，每步 `manage.py check` 并运行该应用的测试。
4. 接入渲染器、异常处理、分页，更新分页断言。
5. 重置迁移、执行 `init`、全量测试。
6. 更新 `docs/API.md`、运维说明，通知前端会话。

回退：删除新目录，从 `src.zip` 与 `backup/2026-11-01/db.sqlite3` 恢复。

## Open Questions

- 表名是否在后续某期统一加前缀（如 dvadmin3 的 `TABLE_PREFIX`）——不影响本期的规格、做法和任务拆分。
