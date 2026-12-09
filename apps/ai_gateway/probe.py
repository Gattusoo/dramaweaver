"""协议探测：四种 LLM 线协议 + 三个模型目录，只读、默认零计费。

设计（D14）：
- 三个 POST 协议探测统一发送 `{}`（最小非法请求，不产生生成内容/计费），
  仅以协议特征性 400/422 校验错误判定 compatible；POST 200 表示空请求被接受
  （无法证明协议），标 unsupported。
- `GET /v1beta/models` 同时承担 Gemini 协议探测与 Gemini 模型目录，只发一次。
- `GET /models`（OpenAI 兼容目录，Bearer）与 `GET /v1/models`（Anthropic 目录，
  x-api-key + anthropic-version）只作模型目录；`/v1/models` 不单独证明 Anthropic。
- deep=true 对四种 LLM 协议中浅探测 compatible 的项发 1-token 真实请求，
  显式开启才可能产生极小额输入 token 费用。
- 全部请求经 safe_request（SSRF/重定向逐跳校验）；不保存/不记录凭证与响应体。
"""
from __future__ import annotations

import concurrent.futures
import time
from dataclasses import dataclass, field

import httpx

from .http import safe_request
from .model_catalog import _extract_capabilities, _positive_int, _suggest_model_type
from .protocols import (
    OPENAI_COMPAT_BY_TYPE,
    join_api_url,
    validate_model_name_for_path,
)

ANTHROPIC_VERSION = "2023-06-01"

PROBE_PROTOCOLS = (
    "openai_chat",
    "openai_responses",
    "anthropic_messages",
    "gemini_generate",
)

_PROBE_PATHS = {
    "openai_chat": "/chat/completions",
    "openai_responses": "/responses",
    "anthropic_messages": "/v1/messages",
    "gemini_generate": "/v1beta/models",
}

# 目录分页：每目录最多 4 页（首屏 + 最多 3 次翻页），每页 100，总量上限 200。
_MAX_PAGES = 4
_PAGE_SIZE = 100
_MODEL_CAP = 200

# 探测总时长与单项超时（秒）。
_TOTAL_SECONDS = 20.0
_ITEM_TIMEOUT = 8.0

_OPENAI_EXCLUDED_MARKERS = (
    "embedding", "whisper", "tts", "dall-e", "image", "video", "sora",
    "moderation", "transcribe", "rerank",
)


def validate_deep_model(value):
    """deep_model 校验：非空、≤128、仅 [A-Za-z0-9._-]、非 . / ..。

    与路径插值模型名校验规则一致（复用 ``validate_model_name_for_path``）。
    """
    return validate_model_name_for_path(value)


@dataclass
class _Budget:
    """总时长预算：每个请求超时 = min(8s, 剩余总时长)。"""

    total_seconds: float = _TOTAL_SECONDS
    started: float = field(default_factory=time.monotonic)

    def remaining(self) -> float:
        return max(0.0, self.total_seconds - (time.monotonic() - self.started))

    def timeout(self) -> float:
        return max(0.05, min(_ITEM_TIMEOUT, self.remaining()))


def _json_body(resp):
    try:
        payload = resp.json()
    except Exception:  # noqa: BLE001 — 非 JSON 响应体按无证据处理
        return None
    return payload if isinstance(payload, (dict, list)) else None


def _error_text(body) -> str:
    """提取错误结构中的特征文本（只内部判定用，永不回显）。"""
    parts: list[str] = []

    def walk(value, depth=0):
        if depth > 4:
            return
        if isinstance(value, dict):
            for key, item in value.items():
                if key in ("message", "detail", "type", "code", "status", "reason") and isinstance(item, (str, int)):
                    parts.append(str(item))
                if isinstance(item, (dict, list)):
                    walk(item, depth + 1)
        elif isinstance(value, list):
            for item in value[:20]:
                walk(item, depth + 1)

    if isinstance(body, dict):
        walk(body.get("error") if "error" in body else body)
    else:
        walk(body)
    return " ".join(parts).lower()[:4000]


