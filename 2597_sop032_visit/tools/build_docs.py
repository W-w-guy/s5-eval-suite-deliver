# -*- coding: utf-8 -*-
"""从 templates/*.json 生成交付文档（每个模板一份步骤说明 + 一份话术）。
文档与模板同源，避免手写文档与配置不一致。"""
import glob, json, os
HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TPL_DIR = os.path.join(HERE, "templates")
UNITS = {"work_day": "工作日", "natural_day": "自然日",
         "work_hour": "工作小时", "work_minute": "工作分钟"}
ANCHOR_TEXT = {"trigger": "触发时", "step_start": "上一步完成时",
               "object.expire_at": "会籍到期", "object.start_at": "活动开始",
               "object.last_workday": "最后工作日"}


def due_text(d):
    a = d["anchor"]
    off = d["offset"]
    u = UNITS.get(d["unit"], d["unit"])
    if a == "trigger":
        return f"触发后 {off} {u}"
    if a == "step_start":
        return f"上一步完成后 {off} {u}"
    if a.startswith("object."):
        base = ANCHOR_TEXT.get(a, a.split(".", 1)[1])
        if off == 0:
            return f"{base}当天"
        if off < 0:
            return f"{base}前 {abs(off)} {u}"
        return f"{base}后 {off} {u}"
    return f"{a} + {off} {u}"


def steps_md(T):
    out = ["## 步骤清单", "",
           "| # | 步骤 | 主责岗位 | 时限 | 条件步骤 | 升级方式 |",
           "|---|---|---|---|---|---|"]
    for s in T["steps"]:
        cond = "是" if s.get("conditional") else "否"
        out.append(f"| {s['id']} | {s['name']} | {s['role']} | {due_text(s['due'])} | {cond} | {s['escalate']} |")
    out.append("")
    for s in T["steps"]:
        out.append(f"### 步骤 {s['id']} · {s['name']}（{s['role']}）")
        out.append("")
        out.append(f"- 时限：{due_text(s['due'])}")
        if s.get("conditional"):
            out.append(f"- 生成条件：`{s['condition']}`；条件不成立时自动跳过并记录原因")
        out.append(f"- 指引：{s['guidance']}")
        if s.get("outputs"):
            out.append("- 输出字段：" + "、".join(f"`{k}`" for k in s["outputs"]))
        if s.get("checklist"):
            out.append("- 检查项：" + "、".join(s["checklist"]))
        if s.get("blocking_rule"):
            out.append(f"- 完成拦截：当 `{s['blocking_rule']['when']}` 时不允许完成——"
                       f"{s['blocking_rule']['message']}")
        out.append("")
    return "\n".join(out)


HEADER = """# 步骤说明 · {name}

> 本文件由 `tools/build_docs.py` 从 `templates/{file}` 自动生成，与模板配置同源，勿手工修改。

- 模板 ID：`{tid}`
- 版本：{ver}
- 所属阶段：{stage} · 模块：{module}
- 绑定对象：`{obj}`
- 主责岗位：{owner}
- 度量口径：{metric}

## 触发与去重

{trigger_block}
"""


def trigger_block(T):
    trg = T["trigger"]
    if trg["type"] == "schedule":
        return "\n".join([
            f"- 类型：定时（`{trg['cron']}`，{trg['timezone']}）",
            f"- 命名查询：`{trg['query']}(days={trg.get('query_days')})` —— {trg.get('query_note', '')}",
            f"- 去重窗口：{trg.get('dedupe_days')} 天（同一对象在窗口内不重复生成实例）",
            f"- 取消条件：`{trg.get('cancel_on')}`",
            f"- 边界说明：{trg.get('not_duplicate_with', '—')}",
        ])
    return "\n".join([
        f"- 类型：事件 `{trg['event']}`",
        f"- 取消条件：`{trg.get('cancel_on')}`" if trg.get("cancel_on") else "- 取消条件：无",
        f"- 时限基准：{trg.get('note') or trg.get('time_basis') or '触发时刻'}",
    ])


def render(T, fname):
    head = HEADER.format(
        name=T["name"], file=fname, tid=T["template_id"], ver=T["version"],
        stage=T["stage"], module=T["module"], obj=T["target_object"],
        owner=T["owner_role"],
        metric=T["metric"]["name"] + "（" + T["metric"]["formula"] + "）",
        trigger_block=trigger_block(T))
    md = head + "\n" + steps_md(T)
    md += "\n## 字典\n\n"
    for k, v in T.get("dictionaries", {}).items():
        md += f"- `{k}`：" + "、".join(v) + "\n"
    md += "\n## 升级策略\n\n" + T["escalate_policy"]["note"] + "\n"
    return md


def scripts_md(T):
    sc = [f"# 关怀话术 · {T['name']}", "",
          "> 由 `tools/build_docs.py` 从模板 `scripts` 段生成。变量 `{企业名称}` `{联系人}` "
          "在发送前由系统替换；",
          "> 所有示例数据均为虚构，不使用任何真实个人信息或企业信息。", ""]
    for k, v in T.get("scripts", {}).items():
        sc += [f"## {k}", "", "```", v, "```", ""]
    return "\n".join(sc)


if __name__ == "__main__":
    os.makedirs(os.path.join(HERE, "docs"), exist_ok=True)
    total = 0
    for path in sorted(glob.glob(os.path.join(TPL_DIR, "*.json"))):
        fname = os.path.basename(path)
        T = json.load(open(path, encoding="utf-8"))
        stem = fname[:-5]
        p1 = os.path.join(HERE, "docs", f"steps-{stem}.md")
        p2 = os.path.join(HERE, "docs", f"scripts-{stem}.md")
        open(p1, "w", encoding="utf-8", newline="\n").write(render(T, fname))
        open(p2, "w", encoding="utf-8", newline="\n").write(scripts_md(T))
        print("wrote", os.path.basename(p1), os.path.getsize(p1),
              "|", os.path.basename(p2), os.path.getsize(p2))
        total += 1
    print("共", total, "个模板的文档")
