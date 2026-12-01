# -*- coding: utf-8 -*-
"""加载并校验 gw_quirks.yaml。

校验放在加载期而不是运行期：配置写错应该在启动时立刻炸，
而不是等到某次真实调用才暴露，那时错误已经被当成「厂商故障」排查了。
"""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from typing import Any

import yaml

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DEFAULT_PATH = os.path.join(HERE, "config", "gw_quirks.yaml")


class QuirksError(ValueError):
    """配置不合法。加载期抛出，绝不带病运行。"""


@dataclass
class VendorQuirks:
    name: str
    display_name: str
    base_url: str
    capabilities: dict
    response_path: dict
    finish_reason_map: dict
    usage_path: dict
    error: dict
    content_filter: dict
    timeout: dict
    pool: dict
    max_retries: int = 0

    # --- 能力判定 -----------------------------------------------------------
    def supports_json_schema(self) -> bool:
        return bool(self.capabilities.get("json_schema"))

    def supports_json_object(self) -> bool:
        return bool(self.capabilities.get("json_object"))

    def supports_streaming(self) -> bool:
        return bool(self.capabilities.get("streaming"))

    def normalized_finish_reason(self, vendor_value: str | None) -> str:
        """厂商原值 → 五个归一值之一。未知值归 error，不静默放过。"""
        if vendor_value is None:
            return "error"
        return self.finish_reason_map.get(str(vendor_value), "error")

    def map_error_code(self, vendor_code: str | None) -> str:
        if not vendor_code:
            return "UPSTREAM_ERROR"
        return self.error.get("code_map", {}).get(str(vendor_code), "UPSTREAM_ERROR")

    def is_content_filtered(self, status: int, body: Any) -> bool:
        """判定这次响应是不是「内容安全拦截」。

        三家的判定方式都不一样：alpha/beta 靠状态码 + code，
        gamma 用 200 + success:false。所以判定必须由配置驱动，不能写死。
        """
        cf = self.content_filter or {}
        code = self.extract_error_code(body)
        in_codes = code in set(cf.get("codes") or [])
        if not in_codes:
            return False
        if status in set(cf.get("statuses") or []):
            return True
        flag_path = cf.get("flag_path")
        if flag_path:
            flag = dig(body, flag_path)
            if flag is not None and flag == cf.get("flag_denied_when"):
                return True
        return False

    def extract_content(self, body: Any) -> str:
        return dig(body, self.response_path.get("content", "")) or ""

    def extract_finish_reason(self, body: Any):
        return dig(body, self.response_path.get("finish_reason", ""))

    def extract_model(self, body: Any) -> str:
        return dig(body, self.response_path.get("model", "")) or ""

    def extract_tool_calls(self, body: Any):
        return dig(body, self.response_path.get("tool_calls", "")) or []

    def extract_error_code(self, body: Any) -> str | None:
        return dig(body, self.error.get("code_path", ""))

    def extract_error_message(self, body: Any) -> str | None:
        return dig(body, self.error.get("message_path", ""))


def dig(obj: Any, path: str):
    """按 "a.b.c" 取嵌套值；取不到返回 None。path 为空则返回 None。"""
    if not path:
        return None
    cur = obj
    for part in path.split("."):
        if isinstance(cur, dict):
            if part not in cur:
                return None
            cur = cur[part]
        elif isinstance(cur, list):
            try:
                cur = cur[int(part)]
            except (ValueError, IndexError):
                return None
        else:
            return None
    return cur


REQUIRED_VENDOR_KEYS = ("display_name", "base_url", "capabilities", "response_path",
                        "finish_reason_map", "usage_path", "error", "content_filter")
REQUIRED_CAPS = ("json_schema", "json_object", "streaming")


def _merge(defaults: dict, override: dict) -> dict:
    out = dict(defaults or {})
    for k, v in (override or {}).items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = _merge(out[k], v)
        else:
            out[k] = v
    return out


def load(path: str | None = None) -> dict[str, VendorQuirks]:
    """返回 {厂商名: VendorQuirks}。任何不合规都在这里抛 QuirksError。"""
    p = path or DEFAULT_PATH
    with open(p, encoding="utf-8") as f:
        raw = yaml.safe_load(f)
    if not isinstance(raw, dict):
        raise QuirksError("配置文件根节点必须是字典")

    defaults = raw.get("defaults") or {}
    vendors_raw = raw.get("vendors")
    if not isinstance(vendors_raw, dict) or not vendors_raw:
        raise QuirksError("缺少 vendors 段，或 vendors 为空")

    out: dict[str, VendorQuirks] = {}
    for name, v in vendors_raw.items():
        missing = [k for k in REQUIRED_VENDOR_KEYS if k not in (v or {})]
        if missing:
            raise QuirksError("厂商 %r 缺少必填段：%s" % (name, missing))
        caps = v["capabilities"]
        miss_caps = [k for k in REQUIRED_CAPS if k not in caps]
        if miss_caps:
            raise QuirksError("厂商 %r 的 capabilities 缺少：%s" % (name, miss_caps))
        # 能力之间不能自相矛盾：json_schema 为真时 json_object 也必须为真
        if caps.get("json_schema") and not caps.get("json_object"):
            raise QuirksError(
                "厂商 %r 声明支持 json_schema 却不支持 json_object，"
                "降级链会断裂" % name)
        # 映射值必须落在五个归一值里
        allowed = {"stop", "length", "content_filter", "tool_calls", "error"}
        bad = {k: val for k, val in v["finish_reason_map"].items() if val not in allowed}
        if bad:
            raise QuirksError("厂商 %r 的 finish_reason_map 有非法目标值：%s"
                              % (name, bad))
        out[name] = VendorQuirks(
            name=name,
            display_name=v["display_name"],
            base_url=v["base_url"],
            capabilities=caps,
            response_path=v["response_path"],
            finish_reason_map=v["finish_reason_map"],
            usage_path=v["usage_path"],
            error=v["error"],
            content_filter=v["content_filter"],
            timeout=_merge(defaults.get("timeout", {}), v.get("timeout", {})),
            pool=_merge(defaults.get("pool", {}), v.get("pool", {})),
            max_retries=int(v.get("max_retries", defaults.get("max_retries", 0))),
        )
    return out
