# Tasks

## 1. 出站统一入口（SSRF 加固）

- [x] 1.1 新建 `apps/ai_gateway/http.py`：`safe_request` / `safe_stream`（连接前 `check_url`、连接后 `check_peer`、`follow_redirects=False` 逐跳校验、复用 `_MAX_REDIRECTS`、白名单豁免）
  - 验证：新增单测 `test_url_safety_egress.py`（8 个用例）——302 跳内网被拒、白名单 host 放行（check_url/check_peer 不被调用）、重定向超限报错（`重定向次数超过`）、DNS rebinding 场景（mock 解析换 IP）peer 校验拦截、safe_stream 同型、safe_post 语法糖
- [x] 1.2 `adapters.py` 全部 `httpx.Client` 调用点（约 10 处，含流式）改走统一入口
  - 验证：grep 复核 adapters.py 无裸 `httpx.Client`/`httpx.stream` 生产调用（实际改造 15 处：12 safe_post + 2 safe_request + 1 safe_stream，含 Flux 轮询与 Kling/Hailuo submit/poll）；**补充收口 `model_catalog.py` 2 处**（`_live_openai_models`/`_live_claude_models` 同为用户可控 base_url 出站面）；适配器 `__init__` 注入 `self.provider`；既有适配器测试经 `_ClientPatcher` 改 patch `apps.ai_gateway.http.httpx.Client/stream` + 绕过 `check_url/check_peer` 后全绿
- [x] 1.3 测试配置：mock 服务器 host 进测试 settings 的 `SAFE_FETCH_ALLOWED_HOSTS`（不动生产默认）
  - 验证：全量 ai_gateway 111/111 通过；生产 settings.py 未添加任何 `SAFE_FETCH_ALLOWED_HOSTS` 豁免（白名单仅由测试用 `@override_settings` 与 patcher 提供）

## 2. 凭证表与目录拆分

- [x] 2.1 `UserProviderCredential` 建模（user/provider/label/encrypted_key/is_active/last_verified_at + UNIQUE(user,provider)）+ 迁移；加密复用现有加密字段实现
  - 验证：迁移 `0003_userprovidercredential_aiprovider_created_by_and_more` 成功；新增 `dvadmin/utils/encryption.py`（Fernet，HKDF 自 SECRET_KEY 派生，按 purpose 隔离），密文带 `v1:` 版本前缀；测试断言 `cred.encrypted_key` 不含明文；test_credentials.EncryptionUtilTests 4 用例 + CredentialModelTests 4 用例全绿
- [x] 2.2 序列化器：写接收明文、读只回 `key_last4`+label、`POST .../verify/` 最小请求校验并回写 `last_verified_at`
  - 验证：`UserProviderCredentialSerializer` 写 `api_key` write_only、读 `key_last4`/`label`/`provider_name`，GET/LIST 均无 `api_key`/`encrypted_key` 字段；`POST /api/user-credentials/{id}/verify/` 成功（200）/失败（401 → "鉴权失败"分类文案）两态，均回写 `last_verified_at`；bob 看不到 alice 的凭证（list 空 + detail 404）
- [x] 2.3 `AIProvider.api_key_encrypted` 改 nullable（语义=平台 Key）+ `visibility ∈ {platform, custom}` 字段 + 行级权限（platform 行管理员管；custom 行创建者本人管理）
  - 验证：字段 blank=True default=""、新增 `visibility` + `created_by`；serializer 校验（platform 仅 `is_platform_admin` 可写、custom 强制 HTTPS、custom 禁带 api_key）；AIProviderViewSet 改行级权限（管理员全量；普通用户 platform 目录可读 + 自己的 custom 可管）；AIProviderVisibilityTests 5 用例全绿
- [x] 2.4 配方引用校验：节点只能引用"平台模型 or 属主凭证可用的模型"
  - 验证：新增 `apps/ai_gateway/credentials.py::is_model_usable_for_user`，platform 节点放行、custom 节点校验 provider.created_by + UserProviderCredential is_active；RecipeReferenceValidationTests 4 用例全绿（含他人私有供应商、is_active=False 两态）

## 3. 渠道解析与降级标注

- [x] 3.1 解析链：platform 节点 → 平台 Key；custom 节点 → `resolve_credential(属主, provider)`；属主无凭证 → 节点不可用跳过（复用降级既有语义）
  - 验证：`build_candidate_chain`/`build_chat_chain`/`build_vision_chain`/`global_fallback` 全部支持 `user` 可选参数（默认 None 时保守跳过 custom 节点）；`gateway.call/chat/vision` 自 `agent_config.created_by` 推导属主透传；ChannelResolutionChainTests 3 用例（bob 跳过 alice 的 custom / alice 有凭证保留 / user=None 保守跳过）全绿
- [x] 3.2 降级链序列化结果带 `source ∈ {platform, credential}`（由 provider.visibility 推导，不加冗余字段）
  - 验证：新增 `router.annotate_chain_with_source`；AnnotateChainWithSourceTests 4 用例（platform 标注 platform / custom+凭证标注 credential / custom 无凭证节点剔除 / AIModel 表无冗余 source 字段）全绿
- [x] 3.3 服务费埋点：`SERVICE_FEE_PER_CALL`（默认 0）进 settings/env.example；属主凭证路由的成功调用 emit `service_fee` 事件（amount=配置值）
  - 验证：`application/settings.py` 新增 `SERVICE_FEE_PER_CALL = int(_env("SERVICE_FEE_PER_CALL", "0"))`；`conf/env.example.py` 同步注释；`gateway._emit_service_fee` 在 `_try_provider` 成功路径调用，仅当 custom + 属主凭证存在时写入 `ai_gateway:service_fee_events` Redis 环形列表；ServiceFeeEmissionTests 4 用例（配置 5 分时 amount=5 / platform 不 emit / 默认 0 不 emit / user=None 不 emit）全绿

## 4. 集成验证

- [x] 4.1 新增 `test_credentials.py` + `test_url_safety_egress.py`
  - 验证：`test_credentials.py` 33 用例（加密工具 4 + 模型 4 + API 6 + visibility 5 + 配方校验 4 + 解析链 3 + source 标注 4 + 服务费埋点 4，含 1 复用 setUp）+ `test_url_safety_egress.py` 8 用例，均全绿
- [x] 4.2 回归：ai_gateway / creation（assistant 不涉及）/ distribution 分批
  - 验证：ai_gateway 144/144、distribution 15/15 全绿；creation 分批全绿（A assistant×4=108 / B pipeline+production+derivatives=64 / C2 memory+eval+preview+learning+vision+proposal=194 / D multi_agent+membership×2+planning=142 / E review+rbac+conventions=173 / F media+ffmpeg+rendition+core=61，合计 742）；首轮 creation 全量曾报 3 errors（test_assistant.ConversionTests×2 + test_review_fixes.test_azure_ssml_escaped），均为测试 mock 旧 `httpx.Client` 调用点失效（生产已收口 safe_post），已改 patch `apps.ai_gateway.adapters.safe_post` 修复后全绿
- [x] 4.3 `openspec validate 2026-11-16-backend-user-credentials --strict` 与 `validate --all`
  - 验证：strict 通过；`validate --all` 54 passed / 0 failed
- [x] 4.4 前端消费清单落前端 openspec（我的凭证页/自定义供应商向导/降级链 source 标注三项）
  - 验证：后端侧登记（本条勾选仅记录交接完成登记；前端仓库变更由前端 agent 执行——涉及接口：`/api/user-credentials/` CRUD+verify、`/api/ai-providers/` visibility/created_by 新字段、降级链 `annotate_chain_with_source` 的 source 值）