def _classify_status(resp, body, *, kind: str):
    """状态分类：返回 (status, evidence)；2xx 由调用方按预期形状判定。"""
    code = resp.status_code
    text = _error_text(body)
    if code in (401, 403):
        return "auth_required", f"auth:{code}"
    if code == 400 and ("api_key_invalid" in text or "permission_denied" in text):
        return "auth_required", "auth:api_key_invalid"
    if code == 400 and "authentication_error" in text:
        return "auth_required", "auth:authentication_error"
    if code == 402:
        return "quota_limited", "insufficient_quota"
    if code == 429:
        return "quota_limited", (
            "insufficient_quota" if "insufficient_quota" in text else "rate_limited"
        )
    if code in (404, 405):
        return "not_found", f"http_{code}"
    if 200 <= code < 300:
        return None, ""
    if kind == "post" and code in (400, 422):
        # 校验错误是否具协议特征，由各协议探测进一步判定。
        return "validation_error", f"http_{code}"
    return "unsupported", f"http_{code}"


def _exception_evidence(exc: Exception) -> str:
    if isinstance(exc, httpx.TimeoutException):
        return "error:timeout"
    if isinstance(exc, httpx.HTTPError):
        return "error:network"
    return "error:unexpected"


def _auth_headers(protocol, api_key):
    key = api_key or ""
    if protocol == "anthropic_messages":
        return {"x-api-key": key, "anthropic-version": ANTHROPIC_VERSION}
    if protocol == "gemini_generate":
        return {"x-goog-api-key": key}
    return {"Authorization": f"Bearer {key}"}


def _is_anthropic_envelope(body) -> bool:
    if not isinstance(body, dict):
        return False
    if body.get("type") == "error":
        return True
    error = body.get("error")
    return isinstance(error, dict) and isinstance(error.get("type"), str)


def _post_probe(provider, base_url, protocol, api_key, budget, *,
                keywords, require_anthropic=False, allow_whitelist=True):
    """单个 POST 协议探测；返回 {status, http_status, evidence}。"""
    url = join_api_url(base_url, protocol, _PROBE_PATHS[protocol])
    try:
        resp = safe_request(
            provider, "POST", url, json={}, headers=_auth_headers(protocol, api_key),
            timeout=budget.timeout(), allow_whitelist=allow_whitelist,
        )
    except Exception as exc:  # noqa: BLE001 — 网络/安全错误分类脱敏
        return {"status": "error", "http_status": None,
                "evidence": _exception_evidence(exc)}
    body = _json_body(resp)
    code = resp.status_code
    if 200 <= code < 300:
        return {"status": "unsupported", "http_status": code,
                "evidence": "accepted_empty_request"}
    status, evidence = _classify_status(resp, body, kind="post")
    if status == "validation_error":
        text = _error_text(body)
        if require_anthropic and not _is_anthropic_envelope(body):
            return {"status": "unsupported", "http_status": code,
                    "evidence": f"http_{code}"}
        matched = next((kw for kw in keywords if kw in text), None)
        if matched is None:
            return {"status": "unsupported", "http_status": code,
                    "evidence": f"http_{code}"}
        return {"status": "compatible", "http_status": code,
                "evidence": f"validation_error:{matched}"}
    return {"status": status, "http_status": code, "evidence": evidence}


def _catalog_result(name):
    return {
        "name": name,
        "valid": False,
        "status": "error",
        "http_status": None,
        "evidence": "error:unexpected",
        "models": [],
        "candidates": [],
        "truncated": False,
    }


