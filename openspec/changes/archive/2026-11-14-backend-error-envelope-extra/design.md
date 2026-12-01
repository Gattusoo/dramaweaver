# Design

## Context

`CustomJSONRenderer._wrap`（`dvadmin/utils/renderers.py`）当前错误分支：

```python
if status_code >= 400:
    code = getattr(response, "business_code", None) or _http_status_to_code(status_code)
    if isinstance(data, dict) and "detail" in data:
        msg = data["detail"]
        payload = {"code": code, "msg": msg, "data": None}
        if isinstance(data, dict) and "request_id" in data:
            payload["data"] = {"request_id": data["request_id"]}
        return payload
    # 无 detail：视为字段校验错误，原字典放进 data.errors
    msg = "参数校验失败"
    return {"code": CODE_BAD_REQUEST, "msg": msg, "data": {"errors": data}}
```

带 `detail` 的错误一律被压成三键信封，视图特意放进响应体的业务字段（提案 `status`、记忆 `content/revision`、`budget_exceeded` 的 `code`）全部被丢弃。

## Goals / Non-Goals

**Goals**
- 含 `detail` 的错误体：附加业务字段原样透传到信封顶层
- 与信封固定键（`code`/`msg`/`data`）冲突的附加字段被跳过，信封语义不被覆盖
- 既有仅返回 `{detail}` 的接口输出**逐字节不变**

**Non-Goals**
- 不改成功/分页/无 detail 错误分支
- 不引入"附加字段白名单"——调用方按需自带，渲染器不感知具体业务
- 不改前端任何代码（前端仓库另有跟进任务）

## Decisions

### D1. 透传策略：顶层附加字段直接并入信封（而非塞进 data）

备选是 `{code, msg, data: {**附加字段}}`，即把附加字段挂进 `data`。不选它：

- 前端 `client.ts` 的 `normalizeEnvelopeError` 已经是 `{detail: msg, ...data}`——附加字段放 `data` 里前端也能解出来。但错误体语义上这些字段是"与 detail 平级的业务事实"（提案最新状态、记忆最新版本），不是"错误载荷"；放顶层与后端视图代码的心智模型一致（`Response({detail, status})` 长什么样，客户端就收到什么）。
- 5xx 的 `data` 已被 `request_id` 分支占用为对象，顶层附加字段不需要跟它抢位置，两个机制互不干扰。

### D2. 冲突处理：跳过冲突键，信封三键优先

若视图返回 `{detail, code: "budget_exceeded"}`——注意 `code` 键与信封业务码键名相同——透传会覆盖信封的数字 `code`（4000/4090/…），破坏"业务错误码"契约与前端 `isEnvelope` 识别。因此冲突键直接跳过。

后果：`budget_exceeded` 这类语义标记**不能再用 `code` 当键名**，后端调用方应改用不冲突的键（如 `reason: "budget_exceeded"`）或复用 `msg` 文案。这正是把冲突键跳过而非覆盖的原因之一——宁可少透传一个键，也不让业务错误码失真。

### D3. 兼容性：仅 detail 的错误输出不变

只返回 `{detail}` 的接口没有附加字段可透传，包装结果与现行输出完全一致（`{code, msg, data: None}`）；5xx request_id 分支保持原逻辑。无回归面。

## Risks / Trade-offs

- **附加字段可能含敏感信息**：视图作者自行决定放什么，渲染器不区分。缓解：这是既有模式（无 detail 分支本来就把整个 data 塞进 `data.errors`），责任在调用方；本变更只为"带 detail 的错误"恢复同样的自由度。
- **信封顶层键集合不再封闭**：前端 `isEnvelope` 按 `code:number + msg:string` 判定，不要求键封闭，无影响。TypeScript 侧若对错误体做了严格 excess-property 检查需留意（当前 `client.ts` 的 `normalizeEnvelopeError` 返回 `Record<string, unknown>` 展开，兼容）。

## Migration Plan

1. 后端按 tasks.md 实现 + 渲染器单测（4 个场景）
2. 真实环境验证三处助手接口：apply 409 带 `status`、memory 409 带 `content/revision`、messages 409（预算）带 `reason`（或调用方选定的不冲突键）
3. 前端跟进（前端仓库）：MemoryPanel/ProposalCard/useAssistantSession 把"回查兜底"降级为"直接读错误体字段，缺失再回查"
