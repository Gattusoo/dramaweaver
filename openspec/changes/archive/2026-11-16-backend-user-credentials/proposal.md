# Proposal: 用户凭证与供应商目录去 Key 化

> 承接权限架构决策 4/9/11 与压测补充决策 18。依赖 `2026-11-16-backend-play-membership`（凭证解析按属主身份）。只做凭证/供应商层，不含计费。

## Why

现状 `AIProvider.api_key_encrypted` 把"平台目录"与"密钥"耦合在一张表（`apps/ai_gateway/models.py:38`）：

- 决策 4：平台维护**去 Key 的目录**（适配器、地址、模型、计价），用户只填自己的 Key；现状做不到"目录开放可见 + Key 各自持有"
- 决策 9：用户自带渠道的降级链节点当前无从表达（节点都是平台 provider）
- 压测缺口（B8）：`url_safety.check_url/check_peer` 只在 `_download`（`apps/creation/tasks.py:744`）有完整逐跳校验，**适配器 `httpx.Client` 的全部调用点既无 SSRF 校验也不禁重定向**——用户可控 `base_url` 一旦开放，校验后一个 302 就能绕进内网
- 决策 4 的"自定义 OpenAI 兼容入口"是开放注册产品的主要接入面，SSRF 面随开放注册直接扩大

## What Changes

### A. 供应商目录去 Key 化

- `AIProvider` 拆为目录（name/provider_type/adapter_type/base_url/计价/is_active/priority/…）+ 平台密钥可选字段：**平台内置供应商**（平台付费）保留平台 Key；**自定义供应商**（用户接入）目录行不携带 Key
- 现有 `api_key_encrypted` 语义改为"平台 Key"（仅平台管理员可写可读 has_key），适配器读取侧不变
- 模型计价（决策 4：`AIModel` 计价字段）保持现有 cost_config，作为平台模型的扣费单价来源

### B. 用户凭证表

- 新表 `UserProviderCredential`：user / provider（目录行）/ encrypted_key / label / is_active / last_verified_at
- Key 用部署主密钥对称加密（复用现有加密字段实现）；**接口只写**：POST/PUT 接收，GET 只返回末 4 位 + label；平台管理员也只见末 4 位（决策 6）
- 凭证属主私有：他人（含属主）不可见——**注意与决策 3 的正交**：剧内成员触发的生成用**属主**的凭证（解析链见 D），凭证本体仍属用户个人
- 配方引用模型时 SHALL 校验"平台模型 or 自己的凭证可用"

### C. 自定义 OpenAI 兼容入口 + SSRF 加固

- 用户可创建"自定义供应商"目录行（adapter_type=openai_compatible）：**仅平台管理员配置的行可指向内网**（Ollama/ComfyUI 等，决策 4）；用户创建的行**只接受公网 HTTPS**
- **出站客户端统一加固**（压测缺口 B8 落地）：适配器 `httpx.Client` 全部调用点改为统一出站入口——连接前 `check_url`、连接后 `check_peer`（DNS rebinding 防护）、**`follow_redirects=False` + 逐跳校验重定向**（复用 `_download` 的既有模式，`apps/creation/tasks.py:756-773`）
- 平台供应商（管理员配置）豁免内网校验（白名单机制已有：`SAFE_FETCH_ALLOWED_HOSTS`）

### D. 渠道解析链（决策 3/9 的凭证侧）

- 生成任务的渠道解析：节点为"平台模型"→ 平台 Key；节点为"我的渠道"→ **属主**对该 provider 的凭证；属主无凭证则该节点不可用，跳过并记录（降级链既有行为）
- 降级链节点标注"平台模型 / 我的渠道"（决策 9）；跨路线回退默认关闭的开关属配方层，本变更只提供节点表达

### E. 服务费埋点（决策 18）

- 自带凭证调用记 `SERVICE_FEE_PER_CALL`（默认 0）按次的计费事件——**只埋事件**，扣费动作由计费变更消费（管道先建、定价后调）
- 业务码沿用：凭证校验失败类 402（HTTP）+ 业务码

## Capabilities

### New Capabilities

- `ai-gateway/credentials`：用户凭证表、末 4 位回显、属主解析

### Modified Capabilities

- `ai-gateway/provider-management`：目录去 Key 化；自定义入口；出站 SSRF 统一出口（校验 + 禁自动重定向）
- `data-model/ai-config`：AIProvider 语义拆分（目录 + 平台 Key 可选）；配方引用校验

## Impact

- **代码**：`apps/ai_gateway/adapters.py` 出站统一入口（约 10 处 `httpx.Client` 调用点收口）；`serializers.py` key 回显逻辑；新增 credentials 模块
- **迁移**：`AIProvider.api_key_encrypted` 改 nullable（平台 Key 可选）；新建 UserProviderCredential
- **顺序依赖**：`2026-11-16-backend-play-membership` 先行（属主解析）；本变更是计费变更的前置（服务费事件）
- **前端**：我的凭证管理页、自定义供应商接入向导、降级链节点标注——落前端 openspec
- **行为变更**：管理员配置的平台供应商不受影响；出站统一入口后，此前"意外能通"的内网目标将失败（安全收紧，预期内）

## Non-goals

- 不做积分扣费与服务费结算（见 `2026-11-16-backend-billing-wallet`，本变更只埋事件）
- 不做配方层跨路线回退开关（配方语义，随计费变更的配方改造）
- 不做声音克隆授权/素材公共化审核（决策 11 的其余部分，后续立项）
- 不做本地服务（Ollama 等）的适配器新增