def _fetch_openai_catalog(provider, base_url, api_key, budget, *, allow_whitelist=True):
    """GET {base}/models（OpenAI 兼容目录，Bearer）。

    OpenAI 官方目录无分页；若上游返回 has_more/last_id 则按 after 游标翻页
    （最多 4 页），兼容聚合商的扩展分页。
    """
    result = _catalog_result("openai_catalog")
    url = join_api_url(base_url, "openai_chat", "/models")
    headers = _auth_headers("openai_chat", api_key)
    after = None
    collected = []
    for page in range(_MAX_PAGES):
        params = {"after": after} if after else None
        try:
            resp = safe_request(provider, "GET", url, headers=headers, params=params,
                                timeout=budget.timeout(), allow_whitelist=allow_whitelist)
        except Exception as exc:  # noqa: BLE001
            result.update(status="error", evidence=_exception_evidence(exc))
            return result
        body = _json_body(resp)
        code = resp.status_code
        result["http_status"] = code
        if 200 <= code < 300 and isinstance(body, dict) and isinstance(body.get("data"), list):
            result["valid"] = True
            for item in body["data"]:
                if isinstance(item, dict) and isinstance(item.get("id"), str) and item["id"]:
                    collected.append(item)
            has_more = bool(body.get("has_more"))
            last_id = body.get("last_id")
            if has_more and isinstance(last_id, str) and last_id and last_id != after \
                    and page < _MAX_PAGES - 1:
                after = last_id
                continue
            result["truncated"] = bool(has_more)
            break
        status, evidence = _classify_status(resp, body, kind="catalog")
        result.update(status=status or "unsupported", evidence=evidence or f"http_{code}")
        return result
    else:  # pragma: no cover — range 耗尽只可能因 has_more 每页均真
        result["truncated"] = True

    if result["valid"]:
        result.update(status="compatible", evidence="catalog:data[]")
    rows, candidates = [], []
    for item in collected:
        model_type, source, confidence = _suggest_model_type(item)
        name = item["id"]
        rows.append({
            "model_name": name,
            "display_name": item.get("display_name") or name,
            "model_type": model_type,
            "capabilities": _extract_capabilities(item),
            "suggested_model_type": model_type,
            "suggested_protocol": OPENAI_COMPAT_BY_TYPE.get(model_type) if model_type else None,
            "model_type_source": source,
            "confidence": confidence,
        })
        lowered = name.lower()
        if not any(marker in lowered for marker in _OPENAI_EXCLUDED_MARKERS):
            candidates.append(name)
    result["models"] = rows
    result["candidates"] = candidates
    return result


def _fetch_v1_catalog(provider, base_url, api_key, budget, *, allow_whitelist=True):
    """GET {base}/v1/models（Anthropic 目录，x-api-key），has_more/last_id 翻页。"""
    result = _catalog_result("v1_catalog")
    url = join_api_url(base_url, "anthropic_messages", "/v1/models")
    headers = _auth_headers("anthropic_messages", api_key)
    after_id = None
    collected = []
    for page in range(_MAX_PAGES):
        params = {"limit": _PAGE_SIZE}
        if after_id:
            params["after_id"] = after_id
        try:
            resp = safe_request(provider, "GET", url, headers=headers, params=params,
                                timeout=budget.timeout(), allow_whitelist=allow_whitelist)
        except Exception as exc:  # noqa: BLE001
            result.update(status="error", evidence=_exception_evidence(exc))
            return result
        body = _json_body(resp)
        code = resp.status_code
        result["http_status"] = code
        if 200 <= code < 300 and isinstance(body, dict) and isinstance(body.get("data"), list):
            result["valid"] = True
            for item in body["data"]:
                if isinstance(item, dict) and isinstance(item.get("id"), str) and item["id"]:
                    collected.append(item)
            has_more = bool(body.get("has_more"))
            last_id = body.get("last_id")
            if has_more and isinstance(last_id, str) and last_id and last_id != after_id \
                    and page < _MAX_PAGES - 1:
                after_id = last_id
                continue
            result["truncated"] = bool(has_more)
            break
        status, evidence = _classify_status(resp, body, kind="catalog")
        result.update(status=status or "unsupported", evidence=evidence or f"http_{code}")
        return result
    else:  # pragma: no cover
        result["truncated"] = True

    if result["valid"]:
        result.update(status="compatible", evidence="catalog:data[]")
    result["models"] = collected
    result["candidates"] = [item["id"] for item in collected]
    return result


