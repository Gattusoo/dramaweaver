# Design: 用户凭证与供应商目录去 Key 化

## Context

见 `proposal.md`。关键代码事实：

- `AIProvider.api_key_encrypted` 必填（`apps/ai_gateway/models.py:38`），平台目录与密钥耦合
- 适配器 10 处 `httpx.Client(...)` 直连（`apps/ai_gateway/adapters.py:196,225,239,298,335,...`），无 SSRF 校验、无重定向控制
- `_download` 有完整防护范式（校验→连接→`check_peer`→`follow_redirects=False` 逐跳循环，`apps/creation/tasks.py:756-773`）
- `url_safety.py` 提供 `check_url` / `check_peer` / `SAFE_FETCH_ALLOWED_HOSTS` 白名单
- 密钥脱敏（write-only + has_key）在 `AIProviderSerializer` 已有先例

## D1. 出站统一入口（本变更最重要的安全修复）

```
apps/ai_gateway/http.py
def safe_client(provider, *, timeout) -> httpx.Client   # 平台白名单豁免 + 校验挂载
def safe_request(client, method, url, **kw) -> Response   # 连接前 check_url、连接后
                                                         # check_peer、follow_redirects=False
                                                         # 逐跳校验循环（复用 _download 范式）
```

- 适配器全部调用点改走 `safe_request`；**流式调用**（`client.stream`）单独 `safe_stream`，peer 校验在拿到响应头时执行（与 `_download` 同型）
- 白名单豁免链：`host in SAFE_FETCH_ALLOWED_HOSTS` → 跳过公网校验（平台内网供应商合法场景）
- **重定向策略**：`follow_redirects=False`，3xx 时对 Location 重新 `check_url`，上限复用 `_MAX_REDIRECTS`；任何一跳非公网即拒
- 已有测试（`test_adapter_real` 的 mock 服务器）回归：mock 本地地址会被内网校验拒——豁免策略：测试 host 进 `SAFE_FETCH_ALLOWED_HOSTS`（settings 测试配置，不动生产默认）

## D2. UserProviderCredential 模型

```
UserProviderCredential: user FK, provider FK, label, encrypted_key,
                        is_active, last_verified_at,
                        UNIQUE(user, provider)
```

- 加密复用 `api_key_encrypted` 同款字段实现（部署主密钥对称加密，Fernet/AES-GCM 看现有实现——`dvadmin/utils` 已有加密字段基类则直接继承）
- 序列化器三态：写（POST/PUT 接收明文 Key）、读（`key_last4` + label，永不回明文）、校验（`POST .../verify/` 发一次最小请求，写 `last_verified_at`）
- **属主解析**：`resolve_credential(user, provider)` —— `UserProviderCredential(user=属主, provider, is_active=True)`；属主无凭证 → None（该节点降级跳过）
- 凭证属用户个人（不是剧资源）：属主也不能读成员的凭证——凭证表与成员表无关联，解析链只看属主（决策 3）

## D3. AIProvider 语义拆分（目录 + 平台 Key 可选）

- `api_key_encrypted` → nullable，重命名语义为"平台 Key"（字段名不动，避免全仓改写；serializer/help_text 语义标注）
- 新增 `visibility ∈ {platform, custom}`：`platform` = 平台内置（管理员配置，可白名单内网）；`custom` = 用户自建（仅公网 HTTPS + 无平台 Key）
- 自定义行的创建权限：已认证用户（限 `visibility=custom`）；平台行：管理员
- `provider_type=openai_compatible` 适配器复用现有 openai 适配器（`adapter_type` 已自由）

**为什么不拆两张表**：目录字段（地址/适配器/计价）完全同构，一张表 + visibility 比两张表少一套序列化器/路由；拆表的唯一收益是"平台行不可被用户改"，用行级权限即可表达。

## D4. 渠道解析链与降级节点标注

- `AIModel` 增加 `source ∈ {platform, credential}` 等价表达（或由 provider.visibility 推导——**采用推导**，不加冗余字段）：解析配方降级链节点时，`provider.visibility=platform` → 平台 Key；`custom + owner credential` → 属主凭证
- 节点标注"平台模型 / 我的渠道"：降级链解析结果（`build_vision_chain` 类似物）序列化时带 `source` 字段
- 属主无凭证的 custom 节点：降级链既有跳过逻辑复用（节点不可用 → 下一节点），不新增失败态

## D5. 服务费埋点

- `SERVICE_FEE_PER_CALL`（int 分，默认 0）进 settings + env.example
- 属主凭证路由的每次成功调用 emit `service_fee` 事件（amount = 配置值）；计费变更消费此事件落流水
- 不在本变更实现扣费/流水表——纯事件埋点，`openspec` 层面属计费能力的前置数据源

## D6. 中间态行为（压测缺口 B6/决策 4 的执行面）

| 情形 | 行为 |
|---|---|
| 供应商目录行下架/停用（is_active=false） | 降级链解析时节点不可用 → 跳过（既有语义） |
| 凭证被删/停用 | 同上：custom 节点无凭证 → 跳过 |
| 平台模型改价 | 调用时读现价（快照属计费变更范畴，此处不定义） |
| 凭证 Key 失效（401） | `verify` 端点可检出；调用失败走降级链既有重试/降级 |

## Decisions

| # | 决策 | 理由 |
|---|---|---|
| D1 | 出站统一入口 `safe_request/safe_stream` | 10 处调用点逐处改必漏；统一入口一次覆盖校验+重定向+peer |
| D2 | 凭证表 UNIQUE(user, provider) + label | 多 Key 同供应商暂不做（YAGNI）；label 仅展示用 |
| D3 | 一张表 + visibility 行级权限 | 字段同构；拆表收益用行级权限即可表达 |
| D4 | source 由 provider.visibility 推导 | 冗余字段会漂移 |
| D5 | 服务费只埋事件 | 决策 18：管道先建、定价后调 |
| D6 | 下架/停用统一走"节点不可用跳过" | 复用降级链既有语义，零新增状态 |

## Migration / Rollout

- 迁移：`api_key_encrypted` nullable + UserProviderCredential 建表；无数据回填（平台 Key 留在原字段）
- 出站统一入口可独立先行（纯安全收紧，无 schema 依赖）——若成员变更延迟，本变更的 D1 可单独摘出先行实施
- 回滚：visibility/custom 行删除即回到"平台供应商单轨"；凭证表独立，回滚不牵连

## Testing

- `test_credentials.py`：CRUD/末4位回显/verify/属主解析/属主无凭证跳过
- `test_url_safety_egress.py`：safe_request 重定向逐跳（302→内网拒）、peer 校验、白名单豁免、流式路径
- 适配器回归：mock 服务器 host 进测试白名单后全部既有用例不动
