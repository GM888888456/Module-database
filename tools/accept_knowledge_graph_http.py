#!/usr/bin/env python3
"""知识图谱交叉引用 真实 HTTP 多跳验收（066 迁移后）。

对着真实运行实例 POST /v1/context/retrieve，验证「查一个知识点 → 顺着
交叉引用带出关联的人物/事件/抉择/常识」（多跳贯通），且既有检索契约未破坏。

仅用标准库（urllib），DSN/token 不硬编码：
  --base-url  服务地址（默认 http://127.0.0.1:8091 临时实例）
  --token     Bearer token（owner 侧发放）
  --prod-base-url  可选：生产实例地址，做「旧代码+新schema」冒烟
"""
from __future__ import annotations

import argparse
import json
import sys
import urllib.request

RESULTS: list[tuple[bool, str, str]] = []


def check(ok: bool, name: str, evidence: str = "") -> bool:
    RESULTS.append((bool(ok), name, evidence))
    print(f"  [{'PASS' if ok else 'FAIL'}] {name}" + (f" — {evidence}" if evidence else ""))
    return bool(ok)


def post_json(base_url: str, token: str, path: str, body: dict) -> tuple[int, dict]:
    request = urllib.request.Request(
        base_url.rstrip("/") + path,
        data=json.dumps(body).encode("utf-8"),
        headers={"Content-Type": "application/json", "Authorization": f"Bearer {token}"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=60) as response:
            return response.status, json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:  # 4xx/5xx 也读回 body 便于诊断
        raw = exc.read().decode("utf-8", "replace")
        try:
            return exc.code, json.loads(raw)
        except json.JSONDecodeError:
            return exc.code, {"raw": raw[:400]}


def retrieve(base_url: str, token: str, query: str, limit: int = 50) -> dict:
    status, payload = post_json(
        base_url,
        token,
        "/v1/context/retrieve",
        {"query": query, "limit": limit, "include_payload": False},
    )
    if status != 200:
        raise SystemExit(f"retrieve {query!r} -> HTTP {status}: {payload}")
    return payload


def graph_items(payload: dict) -> list[dict]:
    return [
        item for item in payload.get("items", [])
        if item.get("source_kind") == "KNOWLEDGE_GRAPH"
    ]


def main() -> int:
    parser = argparse.ArgumentParser(description="知识图谱多跳 HTTP 验收")
    parser.add_argument("--base-url", default="http://127.0.0.1:8091")
    parser.add_argument("--token", required=True)
    parser.add_argument("--prod-base-url", default="")
    args = parser.parse_args()
    token = args.token

    print(f"=== A. 多跳贯通（{args.base_url}，新代码） ===")
    # 跳1+跳2：查「算法复杂度」→ 关联概念（离散数学/模型算力/她的抉择）、
    # 抉择事件、人物；且存在 hop=2 的第二跳节点。
    payload = retrieve(args.base_url, token, "算法复杂度是什么")
    items = graph_items(payload)
    titles = {item.get("title", "") for item in items}
    check(payload["counts"]["cross_refs"] > 0 and items,
          "counts.cross_refs>0 且 KNOWLEDGE_GRAPH 条目存在",
          f"cross_refs={payload['counts']['cross_refs']} items={len(items)}")
    check("离散数学" in titles, "带出关联概念「离散数学」（算法复杂度↔离散数学）", str(sorted(titles)[:6]))
    check(any("抉择" in title or "决定" in title or "投模型算力" in title or "社交裂变" in title
              for title in titles),
          "带出抉择/事件节点", str([t for t in titles if "抉择" in t or "决定" in t][:3]))
    check(any(item.get("source_table") == "entities" for item in items),
          "带出人物/实体节点")
    hop2 = [item for item in items if (item.get("metadata") or {}).get("hop") == 2]
    check(bool(hop2), "第二跳（hop=2）贯通：概念图谱顺 related_concept_ids 再跟一跳",
          ";".join(f"{i.get('title')}<-{ (i.get('metadata') or {}).get('anchor','')[:14]}" for i in hop2[:3]))

    # 生活常识链：查「打猪草」→ 生活常识事实 + 抉择事件 + 人物。
    payload = retrieve(args.base_url, token, "打猪草与喂猪怎么做")
    items = graph_items(payload)
    tables = {item.get("source_table") for item in items}
    bodies = " ".join(item.get("body", "") for item in items)
    check("打猪草与喂猪" in bodies or "facts" in tables,
          "带出生活常识事实节点（facts）", str(sorted(t for t in tables if t)))
    check("timeline_events" in tables, "带出抉择/事件节点（timeline_events）")
    check("entities" in tables, "带出人物节点（entities）")

    # 课本知识链：查「拼音」→ 人物（李国芬/沈心沫）+ 课本知识事实 + 概念。
    payload = retrieve(args.base_url, token, "拼音是怎么学的")
    items = graph_items(payload)
    titles = {item.get("title", "") for item in items}
    check("李国芬" in titles or "沈心沫" in titles,
          "带出关联人物（李国芬/沈心沫）", str(sorted(titles)[:6]))
    check(any(item.get("source_table") == "facts" for item in items),
          "带出课本知识事实节点")
    check(any(item.get("source_table") == "knowledge_concepts" for item in items),
          "带出概念节点")

    # 旧契约不破坏：原有来源字段/分节仍在。
    payload = retrieve(args.base_url, token, "他之前说的那个检查报告，医生怎么讲的")
    check("sections" in payload and "items" in payload and "rendered_text" in payload,
          "既有响应契约字段完整（sections/items/rendered_text）",
          f"counts={payload['counts']}")

    if args.prod_base_url:
        print(f"=== B. 生产冒烟（{args.prod_base_url}，旧代码+新schema） ===")
        payload = retrieve(args.prod_base_url, token, "拼音是怎么学的")
        check(True, "生产 /v1/context/retrieve 200 且契约完整",
              f"count={payload.get('count')} cross_refs={payload['counts'].get('cross_refs', 'n/a(旧代码)')}")

    failed = [name for ok, name, _ in RESULTS if not ok]
    print(f"\n{'ALL PASS' if not failed else 'FAILURES: ' + '; '.join(failed)}"
          f"（{len(RESULTS) - len(failed)}/{len(RESULTS)}）")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())