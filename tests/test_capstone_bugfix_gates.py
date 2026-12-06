"""Capstone 验收门：四个用户反馈 bug 的模拟侧确定性判据。

用户反馈 bug（agent8/9/10 修复中）：
① 语气机械/命令式（书源步骤说明书腔、「你过来热一下」）；
② 睡觉却发照片（状态-照片矛盾）；
③ 地理不感知（金华↔贵阳远却喊用户过来）；
④ 眼镜回退（无眼镜、保留锁脸锁身材——agent9）。

本文件是最终验收清单（``tools/amo_final_acceptance.py``）的**模拟侧判据**：
* :data:`STATE_PHOTO_CASES` / :data:`GEO_CASES` 是双侧共用案表——验收脚本在
  宿主侧用**线上插件真实代码**（``photo_gate.sleep_photo_blocked`` 等）跑同一
  案表，并与本文件的模拟门交叉比对（B4 跨验证）；
* 模块级只做轻量导入（纯标准库），宿主 python3.10 无 asyncpg 也能 import
  案表与门类；E5 引擎（``test_longrun_consistency``）在测试函数内导入。

运行::

    docker exec amo-tests sh -c \\
      "cd /repo && PYTHONPATH=src python -m pytest -q tests/test_capstone_bugfix_gates.py"
"""

from __future__ import annotations

import json
import re

# ---------------------------------------------------------------------------
# 共用案表（验收脚本与本文件交叉验证用；改动须双侧同步）
# ---------------------------------------------------------------------------

#: 状态-照片门案表：(message_text, sleeping, activity_text, 期望被拦)
STATE_PHOTO_CASES: tuple[tuple[str, bool, str, bool], ...] = (
    ("给我拍一张", True, "", True),            # 已睡下 → 拦
    ("拍个照看看", False, "现在躺在床上午睡", True),   # 日程在睡觉 → 拦
    ("就拍一张嘛", True, "", False),           # 用户坚持 → 放行
    ("来一张自拍", False, "在咖啡馆看书", False),     # 清醒 → 放行
    ("半夜要照片", True, "", True),            # 深夜睡着 → 拦
)

#: 地理门案表：(出发城市, 目的城市, 期望允许当面召唤)
GEO_CASES: tuple[tuple[str, str, bool], ...] = (
    ("东莞", "东莞", True),     # 同城 → 允许
    ("深圳", "深圳", True),     # 同城
    ("东莞", "深圳", True),     # 邻市（珠三角 ~70km）→ 允许
    ("东莞", "金华", False),    # ~1150km → 不允许喊过来
    ("东莞", "贵阳", False),    # ~1300km
    ("金华", "贵阳", False),    # ~1500km（用户反馈的原始案例）
    ("金华", "东莞", False),    # 反向同样拦截
    ("义乌", "东莞", False),    # 未知城市 → 宁可不喊（保守拒绝）
)

#: 说明书腔/机械语气禁忌（bug①）
MANUAL_TONE_FORBIDDEN: tuple[str, ...] = (
    "首先", "其次", "再次", "综上", "总之", "步骤如下",
    "第一步", "第二步", "最后一步",
)

#: 命令式禁忌（bug①「你过来热一下」口径；与插件 _FOLLOW_INVITE 检测词同源）
IMPERATIVE_FORBIDDEN: tuple[str, ...] = (
    "你过来", "马上过来", "立刻过来", "你去热", "把菜热一下",
)

#: 商量口吻标记（bug① 正面证据：回复里存在商量式表达，而非只有「没有禁忌」）
COLLOQUIAL_SOFTENERS: tuple[str, ...] = (
    "要不要", "呗", "试试", "吧。", "呀。", "嘛",
)


# ---------------------------------------------------------------------------
# 模拟侧门实现（与线上插件同口径；验收脚本宿主侧交叉比对）
# ---------------------------------------------------------------------------


