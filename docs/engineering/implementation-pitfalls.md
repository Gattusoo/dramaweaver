# 实施坑速查（跨变更复用）

> 目的：隐性约定落盘——"代码里看不出来、踩过一次的人才知道"的坑，写代码/测试前查这里。
> 每条注来源 change（git log 可溯源）；实施中发现新的跨变更坑，回写本文件（skill 工作流第 6 步）。
> 两级处置（D-028）：一次性坑留本文件；「装错时**静默通过**」型或同类坑 ≥2 次/造成真实事故的，升格为机械检查（invariant 测试或 gate 检查项），升格后在本条加「已升格：<检查名>」。flag 接线/delta 路径/包发现三项即由此通道升格。
> 不是第二事实源：行为契约仍以 openspec spec 为准，本文件只放"不可推断的坑"。
> 来源：2026-12-06 自进度 memory 抢救（2026-11-19 之后条目；更早条目未恢复，见 rework-retrospective）。

## 环境

- 工具 shell 未激活 venv 时裸 `python` 跑 `manage.py` 会 `ImportError: Couldn't import Django`——用 `.venv/Scripts/python.exe`（Windows）或先激活。
- 本机 `conf/env.py` 为 local 模式时（`DEPLOYMENT_MODE="local"` + `CREATION_TASK_BACKEND="local"`）：`ENABLE_BILLING_HOLD` 被强制 False、任务后端强制 local——shared 语义测试（计费闸/402/409/celery 派发）全挂。跑全量/门禁带 `DEPLOYMENT_MODE=shared`。
- 会话开头跑 `python scripts/harness_bootstrap.py`：环境节报告 venv/Django/部署模式/命令前缀，避免把上下文花在修环境上。
- ruff `RUF012` 对 Django `Meta.indexes/constraints` 与 `Migration.dependencies/operations` 属结构性误报；改动处用 `# noqa: RUF012` 标注，别改类属性形状。

## 测试构造（fixture）

- 测试建 `Play` 必须同时建 `PlayMember(owner, active)`，否则成员权限 API 全 404（get_queryset 过滤）。
- 测试改 `play.status` 后必须重取会话：fixture 缓存旧 play 实例，ToolContext 读到旧值。
- 渲染器信封：分页 `{code,msg,page,limit,total,data}`，非分页 `{code,msg,data}`；测试取列表用 `body["data"]`。
- 会话属主隔离返回 404 不是 403（`AssistantSessionViewSet.get_queryset` 按用户过滤）。
- viewer POST 建子资源时序列化器校验（UniqueTogether 等 400）先于 `perform_create` 守卫 403——权限测试走 API 建，别绕过。
- 中文消息 ≈1 token/字（400 字 ≈410 tokens）；压缩测试先实测 `estimate_entry_tokens` 再构造。
- `@override_settings(ENABLE_X=True)` 装在"开关关闭"用例上是自摆乌龙；flag-off 用例不带装饰器。
- shared 语义测试必须显式 override 本机环境（`conf/env.py` 为 local）：`@override_settings(IS_LOCAL_MODE=False, CREATION_TASK_BACKEND="celery", ENABLE_BILLING_HOLD=True)`（R7）。
- 读写 `conf.env` 模块属性的测试须清理，模块级属性跨测试泄漏。
- 模块级限流 `MemoryStore` 跨套件泄漏（`rl:`/`billing:` 前缀）：API 测试 setUp patch `views._throttle`；`_reset_store()` 清 key。
- `MagicMock` 作 send_task 返回值必须带真实 `id` 字符串，否则 update 落库 FieldError。
- frozenset 迭代顺序随 PYTHONHASHSEED 变化；按集合挑工具的测试须按 `required` 挑，不依赖顺序。
- 直调 worker 后断言前 `refresh_from_db()`：`_mark_success/_finish` 按条件 update 写库，内存实例不自动刷新。

## 资产/版本/金额

