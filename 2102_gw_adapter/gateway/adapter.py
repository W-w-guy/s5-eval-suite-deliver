# -*- coding: utf-8 -*-
"""厂商适配器：把多家 OpenAI 兼容接口的差异归一为统一结构。

对外只有三件事（工单原文的抽象）：
    async chat(req)   -> GwResponse
    async stream(req) -> AsyncIterator[GwChunk]
    health()          -> bool

其余（字段路径、finish_reason 取值、错误体结构、usage 位置、超时）全部由
config/gw_quirks.yaml 描述，新增一家厂商不改这里的代码。

关于测试注入：OpenAICompatibleAdapter 接受可选的 transport（httpx.AsyncBaseTransport）。
生产环境不传，走真实网络；测试传 httpx.MockTransport 喂 fixture。
这样 AC1 的「3 套 fixture 经适配器归一」是**真的走适配器代码路径**，
而不是绕过 adapter 直接调归一函数。
"""
from __future__ import annotations

import json
from typing import AsyncIterator, Protocol, runtime_checkable

import httpx

from . import tokenizer
from .quirks import VendorQuirks, dig
from .types import (GwChunk, GwError, GwRequest, GwResponse, Usage)


@runtime_checkable
class ProviderAdapter(Protocol):
    """适配器抽象。任何人都可以按这个协议实现别家非兼容接口的适配器。"""

    vendor: str

    async def chat(self, req: GwRequest) -> GwResponse: ...

    async def stream(self, req: GwRequest) -> AsyncIterator[GwChunk]: ...

    async def health(self) -> bool: ...