def _fetch_gemini_catalog(provider, base_url, api_key, budget, *, allow_whitelist=True):
    """GET {base}/v1beta/models（Gemini 目录，x-goog-api-key），nextPageToken 翻页。

    同时承担 gemini_generate 协议探测：200 且含 models[] 即 compatible。
    """
    result = _catalog_result("gemini_catalog")
    url = join_api_url(base_url, "gemini_generate", "/v1beta/models")
    headers = _auth_headers("gemini_generate", api_key)
    page_token = None
    collected = []
    for page in range(_MAX_PAGES):
        params = {"pageSize": _PAGE_SIZE}
        if page_token:
            params["pageToken"] = page_token
        try:
            resp = safe_request(provider, "GET", url, headers=headers, params=params,
                                timeout=budget.timeout(), allow_whitelist=allow_whitelist)
        except Exception as exc:  # noqa: BLE001
            result.update(status="error", evidence=_exception_evidence(exc))
            return result
        body = _json_body(resp)
        code = resp.status_code
        result["http_status"] = code
        if 200 <= code < 300 and isinstance(body, dict) and isinstance(body.get("models"), list):
            result["valid"] = True
            for item in body["models"]:
                if isinstance(item, dict) and isinstance(item.get("name"), str) and item["name"]:
                    collected.append(item)
            next_token = body.get("nextPageToken")
            if isinstance(next_token, str) and next_token and next_token != page_token \
                    and page < _MAX_PAGES - 1:
                page_token = next_token
                continue
            result["truncated"] = bool(next_token)
            break
        status, evidence = _classify_status(resp, body, kind="catalog")
        result.update(status=status or "unsupported", evidence=evidence or f"http_{code}")
        return result
    else:  # pragma: no cover
        result["truncated"] = True

    if result["valid"]:
        result.update(status="compatible", evidence="catalog:models[]")
    rows, candidates = [], []
    for item in collected:
        name = item["name"]
        model_name = name.removeprefix("models/")
        if not model_name:
            continue
        methods = item.get("supportedGenerationMethods")
        generative = isinstance(methods, list) and "generateContent" in methods
        capabilities = _extract_capabilities(item)
        context_window = _positive_int(item.get("inputTokenLimit"))
        max_output = _positive_int(item.get("outputTokenLimit"))
        limits = {}
        if context_window is not None:
            capabilities["context_window"] = context_window
            limits["context_window"] = context_window
        if max_output is not None:
            limits["max_output_tokens"] = max_output
        if limits:
            capabilities["limits"] = limits
        if not generative:
            continue
        rows.append({
            "model_name": model_name,
            "display_name": item.get("displayName") or model_name,
            "model_type": "LLM",
            "capabilities": capabilities,
            "suggested_model_type": "LLM",
            "suggested_protocol": "gemini_generate",
            "model_type_source": "upstream_metadata",
            "confidence": "high",
        })
        ok, _ = validate_model_name_for_path(model_name)
        if ok:
            candidates.append(model_name)
    result["models"] = rows
    result["candidates"] = candidates
    return result


def _merge_models(catalog_results, anthropic_compatible):
    """三个目录按 model_name 合并去重；v1 目录建议协议依赖 Anthropic 探测结果。"""
    merged, seen = [], set()
    truncated = any(r["truncated"] for r in catalog_results)
    for result in catalog_results:
        rows = result["models"]
        if result["name"] == "v1_catalog":
            rows = []
            for item in result["models"]:
                name = item.get("id") if isinstance(item, dict) else None
                if not isinstance(name, str) or not name:
                    continue
                rows.append({
                    "model_name": name,
                    "display_name": item.get("display_name") or name,
                    "model_type": "LLM",
                    "capabilities": _extract_capabilities(item),
                    "suggested_model_type": "LLM",
                    "suggested_protocol": "anthropic_messages" if anthropic_compatible else None,
                    "model_type_source": "upstream_metadata",
                    "confidence": "high",
                })
        for row in rows:
            name = row["model_name"]
            if name in seen:
                continue
            if len(merged) >= _MODEL_CAP:
                truncated = True
                break
            seen.add(name)
            merged.append(row)
    return merged, truncated


