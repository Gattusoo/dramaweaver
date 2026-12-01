# Design: 工具市场与生态扩展

## Context

ToolRegistry v1（已归档）现状：`ToolRegistry`（tool_name/tool_type/category/description/input_schema/handler_code/author/is_verified/is_active/version）、静态检查器（registry.check_*）、沙箱（`python -I` + 白名单 + 墙钟超时）、`AssistantToolViewSet`（8 端点）、`chain_tools`、TTL 缓存。可见性：模型只见「自己的 CUSTOM + verified OFFICIAL，均须 is_active」。

出站安全资产：`dvadmin/utils/url_safety`（check_url/check_peer/UnsafeURLError）、`apps/ai_gateway/http.py`（safe_request：check_url→请求→check_peer→禁自动重定向+逐跳校验，重定向上限 3）。`SAFE_FETCH_ALLOWED_HOSTS` 是 provider 内网豁免白名单，与本变更的 `WEB_FETCH_ALLOWED_HOSTS`（web_fetch 公网放行清单）语义不同、各自独立配置。

跨域结论（proposal Why 已引）：市场必须建在沙箱底线上；沙箱 L2（Windows Job Object 资源硬化）另立项，本变更不动 `run_in_sandbox`。

## Goals / Non-Goals

**Goals**

- 市场闭环：目录（verified OFFICIAL）→ 复制式安装 → 独立生命周期 → 评分反馈 → 文档消费。
- 审核流闭环：SUBMIT→VERIFY/REJECT→REVOKE 全程留痕，驳回原因可达作者。
- web_fetch：官方联网工具以父进程内置工具落地，出站校验与 AI Gateway 同强度。
- 全部功能吃既有 `ENABLE_TOOL_REGISTRY` 开关；关闭时零暴露（含 web_fetch 工具不注册）。

**Non-Goals**

- 不做跨机/远端市场服务（本地单机：市场源=本地 verified OFFICIAL 条目）。
- 不做 Web 搜索/GitHub/Notion 专用适配器（web_fetch 是地基，企业期按需加）。
- 不动沙箱边界（L2/L3 硬化另立项）；注册表工具保持零网络。
- 不做评分的复杂排序/反刷机制（企业期）；不做工具自动文档的 LLM 增强。

## Decisions

### D1. 市场列表与复制式安装

- **市场 = verified OFFICIAL 的公开目录**：`GET /api/assistant/tools/marketplace/?category=&q=`。字段在既有序列化器基础上追加 `avg_rating`（两位小数字符串）、`rating_count`、`install_count`、`has_docs`。开关关闭时 `{"tools": [], "enabled": false}`（对齐既有 list 形状）。
- **安装 = 复制副本**（用户已拍板）：`POST /marketplace/{id}/install/`
  - 服务层 `install_tool(source, user)`：副本名 = f"{source.tool_name}__u{user.pk}"（`tool_name` 全局唯一，副本与源必须分名；后缀确定性且按用户隔离，装后可 PATCH 自行改名）。若用户已有 `installed_from=source` 的副本，幂等返回该副本（`{installed: false, id}`）；若副本名已被他人/自建占用，409 要求改名后重装。
  - 副本字段：`tool_type=CUSTOM`、复制 category/description/input_schema/handler_code、`author=user`、`installed_from=source`、`is_verified=False`（CUSTOM 语义）、`is_active=False`（装完手动激活，与"创建默认停用"一致）、`version=1`。
  - **源更新不追踪**：复制式语义（用户拍板）——源条目后续 verify 后的新版本不影响副本；用户可删除副本重装取新版。不做"检查更新"端点（企业期）。
  - `install_count` = `installed_from=source` 的副本计数，列表时聚合（`annotate(Count)`），无冗余列。
- **卸载** = 既有 DELETE（副本是普通 CUSTOM 条目，无特权路径）。

### D2. 审核流与审计

