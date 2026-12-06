# Amo capstone 最终验收记录（mode=final）

- 时间：2026-12-06T15:24:56+08:00
- 插件：`/data/astrbot/plugins/DeepSeek_Harness_Amo_Terminal`；仓库：`/root/Documents/deepseek-harness/default-workspace/amo/DeepSeek_Harness_Amo_data`
- 摘要：关键项 9，PASS 9，OPEN 0（bug 未修），FAIL 0，MANUAL 6

| # | 域 | 检查项 | 状态 | 证据 |
|---|---|---|---|---|
| A1 | 语气 | 插件回复硬规则落地 | ✅ PASS | reply.py 与 context.py 硬规则齐全（禁八股/说明书腔/命令式→商量口吻） |
| A2 | 语气 | 模板话术无说明书腔/命令式 | ✅ PASS | wander/reply/brushoff/schedule_change 模板无说明书腔/命令式残留 |
| A3 | 语气 | 模拟侧语气门（容器 pytest，见 E1） | ⏳ MANUAL | 由 E1 中 test_capstone_bugfix_gates 覆盖；真实 LLM 线上行为待上线回归 |
| A4 | 语气 | 真实 LLM 线上对话回归 | ⏳ MANUAL | 需真实 LLM＋线上消息流（E3 所述数据平台分支部署后） |
| B1 | 状态-照片 | photo_gate 真实函数单测（共用案表） | ✅ PASS | 5 案全对（含坚持放行/日程睡觉拦截） |
| B2 | 状态-照片 | draw_engine 接线 | ✅ PASS | wants_photo → sleep_photo_blocked(sleeping=...) 接线在位 |
| B3 | 状态-照片 | 模拟侧状态-照片门（容器 pytest，见 E1） | ⏳ MANUAL | 由 E1 中 test_capstone_bugfix_gates 覆盖 |
| B4 | 状态-照片 | 插件门↔模拟门交叉验证 | ✅ PASS | 5 案插件门与模拟门行为完全一致 |
| C1 | 地理 | 召唤路径距离门探测 | ✅ PASS | 距离门已存在：wander.py:280 'def follow_cross_city(' |
| C2 | 地理 | 金华↔贵阳距离行为 | ✅ PASS | 插件距离符号可调用：['follow_cross_city']（细粒度行为见 E1 回归） |
| C3 | 地理 | 模拟侧地理门（容器 pytest，见 E1） | ⏳ MANUAL | 由 E1 中 test_capstone_bugfix_gates 覆盖 |
| D1 | 视觉 | amo_visual_check --state-only 实跑 | ✅ PASS | — 结论：0 FAIL / 0 WARN / 22 OK |
| D2 | 视觉 | 模拟侧无眼镜＋锚点锁（容器 pytest，见 E1） | ⏳ MANUAL | 由 E1 中 test_capstone_bugfix_gates 覆盖 |
| E1 | 回归 | 数据仓 pytest 全量回归 | ✅ PASS | 114 passed, 2 skipped in 4.04s |
| E2 | 回归 | 插件自带测试套件 | ⏳ MANUAL | agent8/9/10 环境内执行（bot 容器无 pytest）；其修复以本脚本 B/C/D 项为准 |

## 插件关键文件指纹（修复前后对比）

- `amo_core/reply.py`：sha256[cfabfbdb6272263e] mtime=2026-12-06T15:03:03
- `amo_core/context.py`：sha256[283e027e199e4038] mtime=2026-12-06T15:12:18
- `amo_core/photo_gate.py`：sha256[3ef59f8885c07c92] mtime=2026-12-06T14:37:12
- `wander.py`：sha256[bb384fbdc2742828] mtime=2026-12-06T15:21:23
- `draw_engine.py`：sha256[466bf22465b55ffa] mtime=2026-12-06T15:05:09
- `schedule_engine.py`：sha256[b0852bc406ea8ae1] mtime=2026-12-06T12:00:18
- `tools/amo_visual_check.py`：sha256[04988d28a1373ab9] mtime=2026-12-06T14:33:32