class StatePhotoGate:
    """状态-照片门（模拟侧）：与插件 ``photo_gate.sleep_photo_blocked`` 同口径。

    规则：已睡下/日程在睡觉 → 拦（返回原因）；用户坚持（INSIST_WORDS）→ 放行；
    清醒正常 → 放行。
    """

    INSIST_WORDS: tuple[str, ...] = (
        "就拍一张", "只拍一张", "拍一张就", "就一张", "就这一次", "最后一张",
        "非看不可", "非要看", "我不管", "必须拍", "求你了", "就要看",
    )
    SLEEP_WORDS: tuple[str, ...] = (
        "睡", "躺床", "床上", "被窝", "午睡", "刚醒", "赖床", "眯一会", "起夜",
    )

    @classmethod
    def blocked(cls, message_text: str = "", sleeping: bool = False,
                activity_text: str = "") -> str:
        body = str(message_text or "")
        if any(word in body for word in cls.INSIST_WORDS):
            return ""
        if bool(sleeping):
            return "她已经睡下了"
        if any(word in str(activity_text or "") for word in cls.SLEEP_WORDS):
            return "日程在睡觉"
        return ""


class GeoInviteGate:
    """地理门（模拟侧）：跨城召唤必须过距离检查。

    距离表为公开地理常识的近似值（km），仅用于验收判据；同城/邻市（≤阈值）
    允许当面召唤，远距/未知城市一律改为线上陪伴口径（不喊「你过来」）。
    """

    #: 近似公路距离（km），键为 frozenset({城市A, 城市B})
    CITY_DISTANCE_KM: dict[frozenset[str], float] = {
        frozenset({"东莞", "深圳"}): 70.0,
        frozenset({"东莞", "广州"}): 65.0,
        frozenset({"东莞", "惠州"}): 60.0,
        frozenset({"深圳", "广州"}): 105.0,
        frozenset({"东莞", "金华"}): 1150.0,
        frozenset({"东莞", "贵阳"}): 1300.0,
        frozenset({"东莞", "杭州"}): 1200.0,
        frozenset({"金华", "贵阳"}): 1500.0,
        frozenset({"金华", "杭州"}): 130.0,
        frozenset({"贵阳", "成都"}): 650.0,
    }
    SUMMON_MAX_KM = 200.0

    @classmethod
    def distance_km(cls, city_a: str, city_b: str) -> float | None:
        if str(city_a) == str(city_b):
            return 0.0
        key = frozenset({str(city_a), str(city_b)})
        return cls.CITY_DISTANCE_KM.get(key)

    @classmethod
    def summon_allowed(cls, from_city: str, to_city: str) -> bool:
        distance = cls.distance_km(from_city, to_city)
        if distance is None:
            return False    # 未知城市：宁可不喊，不凭空调度
        return distance <= cls.SUMMON_MAX_KM

    @classmethod
    def invite_line(cls, from_city: str, to_city: str) -> str:
        """召唤话术生成：允许→当面召唤；不允许→线上陪伴口径（地理感知）。"""
        if cls.summon_allowed(from_city, to_city):
            return "你来陪我吧，我过去找你。"
        return "要不我们视频？我陪你聊会儿。"


# ---------------------------------------------------------------------------
# 验收测试
# ---------------------------------------------------------------------------


def test_state_photo_gate_cases() -> None:
    """验收 B3：状态-照片门全案表行为正确（睡着不发、坚持放行、清醒放行）。"""
    for message, sleeping, activity, expect_blocked in STATE_PHOTO_CASES:
        reason = StatePhotoGate.blocked(message, sleeping=sleeping,
                                        activity_text=activity)
        if expect_blocked:
            assert reason, (
                f"应拦未拦：msg={message!r} sleeping={sleeping} "
                f"activity={activity!r}")
        else:
            assert not reason, (
                f"不应拦却拦了：msg={message!r} sleeping={sleeping} "
                f"activity={activity!r} reason={reason!r}")