class OpenAICompatibleAdapter:
    """通用 OpenAI 兼容适配器。差异全部来自 quirks 配置。"""

    def __init__(self, quirks: VendorQuirks,
                 transport: httpx.AsyncBaseTransport | None = None,
                 client: httpx.AsyncClient | None = None):
        self.quirks = quirks
        self.vendor = quirks.name
        self._transport = transport
        self._client = client
        self._owns_client = client is None

    # --- 客户端 -------------------------------------------------------------
    def _make_client(self) -> httpx.AsyncClient:
        """按厂商配置建客户端：连接池上限与超时都取自 quirks。"""
        if self._client is not None:
            return self._client
        pool = self.quirks.pool or {}
        timeout = self.quirks.timeout or {}
        limits = httpx.Limits(
            max_connections=int(pool.get("max_connections", 20)),
            max_keepalive_connections=int(pool.get("max_keepalive_connections", 10)),
            keepalive_expiry=float(pool.get("keepalive_expiry_s", 30.0)),
        )
        t = httpx.Timeout(
            connect=float(timeout.get("connect_s", 3.0)),
            read=float(timeout.get("read_s", 60.0)),
            write=float(timeout.get("write_s", 10.0)),
            pool=float(timeout.get("pool_s", 10.0)),
        )
        self._client = httpx.AsyncClient(
            base_url=self.quirks.base_url, limits=limits, timeout=t,
            transport=self._transport, headers={"Content-Type": "application/json"})
        return self._client

    async def aclose(self) -> None:
        if self._own_client() and self._client is not None:
            await self._client.aclose()
            self._client = None

    def _own_client(self) -> bool:
        return self._owns_client

    # --- response_format 降级 ----------------------------------------------
    def decide_response_format(self, req: GwRequest) -> tuple[str | None, bool]:
        """决定实际要发的 response_format，以及是否需要在 system 注入 schema。

        降级链（这是工单点名要的行为）：
            json_schema 原生支持        -> ("json_schema", False)
            支持 json_object            -> ("json_object", True)
            什么都不支持                -> (None, True)     仅靠提示词约束
        返回 (实际格式, 是否注入 schema 到 system)。
        """
        want = req.response_format
        if not want:
            return None, False
        if want == "json_schema":
            if self.quirks.supports_json_schema() and req.json_schema:
                return "json_schema", False
            if self.quirks.supports_json_object():
                return "json_object", True
            return None, True
        if want == "json_object":
            if self.quirks.supports_json_object():
                return "json_object", False
            return None, True
        raise GwError("BAD_REQUEST", "未知的 response_format：%r" % (want,),
                      vendor=self.vendor)

    def _inject_schema_hint(self, messages: list[dict], schema: dict) -> list[dict]:
        """把 schema 注入 system 提示。不修改调用方传入的列表。"""
        hint = ("\n\n你必须只输出符合下列 JSON Schema 的 JSON，不要输出任何其它文字：\n"
                + json.dumps(schema, ensure_ascii=False, separators=(",", ":")))
        out = [dict(m) for m in messages]
        for m in out:
            if m.get("role") == "system":
                m["content"] = (m.get("content") or "") + hint
                return out
        out.insert(0, {"role": "system", "content": hint.strip()})
        return out

    def build_body(self, req: GwRequest, stream: bool = False) -> dict:
        """构造发往厂商的请求体。"""
        fmt, inject = self.decide_response_format(req)
        msgs = [{"role": m.role, "content": m.content} for m in req.messages]
        if inject and req.json_schema:
            msgs = self._inject_schema_hint(msgs, req.json_schema)
        body: dict = {"model": req.model, "messages": msgs,
                      "temperature": req.temperature}
        if req.max_tokens is not None:
            body["max_tokens"] = int(req.max_tokens)
        if stream:
            body["stream"] = True
        if fmt == "json_schema":
            body["response_format"] = {"type": "json_schema",
                                       "json_schema": req.json_schema}
        elif fmt == "json_object":
            # 降级为 json_object 时，按 OpenAI 约定必须提示模型输出 json
            body["response_format"] = {"type": "json_object"}
            if req.json_schema and not inject:
                msgs = self._inject_schema_hint(msgs, req.json_schema)
                body["messages"] = msgs
        if req.extra:
            body.update(req.extra)
        return body

    # --- 错误归一 -----------------------------------------------------------
    def _raise_from_http(self, status: int, body, raw_text: str = "") -> None:
        """把各家不同结构的错误体归一成 GwError。"""
        if self.quirks.is_content_filtered(status, body):
            raise GwError("CONTENT_FILTERED",
                          self.quirks.extract_error_message(body) or "内容被安全策略拦截",
                          vendor=self.vendor,
                          vendor_code=self.quirks.extract_error_code(body),
                          status=status, raw=body)
        vendor_code = self.quirks.extract_error_code(body)
        code = self.quirks.map_error_code(vendor_code)
        if status == 401 or status == 403:
            code = "AUTH_FAILED"
        elif status == 429:
            code = "RATE_LIMITED"
        elif status == 408:
            code = "TIMEOUT"
        elif 400 <= status < 500 and code == "UPSTREAM_ERROR":
            code = "BAD_REQUEST"
        msg = (self.quirks.extract_error_message(body)
               or (raw_text or "")[:200] or "上游返回 HTTP %d" % status)
        raise GwError(code, msg, vendor=self.vendor, vendor_code=vendor_code,
                      status=status, raw=body)

    def _parse_body(self, resp: httpx.Response):
        text = resp.text or ""
        try:
            return json.loads(text) if text else {}
        except json.JSONDecodeError:
            return {"__unparsed__": text[:500]}

    # --- 归一 ---------------------------------------------------------------
    def normalize(self, body: dict, request_messages=None) -> GwResponse:
        """把厂商响应体归一成 GwResponse。这是 AC1/AC2/AC3 的落点。"""
        q = self.quirks
        content = q.extract_content(body)
        vendor_finish = q.extract_finish_reason(body)
        finish = q.normalized_finish_reason(vendor_finish)

        # usage：厂商给了就用，没给（或给了但字段缺失）就本地估算并标记
        usage_path = q.usage_path or {}
        p = dig(body, usage_path.get("prompt", ""))
        c = dig(body, usage_path.get("completion", ""))
        t = dig(body, usage_path.get("total", ""))
        if isinstance(p, int) and isinstance(c, int):
            usage = Usage(prompt_tokens=p, completion_tokens=c,
                          total_tokens=int(t) if isinstance(t, int) else p + c,
                          estimated=False)
        else:
            ep, ec, et = tokenizer.estimate_usage(request_messages or [], content)
            usage = Usage(prompt_tokens=ep, completion_tokens=ec,
                          total_tokens=et, estimated=True)

        return GwResponse(
            text=content,
            finish_reason=finish,               # type: ignore[arg-type]
            usage=usage,
            model=q.extract_model(body) or "",
            vendor=self.vendor,
            vendor_finish_reason="" if vendor_finish is None else str(vendor_finish),
            raw=body,
        )

    # --- chat ---------------------------------------------------------------
    async def chat(self, req: GwRequest) -> GwResponse:
        client = self._make_client()
        body = self.build_body(req, stream=False)
        try:
            resp = await client.post("/chat/completions", json=body)
        except httpx.TimeoutException as e:
            raise GwError("TIMEOUT", "请求超时：%s" % str(e)[:120],
                          vendor=self.vendor) from e
        except httpx.HTTPError as e:
            raise GwError("UPSTREAM_ERROR", "网络错误：%s" % str(e)[:120],
                          vendor=self.vendor) from e
        parsed = self._parse_body(resp)
        if resp.status_code >= 400:
            self._raise_from_http(resp.status_code, parsed, resp.text)
        # 有的厂商用 200 + success:false 表示失败（gamma 就是这样）
        if self.quirks.is_content_filtered(resp.status_code, parsed):
            self._raise_from_http(resp.status_code, parsed, resp.text)
        if parsed.get("success") is False:
            self._raise_from_http(resp.status_code, parsed, resp.text)
        msgs = [{"role": m.role, "content": m.content} for m in req.messages]
        return self.normalize(parsed, msgs)

    # --- stream -------------------------------------------------------------
    async def stream(self, req: GwRequest) -> AsyncIterator[GwChunk]:
        """逐分片产出。厂商的 SSE 差异（data: 前缀、[DONE]）在这里被抹平。"""
        client = self._make_client()
        body = self.build_body(req, stream=True)
        index = 0
        try:
            async with client.stream("POST", "/chat/completions", json=body) as resp:
                if resp.status_code >= 400:
                    raw = await resp.aread()
                    parsed = self._parse_body(
                        httpx.Response(resp.status_code, content=raw))
                    self._raise_from_http(resp.status_code, parsed, raw.decode("utf-8", "replace"))
                async for line in resp.aiter_lines():
                    if not line or not line.startswith("data:"):
                        continue
                    payload = line[5:].strip()
                    if payload == "[DONE]":
                        break
                    try:
                        obj = json.loads(payload)
                    except json.JSONDecodeError:
                        continue
                    content, finish_raw = self._chunk_parts(obj)
                    if content == "" and finish_raw is None:
                        continue
                    yield GwChunk(delta=content,
                                  finish_reason=(self.quirks.normalized_finish_reason(finish_raw)
                                                 if finish_raw is not None else None),
                                  index=index)
                    index += 1
        except httpx.TimeoutException as e:
            raise GwError("TIMEOUT", "流式读超时：%s" % str(e)[:120],
                          vendor=self.vendor) from e
        except httpx.HTTPError as e:
            raise GwError("UPSTREAM_ERROR", "流式网络错误：%s" % str(e)[:120],
                          vendor=self.vendor) from e

    def _chunk_parts(self, obj: dict):
        """从一个 SSE 分片里取 (增量文本, 原始 finish_reason)。

        流式分片的结构同样按厂商配置取——gamma 的增量在 result.delta 下。
        """
        q = self.quirks
        # 优先用配置里的流式路径；没配就退回非流式路径的父级
        content_path = q.response_path.get("stream_content") or "choices.0.delta.content"
        finish_path = q.response_path.get("stream_finish_reason") or "choices.0.finish_reason"
        return (dig(obj, content_path) or ""), dig(obj, finish_path)

    # --- health -------------------------------------------------------------
    async def health(self) -> bool:
        """探活：发一个最小请求，只要能拿到 HTTP 响应就算活着。

        不要求 200——401/429 也说明服务可达，这与「服务挂了」是两件事。
        """
        client = self._make_client()
        try:
            resp = await client.get("/models")
            return resp.status_code < 500
        except Exception:
            return False


def build_adapters(transport: httpx.AsyncBaseTransport | None = None) -> dict:
    """按配置构造全部适配器。"""
    from .quirks import load
    return {name: OpenAICompatibleAdapter(q, transport=transport)
            for name, q in load().items()}