- 同 scope 新 READY 自动 SUPERSEDE 旧版本：造"新可审资产"须换 asset_type；status 不可作 diff 字段。
- `_bump_version` 忽略显式 version（按 scope 内最大值）；显式 version 只是碰巧一致。
- 渲染类预扣默认估算 ≈3000 分（60s×¥0.5/s 兜底价）超注册赠金 1000 分——fixture 须 `grant(owner, 1_000_000)`；IMAGE_GEN 估算 5 分可过闸，占满 10 个 ai 槽位才会 FAILED。
- 金额断言用精确 Decimal，不用 approximate；`Decimal`/`float` 渲染差异用 `{:g}` 归一（"5.0" vs "5"）。

## 并发/原子性/ID

- `RateLimiter.try_acquire` 返回 token/`""`=成功、`None`=拒绝（非 bool）；调用方一律 `is not None`。
- 并发原子写不得共享 tmp 文件名：tmp 名带唯一后缀 `.{thread_id:x}.{seq}` 各自 replace（project.json 竞态教训）。
- 字符串列存事件 ID 须零填充定宽（字典序==数值序）；SQLiteStreams "X-9">"X-10" 进位即错位，`_format_id` 定宽 6 位修复。
- `apply_proposal` 的 `update_fields` 不含 `payload` 时 payload 变更静默丢失——凡 payload 变更加进 update_fields。
- `logging(__name__)` 是 TypeError；用 `logging.getLogger(__name__)`。

## AI Gateway/协议

- 智谱 CogVideoX：`image_url` 传商汤 OSS 24h 预签名 URL 时创建返回 200 但任务 FAIL `1210`（上游拉不到该 URL）；须先下载并转 Base64（纯 Base64 或 `data:image/...;base64,` 均可）。免费档输出带右下角「AI生成」水印，`duration` 仅 5/10 秒。
- 视频结果签名 URL 下载不得携带上游 `Authorization`（会把平台 Key 发给第三方存储域）；下载失败的错误消息也不得包含签名 URL（临时凭证不入日志）。

## Assistant/工具

- 工具内错误必须 `raise ToolError`；返回 `({"error":...}, True)` 元组无效（is_error 仍 False）。
- `Compactor` 的 summarizer 是构造参数（`Compactor(config, summarizer=...)`），不是 CompactionConfig 字段。
- 压缩保护边界是 `boundary = min(boundary, group_start)`（循环内赋值会取最后命中）；全组高分 boundary=0 须兜底退位置语义。
- patch 目标按"函数内 import"定位：`estimate_task_cost` patch `apps.creation.assistant.cost_estimator.estimate_task_cost`，非定义处。
- 沙箱工具避开 `datetime.strptime`（懒加载 `_strptime` 不在白名单）；CJK 分块是贪婪 `re.findall(r"[一-龥]{2,4}")`，测试数据按该启发式构造。
- 注册表工具与内置撞名时注册表让位（与 skills 用户覆盖方向相反）；创建时 400 拒绝。
- 新增视图分支先查模块级导入（NameError 会被宽 except 吞成空注入，难察觉）。
- `is_platform_admin(user)` 传的是 user 不是 request；本 DRF 版本无 `Conflict` 异常，409 直接 `Response(status=...)`。
- async Consumer 测试：`channels.testing` 需 daphne；Communicator 直连无 `url_route` 须包 URLRouter；async 体内 ORM 包 `database_sync_to_async` 且用 TransactionTestCase。

## OpenSpec/归档

- spec delta 一个文件只对一个 capability；写两个 capability 段会把 requirement 落错目录。
- change 内 spec 路径是 `changes/<name>/specs/<domain>/<capability>/spec.md`——不要再多套一层 `specs/`。
- 两个 change MODIFIED 同一 requirement：先后 archive 会后者整段覆盖前者——先合并 delta，再按序归档。
- 归档后立即补 Purpose（archive 生成 TBD 占位，strict 校验失败）。
- 新 capability 的 Purpose 只在创建 delta 的 `## Purpose` 被读取；主 spec 的 Purpose 须直接编辑主 spec。
