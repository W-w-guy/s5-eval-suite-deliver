# 厂商适配器层：多家 OpenAI 兼容接口的差异归一

把多家 OpenAI 兼容接口的差异（字段路径、finish_reason 取值、usage 位置、错误体结构、
超时与连接池）全部收进 `config/gw_quirks.yaml`，对上层只暴露一套统一结构。

**新增一家厂商 = 加一段 YAML，不改代码。** 这一条有实测证据：本包测试里
`tests/test_ac5_plugin_vendor.py` 现场追加了一家结构完全不同的虚构厂商 delta
（正文在 `candidates[0].parts[0].payload`、结束原因叫 `finished_by`、
usage 在 `meta.counts` 下、错误体是 `fault.reason`），**gateway/ 下一行代码都没改**，
归一结果与原有三家同形。另有一条 AST 断言扫描 `gateway/*.py`，
不允许出现任何厂商名字面量——防的是「测试过了，其实代码里偷偷加了 if vendor == "x"」。

## 1. 快速复核

```bash
pip install -r requirements.txt
python tools/gen_fixtures.py        # 重新生成 18 个虚构 fixture（幂等）
python -m pytest -v                 # 89 条用例
python verify.py                    # 一键复跑：AC + 变异 + PII + 打包幂等
```

不需要 pytest-asyncio：异步用例统一用 `asyncio.run()` 包裹，只依赖 pytest 本身。

## 2. 对外接口

```python
from gateway.adapter import OpenAICompatibleAdapter, ProviderAdapter
from gateway.quirks import load
from gateway.types import GwRequest, GwMessage

q = load()["alpha"]
adapter = OpenAICompatibleAdapter(q)

resp = await adapter.chat(GwRequest(
    messages=[GwMessage("user", "在找冷链配送的合作方")],
    model="alpha-large",
    response_format="json_schema",       # 可选；不支持时自动降级
    json_schema={"type": "object"},      # 可选
))
resp.text            # 归一后的正文
resp.finish_reason   # 五值之一：stop / length / content_filter / tool_calls / error
resp.usage           # Usage(prompt_tokens, completion_tokens, total_tokens, estimated)
resp.vendor          # 哪家厂商

async for chunk in adapter.stream(req):   # 流式同样归一
    print(chunk.delta, chunk.finish_reason, chunk.index)

await adapter.health()                    # True = 服务可达（401/429 也算可达）
```

`ProviderAdapter` 是 `typing.Protocol`，实现这三个方法即可接入非兼容接口的厂商。

## 3. 归一后的结构（所有厂商一致）

| 字段 | 类型 | 说明 |
|---|---|---|
| `text` | str | 正文 |
| `finish_reason` | str | 五个归一值之一，未知原始值归 `error` |
| `usage.prompt_tokens` / `completion_tokens` / `total_tokens` | int | 厂商给了就用 |
| `usage.estimated` | bool | `True` = 本地估算，只能用于预算与限流，不能用于计费对账 |
| `model` | str | 厂商返回的模型名 |
| `vendor` | str | 配置里的厂商 key |
| `vendor_finish_reason` | str | 厂商原始值，保留供排查 |

错误统一抛 `GwError`，`code` 取自固定集合：
`CONTENT_FILTERED` / `RATE_LIMITED` / `AUTH_FAILED` / `TIMEOUT` / `BAD_REQUEST` /
`UPSTREAM_ERROR` / `MALFORMED_RESPONSE`。厂商原始错误码保留在 `vendor_code`。

## 4. 新增一家厂商的方法（工单点名要的说明）

### 第 1 步：在 `config/gw_quirks.yaml` 的 `vendors` 下加一段

```yaml
vendors:
  delta:                                    # key 就是 vendor 名，代码里不再出现它
    display_name: Delta
    base_url: https://delta.fict.example.invalid/v2
    capabilities:
      json_schema: false                    # 是否原生支持 response_format={"type":"json_schema"}
      json_object: false                    # 是否支持 {"type":"json_object"}
      streaming: true
      tool_calls: true
    response_path:                          # 从响应体里取各字段的路径
      content: candidates.0.parts.0.payload
      finish_reason: candidates.0.finished_by
      model: meta.model_name
      tool_calls: candidates.0.parts.0.calls
      stream_content: candidates.0.parts.0.payload        # 流式增量（可选）
      stream_finish_reason: candidates.0.finished_by      # 流式结束原因（可选）
    finish_reason_map:                      # 左边厂商原值，右边必须是五个归一值之一
      done: stop
      cut_off: length
      blocked: content_filter
      used_tool: tool_calls
    usage_path:                             # usage 三个数在哪
      prompt: meta.counts.in
      completion: meta.counts.out
      total: meta.counts.sum
    error:
      code_path: fault.reason               # 错误码路径
      message_path: fault.desc              # 错误文案路径
      code_map:                             # 厂商码 → 统一码
        bad_key: AUTH_FAILED
        slow_down: RATE_LIMITED
        unsafe: CONTENT_FILTERED
    content_filter:                         # 如何判定「内容被安全拦截」
      statuses: [400]
      codes: [unsafe]
    timeout:
      read_s: 30.0                          # 不写就继承 defaults
```