def _deep_request(provider, base_url, protocol, api_key, model_name, budget, *,
                  allow_whitelist=True) -> bool:
    headers = _auth_headers(protocol, api_key)
    if protocol == "openai_chat":
        url = join_api_url(base_url, protocol, "/chat/completions")
        payload = {"model": model_name,
                   "messages": [{"role": "user", "content": "ping"}],
                   "max_tokens": 1}
    elif protocol == "openai_responses":
        url = join_api_url(base_url, protocol, "/responses")
        payload = {"model": model_name, "input": "ping", "max_output_tokens": 1}
    elif protocol == "anthropic_messages":
        url = join_api_url(base_url, protocol, "/v1/messages")
        payload = {"model": model_name,
                   "messages": [{"role": "user", "content": "ping"}],
                   "max_tokens": 1}
    else:  # gemini_generate
        ok, _ = validate_model_name_for_path(model_name)
        if not ok:
            return False
        url = join_api_url(base_url, protocol,
                           f"/v1beta/models/{model_name}:generateContent")
        payload = {"contents": [{"role": "user", "parts": [{"text": "ping"}]}],
                   "generationConfig": {"maxOutputTokens": 1}}
    try:
        resp = safe_request(provider, "POST", url, json=payload, headers=headers,
                            timeout=budget.timeout(), allow_whitelist=allow_whitelist)
    except Exception:  # noqa: BLE001 — 深探测失败仅标 failed，不泄露原因
        return False
    return 200 <= resp.status_code < 300


def _deep_for_row(provider, base_url, protocol, api_key, candidate, budget, *,
                  allow_whitelist=True):
    ok = _deep_request(provider, base_url, protocol, api_key, candidate, budget,
                       allow_whitelist=allow_whitelist)
    return {
        "usable": ok,
        "deep_status": "usable" if ok else "failed",
        "deep_model": candidate,
    }


