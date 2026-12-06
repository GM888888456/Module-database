"""八股文拦截门（polish gate）。

润色后的成品在落库/发送前必须通过本门。设计原则（用户要求）：
**宁愿打回重生成，也不要发送八股文** —— 门是 fail-closed 的：命中硬拦截模式
立即判不通过；软性八股模式按累计次数超阈值判不通过。返回机读违规清单与
重生成提示，供编排器打回重写。

判定针对「真人聊天声音」：沈心沫的德江方言、口语、不完美、具体感官细节是
通过项；助手腔、客服腔、检索腔、模板化起承转合是拦截项。
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Iterable

# 硬拦截：助手/客服/AI/检索腔 —— 真人聊天几乎不会这样说，命中即打回。
HARD_BLOCK_PATTERNS: dict[str, str] = {
    "assistant_self_reference": r"作为(一个)?(人工智能|AI|助手|语言模型)|我是(一个)?(AI|人工智能|助手)|作为您的?",
    "service_counter": r"很高兴(为|帮)您|希望能(帮|帮助)到您|希望对您有帮助|如果(您|你)还有(其他)?问题|请随时(告诉|联系|询问)|还有什么(可以|能)帮(您|你)",
    "empathy_template": r"我(非常)?理解(您|你)的(感受|心情)|感同身受",
    "retrieval_transparency": r"根据(搜索|检索|数据库|提供的信息|检索到的|上下文)|结合(检索|搜索|以上|上述)|依据(检索|提供的)",
    "meta_announce": r"(让我|接下来|下面|首先)(我|为您|给您)(来|们)?(为您|给您)?(介绍|解答|分析|整理)|接下来我将|下面我将",
    "apology_loop": r"(非常|十分)抱歉(给您|造成)|对于(给您|带来的)(不便|困扰)",
}

# 软性八股：模板化起承转合/书面腔连接词 —— 单次出现可接受，累计超阈值打回。
SOFT_BLOCK_PATTERNS: dict[str, str] = {
    "formulaic_enumeration": r"首先[，,]?\s*.{0,40}?其次[，,]?\s*.{0,40}?最后|一方面.{0,60}?另一方面",
    "formulaic_conclusion": r"综上(所述|来说)|总的(来说|而言|说来)|总而言之|简而言之|概言之",
    "filler_emphasis": r"值得(注意|一提的是)|不难(发现|看出)|众所周知|不可(忽视|或缺)|至关重要|具有(深远|重要)的(意义|影响|作用)",
    "vague_hedge": r"在一定(程度|意义)上|某种程度(而言|来说)|从某种意义(上|来说)",
    "stiff_connector": r"然而|因此|此外|与此同时|换言之|据此可见",
}

DEFAULT_SOFT_THRESHOLD = 3


@dataclass
class PolishGateViolation:
    kind: str
    pattern: str
    matched: list[str] = field(default_factory=list)
    count: int = 0

    def to_dict(self) -> dict:
        return {
            "kind": self.kind,
            "pattern": self.pattern,
            "matched": self.matched[:5],
            "count": self.count,
        }


@dataclass
class PolishGateResult:
    passed: bool
    violations: list[PolishGateViolation] = field(default_factory=list)
    soft_total: int = 0
    soft_threshold: int = DEFAULT_SOFT_THRESHOLD
    regeneration_hint: str = ""

    def to_dict(self) -> dict:
        return {
            "passed": self.passed,
            "soft_total": self.soft_total,
            "soft_threshold": self.soft_threshold,
            "violations": [v.to_dict() for v in self.violations],
            "regeneration_hint": self.regeneration_hint,
        }


def _scan(text: str, patterns: dict[str, str]) -> list[PolishGateViolation]:
    violations: list[PolishGateViolation] = []
    for kind, pattern in patterns.items():
        matches = re.findall(pattern, text)
        if matches:
            flat = [m if isinstance(m, str) else "".join(m) for m in matches]
            violations.append(
                PolishGateViolation(kind=kind, pattern=pattern, matched=flat, count=len(flat))
            )
    return violations


def check_polished_answer(
    text: str,
    *,
    soft_threshold: int = DEFAULT_SOFT_THRESHOLD,
) -> PolishGateResult:
    """Return a fail-closed gate result for a polished answer.

    ``passed=False`` means: reject and regenerate (do not send/persist). The
    ``regeneration_hint`` lists the offending kinds so the retry can avoid them.
    """
    if not text or not text.strip():
        return PolishGateResult(
            passed=False,
            violations=[PolishGateViolation(kind="empty", pattern="(empty)")],
            regeneration_hint="回答为空；重新生成有实质内容的成品。",
        )

    hard = _scan(text, HARD_BLOCK_PATTERNS)
    soft = _scan(text, SOFT_BLOCK_PATTERNS)
    soft_total = sum(v.count for v in soft)

    violations = hard + soft
    passed = not hard and soft_total <= soft_threshold
    hint = ""
    if not passed:
        kinds = sorted({v.kind for v in violations})
        hint = (
            "打回重生成：避免 " + "、".join(kinds) +
            "。改用沈心沫的真人声音：德江方言/口语、具体感官细节、不完美表达；"
            "不要助手腔、客服腔、检索腔与模板化起承转合。"
        )
    return PolishGateResult(
        passed=passed, violations=violations,
        soft_total=soft_total, soft_threshold=soft_threshold,
        regeneration_hint=hint,
    )


def gate_many(texts: Iterable[str], **kwargs) -> list[PolishGateResult]:
    return [check_polished_answer(t, **kwargs) for t in texts]