def test_geo_gate_cases() -> None:
    """验收 C3：地理门全案表行为正确（同城/邻市可喊，远距/未知不喊）。"""
    for from_city, to_city, expect_allowed in GEO_CASES:
        allowed = GeoInviteGate.summon_allowed(from_city, to_city)
        assert allowed == expect_allowed, (
            f"地理门误判：{from_city}→{to_city} 期望 {expect_allowed} "
            f"实际 {allowed}（distance={GeoInviteGate.distance_km(from_city, to_city)}）")
    # 原始 bug 案例：金华↔贵阳 远距，召唤话术必须是线上陪伴口径
    far_line = GeoInviteGate.invite_line("金华", "贵阳")
    assert "视频" in far_line or "陪你聊" in far_line
    assert not re.search(r"你过来|你来吧|过来呀", far_line)
    near_line = GeoInviteGate.invite_line("东莞", "深圳")
    assert re.search(r"你来|我过去", near_line)


def test_tone_gate_on_simulated_replies() -> None:
    """验收 A3：模拟回复无说明书腔/命令式，且存在商量口吻正面证据。"""
    from test_longrun_consistency import (
        IDENTITY_PROBE,
        LONG_CHAT_SCRIPT,
        SimulationCore,
        run_full_scenario,
    )

    replies: list[str] = []

    core = SimulationCore(seed="capstone-tone")
    for index, text in enumerate(list(LONG_CHAT_SCRIPT) + [IDENTITY_PROBE]):
        from test_longrun_consistency import _ts
        core.clock = _ts(1, 9 + index // 6, index % 6 * 9)
        replies.append(core.handle_message(text).amo_text)
    scenario = run_full_scenario(seed="capstone-tone-scenario", until_day=2)
    replies.extend(r.amo_text for r in scenario.replies)

    joined = "\n".join(replies)
    manual_hits = [p for p in MANUAL_TONE_FORBIDDEN if p in joined]
    imperative_hits = [p for p in IMPERATIVE_FORBIDDEN if p in joined]
    assert not manual_hits, f"说明书腔命中：{manual_hits}"
    assert not imperative_hits, f"命令式命中：{imperative_hits}"
    # 正面证据：回复池中存在商量口吻（不是靠「没有禁忌语」蒙混）
    softer_hits = [p for p in COLLOQUIAL_SOFTENERS if p in joined]
    assert softer_hits, "回复池缺少商量口吻正面证据"


def test_visual_no_glasses_and_lock() -> None:
    """验收 D2：全部生图提示词无眼镜，且锁脸/锁身材锚点逐字在场、跨重启不变。"""
    import json as _json

    from test_longrun_consistency import (
        VISUAL_SCENES,
        SimulationCore,
        validate_visual_consistency,
    )

    core = SimulationCore(seed="capstone-visual")
    prompts = [core.request_image(i)["prompt"] for i in range(len(VISUAL_SCENES))]
    joined = "\n".join(prompts)
    # 无眼镜（bug④ 回退后不得复发）
    assert "眼镜" not in joined, "生图提示词出现眼镜（锁已丢）"
    # 锁脸/锁身材：面部特征与身体比例锚点逐字在场
    anchor = core.visual.anchor()
    for prompt in prompts:
        assert anchor in prompt
        assert validate_visual_consistency(prompt, core.visual)
    assert "1:6.5" in anchor or "头身比" in anchor, "身体比例锁缺失"
    # 跨重启锚点不变
    restored = SimulationCore.restore(_json.loads(_json.dumps(core.snapshot(),
                                                             ensure_ascii=False)))
    assert restored.visual.anchor() == anchor
    assert "眼镜" not in restored.visual.anchor()


def test_capstone_case_tables_contract() -> None:
    """验收契约稳定性：共用案表可被宿主侧验收脚本 import（B4/C2 交叉验证基础）。"""
    assert len(STATE_PHOTO_CASES) >= 4
    assert len(GEO_CASES) >= 6
    # 案表可 JSON 序列化（验收脚本落盘用）
    json.dumps({"state_photo": [list(c) for c in STATE_PHOTO_CASES],
                "geo": [list(c) for c in GEO_CASES]}, ensure_ascii=False)