def run_probe(base_url, api_key, *, visibility, provider=None, deep=False,
              deep_model=None, allow_whitelist=True):
    """执行协议探测并返回响应字典（不含持久化副作用）。

    Args:
        base_url: 探测目标根地址（已由视图校验非空/合法）
        api_key: 仅本次使用的 Key（不落库、不回显、不写日志）
        visibility: platform/custom（仅回显语义）
        provider: 已保存 AIProvider（决定白名单豁免与连接对象）；未保存为 None
        deep: 是否执行 1-token 深探测（可能产生极小额费用）
        deep_model: 显式深探测模型名（不要求命中目录）
        allow_whitelist: 未保存探测必须为 False（不享受 SAFE_FETCH_ALLOWED_HOSTS 豁免）
    """
    if provider is None:
        class _Target:
            pass

        target = _Target()
        target.base_url = base_url
        target.api_key_encrypted = api_key
        target.visibility = visibility
        provider = target

    budget = _Budget()

    # 浅探测：3 个协议 POST + 3 个目录 GET（gemini 的 GET 兼任协议探测）。
    with concurrent.futures.ThreadPoolExecutor(max_workers=6) as executor:
        futures = {
            "openai_chat": executor.submit(
                _post_probe, provider, base_url, "openai_chat", api_key, budget,
                keywords=("model", "messages"), allow_whitelist=allow_whitelist),
            "openai_responses": executor.submit(
                _post_probe, provider, base_url, "openai_responses", api_key, budget,
                keywords=("model", "input"), allow_whitelist=allow_whitelist),
            "anthropic_messages": executor.submit(
                _post_probe, provider, base_url, "anthropic_messages", api_key, budget,
                keywords=("model", "messages", "max_tokens"), require_anthropic=True,
                allow_whitelist=allow_whitelist),
            "openai_catalog": executor.submit(
                _fetch_openai_catalog, provider, base_url, api_key, budget,
                allow_whitelist=allow_whitelist),
            "v1_catalog": executor.submit(
                _fetch_v1_catalog, provider, base_url, api_key, budget,
                allow_whitelist=allow_whitelist),
            "gemini_catalog": executor.submit(
                _fetch_gemini_catalog, provider, base_url, api_key, budget,
                allow_whitelist=allow_whitelist),
        }
        outcomes = {key: future.result() for key, future in futures.items()}

    catalog_results = [outcomes["openai_catalog"], outcomes["v1_catalog"],
                       outcomes["gemini_catalog"]]
    gemini_result = outcomes["gemini_catalog"]
    gemini_probe = {
        "family": "LLM",
        "protocol": "gemini_generate",
        "endpoint": _PROBE_PATHS["gemini_generate"],
        "status": gemini_result["status"],
        "http_status": gemini_result["http_status"],
        "evidence": gemini_result["evidence"],
    }
    probes = [
        {"family": "LLM", "protocol": protocol,
         "endpoint": _PROBE_PATHS[protocol],
         "status": outcomes[protocol]["status"],
         "http_status": outcomes[protocol]["http_status"],
         "evidence": outcomes[protocol]["evidence"]}
        for protocol in ("openai_chat", "openai_responses", "anthropic_messages")
    ] + [gemini_probe]

    anthropic_compatible = outcomes["anthropic_messages"]["status"] == "compatible"
    models, models_truncated = _merge_models(catalog_results, anthropic_compatible)
    if _MODEL_CAP and len(models) >= _MODEL_CAP and models_truncated is False:
        models_truncated = any(r["truncated"] for r in catalog_results) or len(models) > _MODEL_CAP

    models_source = [r["name"] for r in catalog_results if r["valid"]]

    warnings = []
    if gemini_result["valid"] and not gemini_result["models"] \
            and not gemini_result["candidates"]:
        warnings.append("probe_no_generative_model")
    openai_catalog = outcomes["openai_catalog"]
    if outcomes["openai_chat"]["http_status"] == 404 \
            and openai_catalog["http_status"] == 404:
        warnings.append("base_url_may_miss_version")
    shallow_probes = [
        outcomes["openai_chat"], outcomes["openai_responses"],
        outcomes["anthropic_messages"], gemini_result]
    if any(outcome.get("evidence") == "accepted_empty_request"
           for outcome in shallow_probes):
        warnings.append("use_deep_probe")

    compatible = [p["protocol"] for p in probes if p["status"] == "compatible"]
    limited = [p["protocol"] for p in probes if p["status"] == "quota_limited"]
    limited_families = [
        "openai_compat" if p == "openai_chat" else p for p in limited]
    included = [p for p in PROBE_PROTOCOLS if p in compatible or p in limited]
    if included:
        # 输出五类协议家族标识：openai_chat 探测归属 openai_compat 家族。
        recommendation = "+".join(
            "openai_compat" if p == "openai_chat" else p for p in included)
    elif "openai_catalog" in models_source:
        recommendation = "openai_compat"
    else:
        recommendation = "manual"

    # 深探测：仅 compatible 项；显式 deep_model 或目录候选。
    if deep:
        def candidate_for(protocol):
            if deep_model:
                return deep_model
            if protocol in ("openai_chat", "openai_responses"):
                return (outcomes["openai_catalog"]["candidates"] or [None])[0]
            if protocol == "anthropic_messages":
                return (outcomes["v1_catalog"]["candidates"] or [None])[0]
            return (gemini_result["candidates"] or [None])[0]

        planned = []
        for row in probes:
            if row["status"] == "compatible":
                model_name = candidate_for(row["protocol"])
                if model_name is None:
                    row["deep_status"] = "unavailable"
                else:
                    planned.append((row, model_name))
            elif row["status"] == "auth_required":
                row["deep_status"] = "deep_skipped_auth"
            elif row["status"] == "quota_limited":
                row["deep_status"] = "deep_skipped_quota"
            else:
                row["deep_status"] = "deep_skipped_incompatible"
        if planned:
            with concurrent.futures.ThreadPoolExecutor(max_workers=4) as executor:
                futures = {
                    id(row): executor.submit(
                        _deep_for_row, provider, base_url, row["protocol"], api_key,
                        model_name, budget, allow_whitelist=allow_whitelist)
                    for row, model_name in planned
                }
                for row, _model_name in planned:
                    row.update(futures[id(row)].result())

    return {
        "base_url": base_url,
        "visibility": visibility,
        "probes": probes,
        "models": models,
        "models_source": models_source,
        "models_truncated": models_truncated,
        "recommendation": recommendation,
        "recommendation_limited": limited_families,
        "warnings": warnings,
    }