- `ToolReviewLog`（`shortplay_tool_review_log`）：`target` FK ToolRegistry（CASCADE）、`actor` FK User、`action` ∈ {SUBMIT, VERIFY, REJECT, REVOKE}、`note` ≤500 字（reject/revoke 必填，verify 可选）、时间戳。append-only，不提供修改/删除端点。
- 动作语义（全部仅平台管理员，复用 `is_platform_admin`）：
  - `verify`：置 `is_verified=True` + invalidate `_cache` + 落 VERIFY log（note 可选）。既有端点扩展：接受可选 `note`，动作本身不变。
  - `reject`：仅对**未 verified** 条目有效（已 verified 的用 revoke）；置 `is_active=False` + invalidate + 落 REJECT log（note 必填）。条目保留（作者可见驳回原因），不删除。
  - `revoke`：对已 verified 条目下架：置 `is_verified=False, is_active=False` + invalidate + 落 REVOKE log（note 必填）。已安装副本不受影响（复制式语义：副本独立生命周期——revoke 源不追溯卸载副本，`installed_from` 仅作溯源展示）。
  - `submit`：不新增端点——作者对未 verified 条目调 `POST /{id}/submit/`（仅作者，note 可选）落 SUBMIT log 表达送审意图；`GET /api/assistant/tools/reviews/` 审核队列（管理员）按最新动作过滤出「SUBMIT 后无 VERIFY/REJECT/REVOKE」的待审条目。
- **驳回原因回显**：`ToolRegistrySerializer` 读侧追加 `review_note`（最新 REJECT/REVOKE 的 note）与 `review_action`；作者在 `GET /{id}/` 看到（非作者不回显——避免未审信息泄露）。
- 缓存失效：verify/reject/revoke 后调 `registry._cache.invalidate(tool_name)`（既有 `_toggle` 同型）。

### D3. 评分评论

