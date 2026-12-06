# 数据来源声明

## 一、结论

本包内全部数据均为虚构，不含任何真实个人信息、真实企业信息或客户名称。
不调用任何外部接口、不下载任何数据集、不调用 AI 模型。

## 二、逐类说明

| 文件 | 内容 | 怎么来的 | 是否含真实数据 |
|---|---|---|---|
| data/fixtures/demo.json | 1 个组织、2 个 site、5 个虚构用户、3 类功能注册、3 个示例草稿 | 手写。用户 ID 形如 u-emp-01 / u-sup-01，site 形如 site-demo-a，组织形如 org-demo-0001，全部为明显的虚构占位命名 | 否 |
| app/registry.py 的 FEATURES | 3 个功能键与最低级别 | 手写，通用业务词（摘要 / 合同核对 / 线索建议） | 否 |
| tests/ 内的所有夹具 | 用户、site、草稿内容 | 手写，字符串形如 "摘要内容"、"合同核对内容" | 否 |
| docs/transition_coverage.* | 216 行矩阵结果 | tools/make_coverage.py 真跑生成，确定性可复现 | 否 |

## 三、可复核方式

```bash
# 1) 个人信息与客户名称扫描：要求 hits=0
python tools/pii_scan.py

# 2) 覆盖报告确定性：重跑两次，两份产物 sha256 应相同
python tools/make_coverage.py && sha256sum docs/transition_coverage.csv
python tools/make_coverage.py && sha256sum docs/transition_coverage.csv
```

扫描器会跳过自身（`tools/pii_scan.py`）——它包含用于自证的正则与样例串，
不跳过的话「0 命中」只能靠删掉样例来达成，那样检查就失去意义。

## 四、不含真实标识的具体做法

- 用户标识统一用 `u-emp-01` / `u-sup-01` 这类带角色前缀的虚构串，不是真实工号或姓名。
- site 标识统一用 `site-demo-a` / `site-demo-b`。
- 组织标识统一用 `org-demo-0001`。
- 交付物中不出现客户名称，凡需指代客户业务的地方一律写成「商务会员制服务商」。
- 草稿正文是「摘要内容」「合同核对内容」这类中性串，没有任何真实业务文本。

## 五、已知边界

- 本包不连接真实 IAM：`app/iam_stub.py` 是内存字典桩，对接点在 README 第 9 节写明。
- 本包不连 PostgreSQL 服务：默认跑 sqlite，`GW_REVIEW_DATABASE_URL` 可指向真实库，
  但交付验证是在 sqlite 上完成的（含并发用例；CAS 判据不依赖数据库行锁，两种方言行为一致）。
