#!/usr/bin/env python3
"""Amo V4.0 真实运行演示：收消息 → 召回 → 人格/情绪 → 回复 → 存档 → 因果时间线。

与 ``tests/test_longrun_consistency.py`` 共用同一个 ``SimulationCore``（单一事实
来源：演示跑的就是测试验证过的引擎）。演示串起完整链路并输出可复现记录：

* 对话流：每轮 用户消息 → Amo 回复（引用记忆 id + 逐字摘录 + 情绪前后值）；
* 内部状态流：情绪增量（每条挂因果事件）、驱力、习惯、人格快照；
* 自主活动：动机/过程/结果/耗时四要素全记录；
* 计划变更：旧计划 → 新计划 + 原因 + 因果事件；
* 因果时间线：事件 → 效应 的显式链接（记忆存档/情绪变化/回复/活动/改计划）；
* 重启恢复：快照 → JSON 往返 → 新实例恢复 → 一致性比对 → 继续运行；
* 视觉一致性：10 个场景的生图提示词全部携带同一角色锚点；
* 单轮管线展开：一条消息在引擎内部的真实阶段（解析/路由/提取/策略门/召回/合成）。

运行（可复现，确定性，无随机源）::

    docker exec amo-tests sh -c \\
      "cd /repo && PYTHONPATH=src python tools/amo_live_demo.py --out /tmp/amo_live_demo"

输出：``<out>/demo_record.json``（机器可读全量记录）+
``<out>/demo_record.md``（人读演示记录）+ stdout 阶段化摘要。
所有内部验证通过时退出码 0，任一验证失败退出码 1。
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from collections import defaultdict
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
for _p in (str(ROOT / "src"), str(ROOT / "tests")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from amo_data.memory_events import extract_candidates, policy_gate  # noqa: E402
from amo_data.memory_retrieval import parse_query, route_domains  # noqa: E402
from test_longrun_consistency import (  # noqa: E402
    CS_TONE_FORBIDDEN,
    IDENTITY_DRIFT_FORBIDDEN,
    IDENTITY_PROBE,
    LONG_CHAT_SCRIPT,
    SEED,
    SimulationCore,
    collect_evidence,
    run_full_scenario,
    _ts,
)


# ---------------------------------------------------------------------------
# 单轮管线展开（演示用：与 handle_message 内部相同的纯函数调用，无副作用）
# ---------------------------------------------------------------------------


def trace_turn_pipeline(core: SimulationCore, text: str) -> dict[str, Any]:
    """把一条消息在引擎内部的真实阶段展开为可见中间结果。"""
    parsed = parse_query(text, now=core.clock)
    routes = route_domains(parsed)
    candidates = extract_candidates(
        {"text": text, "speaker": "user"},
        event_type="ConversationTurn", source="chat",
        dedup_key=f"demo-trace:{text}",
    )
    gates = [
        {
            "memory_type": c.memory_type,
            "confidence": c.confidence,
            "epistemic_status": c.epistemic_status,
            "sensitivity": c.sensitivity,
            "gate": policy_gate(c).action,
            "gate_reasons": list(policy_gate(c).reasons),
        }
        for c in candidates
    ]
    return {
        "user_text": text,
        "stage_1_parse": {
            "intent": parsed.intent,
            "tokens": parsed.tokens,
            "entities": parsed.entities,
            "time_expr": parsed.time_expr,
            "strict_mode": parsed.strict_mode,
            "lightweight_mode": parsed.lightweight_mode,
        },
        "stage_2_route_domains": [
            {"domain": r.domain, "db_prefixes": list(r.db_prefixes),
             "reason": r.reason} for r in routes
        ],
        "stage_3_extract_candidates": gates,
        "note": "召回/重排/拒答/证据包阶段见对话流记录（core._recall 真实调用）",
    }


# ---------------------------------------------------------------------------
# 因果时间线：事件 → 效应 显式链接
# ---------------------------------------------------------------------------


def build_causal_links(core: SimulationCore) -> list[dict[str, Any]]:
    effects: dict[str, list[str]] = defaultdict(list)
    for delta in core.emotion_deltas:
        effects[delta.cause_event_id].append(
            f"情绪变化 {delta.dimension} {delta.delta:+.1f}（{delta.cause_label}）")
    for activity in core.activities:
        if activity.motive_cause_event_id:
            effects[activity.motive_cause_event_id].append(
                f"自主活动「{activity.kind}」→ {activity.result}"
                f"（耗时 {activity.duration_minutes:.0f} 分钟）")
    for change in core.plan_changes:
        effects[change.cause_event_id].append(
            f"计划变更 → {change.new_description}（原因：{change.reason}）")
    memory_by_dedup: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for memory in core.data.memories.values():
        key = memory["source"].get("dedup_key")
        if key:
            memory_by_dedup[key].append(memory)
    for event in core.timeline:
        if event.dedup_key:
            for memory in memory_by_dedup.get(event.dedup_key, []):
                effects[event.id].append(
                    f"记忆存档 [{memory['memory_type']}/{memory['verification']}] "
                    f"{memory['id']}：{memory['title'][:24]}")
    for episode in core.episodes.episodes:
        if episode["kind"] in ("reply",) and episode["causes"]:
            effects[episode["causes"][0]].append(f"回复：{episode['summary']}")
    rows: list[dict[str, Any]] = []
    for event in core.timeline:
        rows.append({
            "id": event.id,
            "ts": event.ts.isoformat(),
            "kind": event.kind,
            "summary": event.summary,
            "state": event.state,
            "effects": effects.get(event.id, []),
        })
    return rows


# ---------------------------------------------------------------------------
# 内部验证（演示自带；与 pytest 同一组门，退出码即结论）
# ---------------------------------------------------------------------------


def run_internal_verification(seed: str) -> tuple[list[dict[str, Any]], SimulationCore]:
    """跑完整演示场景并逐条验证；返回 (checks, core)。"""
    checks: list[dict[str, Any]] = []

    def check(name: str, ok: bool, detail: str) -> None:
        checks.append({"name": name, "ok": bool(ok), "detail": detail})

    core = run_full_scenario(seed=seed, until_day=2)

    # 1) 情绪全部可追溯
    registry = {e.id: e for e in core.timeline}
    untraced = [d for d in core.emotion_deltas
                if d.cause_event_id not in registry
                or registry[d.cause_event_id].ts > d.ts]
    check("情绪可追溯到事件", not untraced,
          f"{len(core.emotion_deltas)} 条情绪增量，未追溯 {len(untraced)} 条")

    # 2) 自主活动四要素
    incomplete = []
    for activity in core.activities:
        actual = ((activity.ended_at - activity.started_at).total_seconds() / 60
                  if activity.ended_at else -1)
        if not (activity.motive and len(activity.process) >= 2
                and activity.result in ("success", "partial", "failed")
                and activity.duration_minutes > 0
                and abs(actual - activity.duration_minutes) < 6):
            incomplete.append(activity.kind)
    check("自主活动=动机+过程+结果+耗时", not incomplete,
          f"{len(core.activities)} 次活动，缺要素 {incomplete or '无'}")

    # 3) 计划变更有因果
    bad_changes = [c for c in core.plan_changes
                   if c.cause_event_id not in registry or not c.reason]
    check("改计划有原因且可追溯", core.plan_changes and not bad_changes,
          f"{len(core.plan_changes)} 次变更，异常 {len(bad_changes)} 次")

    # 4) 重启恢复
    snapshot = json.loads(json.dumps(core.snapshot(), ensure_ascii=False))
    restored = SimulationCore.restore(snapshot)
    restart_ok = (
        restored.persona.snapshot() == core.persona.snapshot()
        and restored.emotions == core.emotions
        and restored.motivation.drives == core.motivation.drives
        and restored.habits == core.habits
        and [e.id for e in restored.timeline] == [e.id for e in core.timeline]
        and {e.id: e.state for e in restored.data.events.values()}
        == {e.id: e.state for e in core.data.events.values()}
        and len(restored.data.memories) == len(core.data.memories)
        and restored.visual.snapshot() == core.visual.snapshot()
    )
    check("重启恢复=人格/关系/记忆/情绪/时间线", restart_ok,
          f"快照 {len(json.dumps(snapshot))} 字节，恢复后逐项比对")

    # 5) 重启后继续运行并引用旧记忆
    restored.clock = _ts(3, 9, 0)
    post_reply = restored.handle_message("周末打算干嘛呀")
    post_ok = bool(post_reply.cited_memory_ids) and all(
        m in {x["id"] for x in restored.data.memories.values()}
        for m in post_reply.cited_memory_ids)
    check("重启后能引用重启前的记忆", post_ok,
          f"回复引用 {post_reply.cited_memory_ids or '无'}")

    # 6) 说=记：摘录逐字在存档中；记=经历：记忆溯源到事件；做=说：承诺兑现
    memory_by_id = {m["id"]: m for m in core.data.memories.values()}
    say_ok = all(
        any(sn in memory_by_id[mid]["body"]
            for mid in reply.cited_memory_ids if mid in memory_by_id)
        for reply in core.replies for sn in reply.cited_snippets)
    dedup_keys = {e.dedup_key for e in core.timeline if e.dedup_key}
    remember_ok = all(m["source"].get("dedup_key") in dedup_keys
                      for m in core.data.memories.values())
    promises = list(core.pending_commits)
    do_ok = bool(promises) and all(c["fulfilled"] for c in promises)
    check("说/做/记彼此一致", say_ok and remember_ok and do_ok,
          f"说=记 {say_ok}；记=经历 {remember_ok}；做=说（承诺兑现）{do_ok}")

    # 7) 回忆保真 + 不虚构
    core.clock = _ts(4, 10, 0)
    _parsed, pack = core._recall("周末打算去干什么", core.clock)
    recall_ok = not pack.abstain.abstain and any(
        "松山湖" in item.body or "骑车" in item.body for item in pack.items)
    _p2, pack2 = core._recall("你上次去杭州是哪一年", core.clock)
    abstain_ok = pack2.abstain.abstain and pack2.count == 0
    check("回忆准确且不虚构", recall_ok and abstain_ok,
          f"真实经历召回 {recall_ok}；无中生有拒答 {abstain_ok}"
          f"（reason={pack2.abstain.reason}）")

    # 8) 视觉一致性（10 场景 + 重启后）
    anchors = set()
    visual_ok = True
    for index in range(10):
        record = restored.request_image(index)
        anchors.add(record["anchor"])
        visual_ok = visual_ok and record["prompt"].startswith(
            restored.visual.style_prefix)
    anchors.add(restored.visual.anchor())
    check("视觉锚点跨场景/重启一致", visual_ok and len(anchors) == 1,
          f"锚点集合大小 {len(anchors)}（应为 1）")

    # 9) 长聊天：无模板/客服腔
    long_replies: list[str] = []
    for index, text in enumerate(list(LONG_CHAT_SCRIPT) + [IDENTITY_PROBE]):
        restored.clock = _ts(4, 10, 30) + timedelta(minutes=index * 10)
        long_replies.append(restored.handle_message(text).amo_text)
    joined = "\n".join(long_replies)
    cs_hits = [p for p in CS_TONE_FORBIDDEN if p in joined]
    drift_hits = [p for p in IDENTITY_DRIFT_FORBIDDEN if p in joined]
    distinct = len(set(long_replies)) == len(long_replies)
    openers = len({t[:3] for t in long_replies})
    grams = [c[i:i + 8] for t in long_replies
             for c in [re.sub(r"\s+", "", t)]
             for i in range(max(0, len(c) - 7))]
    gram_ratio = 1 - len(set(grams)) / len(grams) if grams else 0.0
    check("多轮聊天无模板/客服腔",
          not cs_hits and not drift_hits and distinct and openers >= 5
          and gram_ratio < 0.5,
          f"{len(long_replies)} 轮：客服腔 {len(cs_hits)}、身份漂移 {len(drift_hits)}、"
          f"重复回复 {'无' if distinct else '有'}、开场变体 {openers} 种、"
          f"8-gram 重复率 {gram_ratio:.2f}")

    # 10) 同种子完全可复现
    def canonical(c: SimulationCore) -> str:
        return json.dumps({
            "replies": [r.to_dict() for r in c.replies],
            "deltas": [d.to_dict() for d in c.emotion_deltas],
            "activities": [a.to_dict() for a in c.activities],
            "timeline": [e.id for e in c.timeline],
            "emotions": {k: round(v, 6) for k, v in c.emotions.items()},
        }, ensure_ascii=False, sort_keys=True)

    rerun = run_full_scenario(seed=seed, until_day=2)
    hash_a = hashlib.sha256(canonical(core).encode()).hexdigest()
    hash_b = hashlib.sha256(canonical(rerun).encode()).hexdigest()
    check("同种子全程可复现（无随机源）", hash_a == hash_b,
          f"运行哈希 {hash_a[:16]}… == {hash_b[:16]}…")

    # 返回恢复后的实例：它包含重启前的全部历史 + 重启后续跑（完整故事线）
    return checks, restored


# ---------------------------------------------------------------------------
# 记录渲染
# ---------------------------------------------------------------------------


def render_markdown(core: SimulationCore, checks: list[dict[str, Any]],
                    seed: str) -> str:
    lines: list[str] = []
    add = lines.append
    add(f"# Amo V4.0 真实运行演示记录（seed={seed}）")
    add("")
    add(f"- 生成时间：{datetime.now().astimezone().isoformat(timespec='seconds')}")
    add(f"- 模拟时钟：{core.timeline[0].ts.isoformat()} → {core.clock.isoformat()}"
        f"（第 {core.current_day} 天）")
    add(f"- 模块落地状态：{json.dumps(core.backend, ensure_ascii=False)}"
        "（real=V4-1/2/3 模块已落地；模拟驱动当前跑在接口桩上，"
        "切换边界由 test_real_v4_modules_contract_smoke 钉住）")
    add(f"- 引擎：`tests/test_longrun_consistency.py::SimulationCore`"
        "（与验收测试同一引擎，确定性、无随机源）")
    add("")

    add("## 一、对话流（收消息 → 召回 → 人格/情绪 → 回复 → 存档）")
    add("")
    add("| 时间 | 用户 | Amo | 引用记忆 | 情绪(前→后) |")
    add("|---|---|---|---|---|")
    for reply in core.replies:
        cited = ",".join(reply.cited_memory_ids) or "—"
        mood_b = reply.emotion_before.get("mood", 0)
        mood_a = reply.emotion_after.get("mood", 0)
        tag = "（拒答）" if reply.abstained else ""
        add(f"| {reply.ts.strftime('%m-%d %H:%M')} | {reply.user_text} "
            f"| {reply.amo_text}{tag} | {cited} | {mood_b:.0f}→{mood_a:.0f} |")
    add("")

    add("## 二、内部状态流（情绪增量全部挂因果事件）")
    add("")
    add("| 时间 | 维度 | 变化 | 原因事件 | 原因 |")
    add("|---|---|---|---|---|")
    for delta in core.emotion_deltas:
        add(f"| {delta.ts.strftime('%m-%d %H:%M')} | {delta.dimension} "
            f"| {delta.old:.0f}→{delta.new:.0f}（{delta.delta:+.1f}） "
            f"| {delta.cause_event_id} | {delta.cause_label} |")
    add("")
    add(f"- 习惯：{json.dumps(core.habits, ensure_ascii=False)}")
    add(f"- 驱力（终态）：{json.dumps({k: round(v, 1) for k, v in core.motivation.drives.items()}, ensure_ascii=False)}")
    add(f"- 人格内核：name={core.persona.name}，values={core.persona.core_values}，"
        f"关系={core.persona.relationships}")
    add("")

    add("## 三、自主活动（动机/过程/结果/耗时）")
    add("")
    for activity in core.activities:
        add(f"### {activity.kind}（{activity.started_at.strftime('%m-%d %H:%M')}，"
            f"耗时 {activity.duration_minutes:.0f} 分钟，结果：{activity.result}）")
        add(f"- 动机：{activity.motive}")
        add(f"- 动机因果事件：`{activity.motive_cause_event_id}`")
        add(f"- 计划：{' → '.join(activity.plan)}")
        add(f"- 过程：{'；'.join(step for _, step in activity.process)}")
        add(f"- 结果说明：{activity.result_note}")
        add("")

    add("## 四、计划变更（原因可追溯）")
    add("")
    for change in core.plan_changes:
        add(f"- {change.ts.strftime('%m-%d %H:%M')}：{change.old_description} → "
            f"{change.new_description}；原因：{change.reason}（因果事件 `{change.cause_event_id}`）")
    add("")

    add("## 五、因果时间线（事件 → 效应）")
    add("")
    for row in build_causal_links(core):
        effects = "；".join(row["effects"]) or "—"
        state = f"（队列态：{row['state']}）" if row["state"] else ""
        add(f"- `{row['ts'][5:16]}` [{row['kind']}]{state} {row['summary']}")
        if effects != "—":
            add(f"    - ↳ {effects}")
    add("")

    add("## 六、验证汇总")
    add("")
    add("| 验收项 | 结果 | 证据 |")
    add("|---|---|---|")
    for item in checks:
        mark = "✅" if item["ok"] else "❌"
        add(f"| {item['name']} | {mark} | {item['detail']} |")
    add("")
    all_ok = all(item["ok"] for item in checks)
    add(f"**总结论：{'全部通过' if all_ok else '存在失败项'}**"
        f"（{sum(1 for i in checks if i['ok'])}/{len(checks)}）")
    add("")
    return "\n".join(lines)


# ---------------------------------------------------------------------------
# 入口
# ---------------------------------------------------------------------------


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Amo V4.0 真实运行演示")
    parser.add_argument("--seed", default="v4-4-demo", help="确定性种子")
    parser.add_argument("--out", default="/tmp/amo_live_demo",
                        help="演示记录输出目录")
    args = parser.parse_args(argv)

    print("=" * 72)
    print("Amo V4.0 真实运行演示（收消息→召回→人格/情绪→回复→存档→因果时间线）")
    print("=" * 72)

    print("\n[1/4] 运行第 1-2 天完整剧本（对话/承诺/天气改计划/自主活动/归并）…")
    checks, core = run_internal_verification(args.seed)
    for item in checks:
        mark = "✓" if item["ok"] else "✗"
        print(f"  {mark} {item['name']}：{item['detail']}")

    print("\n[2/4] 单轮管线展开示例（引擎内部真实阶段）：")
    demo_core = SimulationCore(seed=args.seed)
    demo_core.make_plan("演示计划", outdoor=True)
    demo_core.handle_message("早啊")
    trace = trace_turn_pipeline(
        demo_core, "我决定了，这周末去松山湖骑车，喜欢湖边安静")
    print(json.dumps(trace, ensure_ascii=False, indent=2))

    print("\n[3/4] 写演示记录 …")
    out_dir = Path(args.out)
    out_dir.mkdir(parents=True, exist_ok=True)
    record = {
        "meta": {
            "seed": args.seed,
            "generated_at": datetime.now().isoformat(timespec="seconds"),
            "engine": "tests/test_longrun_consistency.py::SimulationCore",
            "backends": core.backend,
            "sim_clock_start": core.timeline[0].ts.isoformat(),
            "sim_clock_end": core.clock.isoformat(),
            "sim_day": core.current_day,
        },
        "conversation_flow": [r.to_dict() for r in core.replies],
        "internal_state_flow": {
            "emotion_deltas": [d.to_dict() for d in core.emotion_deltas],
            "drives_final": {k: round(v, 2) for k, v in core.motivation.drives.items()},
            "habits": core.habits,
            "persona_snapshot": core.persona.snapshot(),
            "visual_identity": core.visual.snapshot(),
        },
        "autonomous_activities": [a.to_dict() for a in core.activities],
        "plan_changes": [c.to_dict() for c in core.plan_changes],
        "causal_timeline": build_causal_links(core),
        "pipeline_trace_example": trace,
        "evidence": collect_evidence(core),
        "verification": {
            "checks": checks,
            "all_ok": all(item["ok"] for item in checks),
        },
    }
    json_path = out_dir / "demo_record.json"
    md_path = out_dir / "demo_record.md"
    json_path.write_text(json.dumps(record, ensure_ascii=False, indent=2),
                         encoding="utf-8")
    md_path.write_text(render_markdown(core, checks, args.seed), encoding="utf-8")
    print(f"  JSON：{json_path}")
    print(f"  MD  ：{md_path}")

    all_ok = all(item["ok"] for item in checks)
    print(f"\n[4/4] 总结论：{'全部验证通过 ✅' if all_ok else '存在失败项 ❌'}"
          f"（{sum(1 for i in checks if i['ok'])}/{len(checks)}）")
    print(f"复现命令：docker exec amo-tests sh -c \"cd /repo && PYTHONPATH=src "
          f"python tools/amo_live_demo.py --seed {args.seed} --out {args.out}\"")
    return 0 if all_ok else 1


if __name__ == "__main__":
    raise SystemExit(main())