### 第 2 步：如果它用 200 + 业务标志表示失败，把标志写进 `content_filter`

gamma 就是这样：`success: false` 表示拦截。配置里写

```yaml
    content_filter:
      statuses: [200]
      codes: [unsafe_content]
      flag_path: success
      flag_denied_when: false
```

### 第 3 步：加 fixture 与一条测试

把该厂商的真实响应（脱敏、虚构化）存成 `fixtures/<vendor>_normal.json` 等，
然后在 `tests/conftest.py` 的 `VENDORS` 里加上名字。
`test_ac1_structure.py` 与 `test_ac3_usage.py` 都按 `VENDORS` 参数化，
新厂商会自动被归一一致性、finish_reason 映射、usage 估算三套测试覆盖。

### 第 4 步：跑 `python -m pytest` 与 `python tools/mutate.py`

配置写错会在加载期抛 `QuirksError` 并指出违反哪条规则（这几条都有测试守着）：
- 声明 `json_schema: true` 却不支持 `json_object` —— 降级链会断，直接拒绝加载
- `finish_reason_map` 的目标值不在五个归一值内
- 缺少 `response_path` / `capabilities` 等必填段

路径写法的约定：`a.b.0.c`，列表用数字下标。取不到值返回 `None`，不会抛异常。

## 5. 降级链（response_format）

| 厂商能力 | 实际发出的请求 | 是否注入 schema 到 system |
|---|---|---|
| 支持 `json_schema` | `{"type":"json_schema","json_schema":...}` | 否（原生已足够） |
| 只支持 `json_object` | `{"type":"json_object"}` | 是 |
| 都不支持 | 不传 `response_format` | 是 |

本包三家分别落在三档：alpha 原生、beta 降级到 object、gamma 只靠提示词。

## 6. usage 缺失时的估算

厂商没给 usage（或只给了一半）时，用 `gateway/tokenizer.py` 本地估算，并置
`usage.estimated = true`。规则：CJK 每字 1 token，其余字符每 4 个 1 token（向上取整），
每条消息额外 4 token 开销。这个数**只用于预算与限流**，不要用于计费对账——
不同厂商的真实 token 化不同，本地估算不可能精确，`estimated` 标志就是给上层区分用的。

## 7. 错误归一

| 厂商表现 | 统一错误码 |
|---|---|
| 命中 `content_filter.codes`（含 200+`success:false` 这种） | `CONTENT_FILTERED` |
| HTTP 401/403，或 `code_map` 映射到 AUTH_FAILED | `AUTH_FAILED` |
| HTTP 429，或映射到 RATE_LIMITED | `RATE_LIMITED` |
| HTTP 408 / 网络超时 | `TIMEOUT` |
| 其余 4xx | `BAD_REQUEST` |
| 5xx / 网络错误 / 映射不到 | `UPSTREAM_ERROR` |

## 8. 数据与保密

18 个 fixture 全部虚构：厂商名 alpha/beta/gamma/delta 与域名 `*.fict.example.invalid`
均为占位，响应正文是自撰文案，无真实个人信息或企业信息。
`python tools/pii_scan.py` 期望 `hits=0`（跳过文件逐条打印）。

## 9. 对接点

| 位置 | 现状 | 集成时换成 |
|---|---|---|
| `base_url` | `*.fict.example.invalid` 占位域名 | 各厂商实际地址 |
| API Key | 本包不发真实请求，未涉及 | 从环境变量读，加到 `OpenAICompatibleAdapter` 的 headers |
| 重试策略 | `max_retries: 0`，适配器不擅自重试 | 由网关上层决定 |
| 配额与计费 | 本单不含 | 属网关侧其他工单 |