- `ToolRating`（`shortplay_tool_rating`）：`tool` FK（CASCADE）、`user` FK（CASCADE）、`rating` PositiveSmallIntegerField(1-5，clean 校验）、`comment` CharField(≤200, blank)、时间戳；`unique_together (tool, user)`——**重复评分 = upsert 覆盖**（评分/评论全量替换），幂等可撤销（comment 置空即撤评）。
- `POST /api/assistant/tools/{id}/rate/` body `{rating, comment?}`：
  - 权限：登录用户；**不能评自己的工具**（author==request.user → 400）；**只能评「对模型可见」的工具**（`visible_tools(user)` 命中，含自己的与 verified OFFICIAL——评市场工具的常见场景）；未激活/不可见 → 404（不泄露存在性）。
  - 节流：复用 `_throttle`（同 MESSAGE_RPM），独立 key 前缀可后加；v1 共用既有节流。
- 聚合：市场列表 `avg_rating`（无评分返回 None）、`rating_count`；`Avg/Count` annotate 一次查询带出，不做冗余列、不做缓存（本地单机量级无压力）。
- 序列化读侧：工具详情回显 `my_rating`（自己的评分，未评返回 None）。
- 3.1.1 的 `rating` 字段以**聚合回显**形式补齐（决策与 v1 设计一致：不建死列，评分系统落地时聚合才有意义）。

### D4. web_fetch 官方网络工具（父进程代理出口）

- **内置工具**（tools.py `@tool` 注册，非注册表条目——需要 httpx 与 SSRF 校验栈，恰是沙箱拿不到的），开关：`tool_specs()` 过滤条件 = `ENABLE_TOOL_REGISTRY` 开启 **且** `WEB_FETCH_ALLOWED_HOSTS` 非空（fail-closed：未配白名单时工具不出现在工具面，出现后调用同样校验）。
- 入参：`{url: string(必填, http/https), max_chars?: int(≤20 万)}`；返回 `{url, status, content_type, text}`——text 截断到 `WEB_FETCH_MAX_BYTES`（默认 64KB，max_chars 在此之内再收紧）。
- 执行链（父进程，`httpx.Client(follow_redirects=False)` 逐跳）：
  1. scheme 校验（http/https）；
  2. host 必须 ∈ `WEB_FETCH_ALLOWED_HOSTS`（精确 host 匹配，不做后缀匹配——防 `evil.example.com` 绕过 `example.com`）；
  3. `check_url(url)`（拒内网/保留/metadata）；
  4. 请求 → `check_peer(host, peer)`（DNS rebinding 防护）→ 3xx 则取 Location 重复 1–3（每一跳重复全部校验，重定向上限 3，同 `safe_request` 形状）；
  5. 响应体 ≤ `WEB_FETCH_MAX_BYTES`（超限截断并标记 `truncated: true`）；超时 `WEB_FETCH_TIMEOUT_S`（默认 8s）。
  - 失败（UnsafeURLError/超时/非 2xx/白名单外）→ `ToolError`（is_error=True，韧性层按既有分类处理——确定性失败不重试）。
- **为何不直接复用 `safe_request`**：它以 provider 为豁免参数（`_provider_whitelisted`），web_fetch 无 provider 语境；抽出其「逐跳 check_url+check_peer」骨架为本工具专用实现（~30 行），避免为复用而硬造 provider 对象。校验函数同源（`dvadmin/utils/url_safety`），强度一致。
- **沙箱不变**：注册表/沙箱/chain_tools 零改动；社区工具联网=企业期 L3 议题。
- 预算：与内置工具一致计 `max_tool_calls`；响应大小上限即注入面上限（64KB 文本进上下文，模型侧由既有压缩机制处理）。

### D5. 文档自动生成

- `GET /api/assistant/tools/{id}/docs/`：确定性 Markdown 渲染（模板 + input_schema 遍历），零 LLM：
  - 结构：标题（tool_name）→ 分类/类型/版本/验证状态行 → description → 参数表（name/type/required/说明——schema 无 description 的参数显示类型与必填）→ 示例 args（按 schema 类型生成最小样例：string→`"..."`、number→0、boolean→true、array→[]、object→{}）→ 沙箱边界说明（超时/输出上限/白名单 import）。
  - 作者/管理员可对任意自己的条目生成；verified OFFICIAL 任何登录用户可读（文档不含 handler 源码——注入面与源码保护语义一致）。
  - 返回 `{"doc": "<markdown>"}`；`has_docs` = input_schema 非空（市场列表回显，纯展示位，无额外查询）。
- docs/API.md 手写总契约不变（自动生成的是**每工具**使用文档，层次不同，互补不互斥——3.1.12 的"自动生成"指每工具文档而非 API 契约）。

### D6. 预填充官方工具

- `seed_official_tools` 管理命令（幂等：tool_name 存在则跳过并计数，参照 `seed_skill_library` 的 `{name: (category, description, schema, code)}` 表形状）：
  - 10 个纯函数工具：`text_keywords`（词频提取）、`text_stats`（字数/句数/段落统计）、`slug_convert`（中文短语转 slug）、`regex_extract`（正则捕获组提取）、`json_validate`（JSON 校验并格式化）、`text_diff_chars`（两文本字符级差异位置）、`char_count_classify`（分类计数：汉字/字母/数字/标点）、`list_dedup_sort`（列表去重排序）、`date_calc`（日期加减/差值）、`random_sample_seed`（带种子随机抽样——种子入参保证可复现）。
  - 全部仅用既有 import 白名单（json/re/datetime/random/statistics/collections/unicodedata），走既有沙箱。
  - 创建时 `is_verified=True, is_active=False`（OFFICIAL+verified 进市场，激活由管理员决定；官方种子由命令直接置 verified——命令仅平台管理员场景使用，seed 不经 API）。
- **主计划 3.1.11 验收**"ToolRegistry 中有 10 条 is_verified=True"由命令交付。

### D7. 测试策略

- 单元：安装幂等/冲突矩阵（同源重复装、同名自建冲突、源 revoke 后副本独立）、审核动作权限与状态机（reject 已 verified 条目 400、revoke 链缓存失效）、评分 upsert/自评拒绝/不可见 404、聚合正确性、文档渲染形状（schema 全类型样例）、web_fetch 白名单/内网拒/重定向逐跳/截断/超时、种子幂等。
- API：marketplace 过滤搜索、install/rate/docs/reviews 端点权限（403/404/409）、开关关闭零暴露（市场/评分/文档/审核全关）。
- 集成：FakeChatGateway 轮次内模型调 web_fetch（mock httpx，断言校验链顺序与结果回填）；chain_tools 串市场安装的副本（E2E）。
- 回归：既有 81 注册表用例 + assistant 全套不回归；`FeatureFlagWiringTests` 自动覆盖新配置键。

## Risks / Trade-offs

- **市场=本地目录的语义边界**：单机模式下"市场"没有跨机源，本质是官方目录分发机制；跨机市场同步是企业期议题（proposal 已明示）。收益是安装/评分/审核的生命周期与 API 契约先闭环，前端与远端市场可平滑接入。
- **副本漂移**：源更新不推送副本——复制式语义的固有权衡（用户拍板），文档写明"取新版=重装"。
- **web_fetch 白名单为空即禁用**：可用性换安全（fail-closed），文档写明配置方法。
- **评分无反刷**：本地单机场景可接受；企业期加设备/频率维度。
- **审核队列的 SUBMIT 语义**：v1 用动作流推断待审状态（SUBMIT 后无终局动作），无独立 status 列——避免与 is_verified 双状态源漂移；代价是队列查询稍重（本地量级无压力）。
