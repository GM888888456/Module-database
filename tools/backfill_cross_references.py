#!/usr/bin/env python3
"""批量回填 knowledge_documents / knowledge_document_chunks 交叉引用（迁移 066）。

背景：066 建好 related_entity/fact/concept/decision_ids 四列与概念图谱后，
384 篇知识文档只有 seed 的 2-3 篇挂了引用。本脚本按确定性规则批量回填，
让「课本/科学/生活常识/抉择/风土」与概念、人物、事实、抉择事件互联。

规则（全部确定性、可复算）：
  ① 概念：课本按「学段·学科·主题」挂学科概念；科学挂技术概念；
     生活常识/心理挂新建的原理/理论概念（append-only INSERT，固定 UUID，
     续 seed 序列 a1000000-…-0000000000NN）；网络黑话按（聊天/游戏/圈/群
     黑话）挂伞概念，伞概念别名=全部对应词条（可被 ILIKE 直跳命中）。
  ② 实体：life_decisions 全挂沈心沫+墨辞烟；其余按文档文本（标题+块）
     命中实体 canonical_name（含无歧义别名「阿墨」）挂载。
  ③ 事实：bio_profile:school_knowledge 按（学段,学科,主题）挂对应课本；
     food/geography 事实按名称/地域命中挂风土·乡土文档（限 domain）；
     产品/公司/模型事实按 predicate 挂 life_decisions 抉择文档与科学文档；
     languages/婚姻/学历等个人事实挂对应抉择文档。
  ④ 抉择：life_decisions 文档标题与 timeline_events「抉择点｜」标题精确互配；
     课本/科学/生活/心理/社科按主题挂她的抉择/经历事件。
  ⑤ 幂等：新值 = 既有 ∪ 计算值（排序去重）；概念 INSERT 固定 UUID +
     ON CONFLICT (id) DO NOTHING；重跑结果不变。

安全：只 UPDATE related_*_ids 四列，不动 source_id（唯一约束）；
UPDATE 在事务内临时 DISABLE immutable 触发器再恢复（表为 append-only）；
account_knowledge_storage 容量触发器保持启用（GROWTH 分区余量充足）。

用法：
  python3 tools/backfill_cross_references.py            # 干跑，打印计划与计数
  python3 tools/backfill_cross_references.py --apply    # 备份→插概念→回填→校验
"""
from __future__ import annotations

import argparse
import csv
import io
import json
import re
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

PSQL = [
    "docker", "exec", "-i", "amo-data-platform-postgres-1",
    "psql", "-U", "amo_data", "-d", "amo_data",
    "-v", "ON_ERROR_STOP=1", "--no-psqlrc", "-q", "-X",
]

REPO = Path(__file__).resolve().parents[1]
BACKUP_ROOT = REPO / "backups"

SHEN_XINMO = "0090fa37-e037-48b2-b696-f53f54ceb6b4"
MO_CIYAN = "c81de74d-20cf-4a33-b620-1998a57d903a"

# 抉择事件 id（与 life_decisions 文档「抉择点｜」标题一一对应）。
EV = {
    "读不舍手": "1b99b825-46e0-55a1-9855-2a769c9b7eab",
    "先打工": "9c879c61-58c1-504c-8b82-5237178c0db2",
    "创智慧幻方": "fc3f9abb-6be4-5355-b482-13ae5492537b",
    "叫智慧幻方": "26acbbcd-40ff-507d-945b-7677a3322c24",
    "结婚": "2c18aa37-6527-5589-8dd3-79104e0a975c",
    "数据红线": "4b3a148c-95a6-59d1-a641-1619b3a2872a",
    "落地杭州": "03db2023-b41a-54a3-9a5a-45c24f824ab2",
    "公司规模": "1209240e-b316-58b0-abde-ea3688cb0cbe",
    "拿天使": "ed939f06-3413-5b3e-a1ba-8d7ab9c4d3f7",
    "留学御茶水": "1a952a72-28ca-59e7-8e8d-59c20371119e",
    "转做阅读": "09e07b91-cd25-5a78-95bc-b8626447d69e",
    "自研模型": "54ef22cd-ddba-5696-acbb-c29c7192fde3",
    "招人": "040f165e-efa8-52cf-be59-eedb3759d75c",
    "选计算机": "1714abb1-6edc-5d8f-84c3-927a4f9389ce",
    "初中毕业分开": "722ddafb-c96c-54ad-82af-3bab0c95f37c",
    "她去日本": "c233c36e-550c-5d6c-83d3-9a4c5687de64",
    "金华挣钱": "fe7a129b-a7d4-58bb-b7be-9d1bd0cc0abd",
    "怎么认识": "ce2fcbee-e975-517a-8b1e-5c925917fe96",
    "发工资前夜": "4ae5d36a-6348-5772-8850-88814e4e5fb7",
    "第一桶金": "a8d10fd9-875a-525e-8030-10a5e5ed2234",
    "选专业": "79d01f94-891f-5cb4-932b-baf681275029",
    "高材生": "52388fa9-cb51-5ee7-aea9-ad9827fb35df",
    "凝冻2008": "736f3410-dc09-5ef9-be29-a8aa10beeea1",
    "凝冻过年": "be37b361-1c7e-5222-bd92-4aa4479752ee",
}

# ---------------------------------------------------------------------------
# ① 新建概念（append-only INSERT，固定 UUID）
#    (hex, domain, subject, concept_key, title, definition, aliases)
# ---------------------------------------------------------------------------
NEW_CONCEPTS: list[tuple[str, str, str, str, str, str, list[str]]] = [
    # --- 科学：梯度下降（验收锚点概念，INSERT 时即挂概念边/人物/抉择）---
    ("09", "science", "machine_learning", "gradient_descent", "梯度下降",
     "机器学习最常用的优化算法：沿损失函数负梯度方向迭代更新参数，学习率控制步长；反向传播借助链式法则求梯度。",
     ["gradient descent", "最优化方法", "反向传播"]),
    # --- 生活常识原理概念（21）---
    ("0A", "life", "life_principle", "empty_stomach_alcohol", "空腹饮酒与酒精吸收",
     "空腹时胃排空快、酒精脱抑制作用弱，吸收更快，血酒精浓度峰值更高，对胃黏膜与血糖波动更明显。",
     ["空腹喝酒", "酒精吸收"]),
    ("0B", "life", "life_principle", "disinfectant_principle", "消毒剂原理：碘伏与酒精",
     "碘伏靠碘的氧化作用杀菌、刺激小可直接用于伤口；75% 酒精使蛋白质变性，但对破损组织刺激大。",
     ["碘伏", "伤口消毒", "酒精消毒"]),
    ("0C", "life", "life_principle", "borrow_reciprocity", "借还互惠规范",
     "借用归还维系互惠信任：借出承担损失风险、归还是信用信号，破坏一次会抬高此后所有借贷的心理成本。",
     ["借东西要还", "互惠规范"]),
    ("0D", "life", "life_principle", "turn_taking", "倾听与话轮交替",
     "会话分析中的话轮转换系统：话轮未结束时插入即打断，抬高对方认知负荷；听完再接话降低误解与冲突。",
     ["不要打断别人", "话轮交替"]),
    ("0E", "life", "life_principle", "solanine_toxin", "龙葵素与块茎毒素",
     "土豆发芽、见光变绿后龙葵素（糖苷生物碱）骤增，耐高温常规烹饪，摄入后引起咽喉灼烫、呕吐与神经症状。",
     ["龙葵素", "发芽土豆", "糖苷生物碱"]),
    ("0F", "life", "life_principle", "microwave_metal", "微波加热与金属反射",
     "微波使水分子高频振动产热；金属表面自由电子反射微波并积聚电荷，尖端放电产生电弧，损坏磁控管。",
     ["微波炉金属", "微波反射", "电弧"]),
    ("10", "life", "life_principle", "hydration_fluid", "发热补水与代谢",
     "发热与呼吸加快使不显性失水增加，补水维持血容量与黏膜屏障、助代谢散热；温开水防脱水与电解质紊乱。",
     ["感冒喝水", "不显性失水"]),
    ("11", "life", "life_principle", "combustion_triangle", "燃烧三要素与灭火",
     "燃烧需可燃物、助燃剂、着火点三要素齐备；水入热油瞬间汽化膨胀把油滴带出燃烧区——油锅起火应盖锅盖隔绝氧气。",
     ["油锅起火", "燃烧三要素", "隔绝氧气"]),
    ("12", "life", "life_principle", "mold_growth", "霉菌滋生与清洁",
     "洗衣机内筒潮湿残留皂垢与纤维，是霉菌与细菌的温床；定期高温清槽打断其生物膜生长周期。",
     ["洗衣机清槽", "霉菌", "生物膜"]),
    ("13", "life", "life_principle", "hot_pan_cold_oil", "热锅冷油与防粘",
     "金属毛细孔受热膨胀张开，冷油下锅先润孔并在锅面形成油膜，蛋白质不易与金属直接结合——即防粘与控温。",
     ["热锅冷油", "防粘", "油膜"]),
    ("14", "life", "life_principle", "burn_first_aid", "烧烫伤五字处理",
     "冲（流动水降温）、脱（移除饰物）、泡（疼痛时浸泡）、盖（清洁敷料保护）、送（大面积或化学烧伤送医）；核心是尽快带走余热、减深度损伤。",
     ["烧烫伤", "冲脱泡盖送", "烫伤处理"]),
    ("15", "life", "life_principle", "circadian_endocrine", "昼夜节律与内分泌",
     "熬夜推迟褪黑素分泌、打乱生长激素与皮质醇节律，影响血糖调节与免疫；内分泌紊乱先从睡眠节律调起。",
     ["熬夜", "昼夜节律", "褪黑素", "内分泌"]),
    ("16", "life", "life_principle", "gas_explosion_limit", "燃气爆炸极限与电火花",
     "燃气泄漏在空气中达爆炸极限（天然气约 5%-15%）时，开关电闸的微小电弧即可点燃；先关阀开窗通风、不动任何电器。",
     ["燃气泄漏", "爆炸极限", "电火花"]),
    ("17", "life", "life_principle", "cross_contamination", "交叉污染与食品安全",
     "生熟分开防止生食携带的沙门氏菌等经刀具、砧板、容器转移到即食食品；冷藏温度与时间抑制致菌繁殖。",
     ["生熟分开", "交叉污染", "沙门氏菌"]),
    ("18", "life", "life_principle", "baking_soda_stain", "小苏打去渍原理",
     "白衣服发黄多因皮脂残留氧化；小苏打（碳酸氢钠）弱碱环境皂化油脂并松动附着，配合浸泡还原纤维白度。",
     ["小苏打", "衣服发黄", "去渍"]),
    ("19", "life", "life_principle", "blanching_deodorizing", "焯水与腥味物质",
     "肉冷水下锅缓慢升温，血水与腥味物质（三甲胺、残留血液）随温度升高析出成浮沫；热水下锅表面蛋白骤凝锁住腥味。",
     ["冷水焯水", "去腥", "三甲胺"]),
    ("20", "life", "life_principle", "electric_shock_rescue", "触电急救与断电",
     "人体是导体，直接拉拽触电者会形成电流通路；先断电（总闸/干燥木棒挑开电线）再施救，同时呼叫急救。",
     ["触电急救", "先断电", "救人"]),
    ("21", "life", "life_principle", "specific_apology", "具体道歉与关系修复",
     "有效道歉包含具体悔过对象、行为与补救；含糊道歉易被感知为敷衍，修复效果差。",
     ["道歉要具体", "关系修复"]),
    ("22", "life", "life_principle", "handwashing_pathogens", "洗手与病原传播",
     "手是接触传播的主要媒介；流动水+机械摩擦移除手部暂居菌与病原体，饭前便后洗手切断粪-口与接触传播链。",
     ["饭前洗手", "病原传播", "接触传播"]),
    ("23", "life", "life_principle", "pressure_cooker", "压力锅压力原理",
     "密封加压使水的沸点升高（约 110-120℃）加快烹煮；强行开盖时锅内压力骤释、过热液体瞬间闪蒸喷发——必须泄压再开。",
     ["高压锅", "沸点", "泄压"]),
    ("24", "life", "life_principle", "nonstick_coating", "不粘锅涂层与养护",
     "不粘锅涂层（PTFE 等）低表面能防粘；铁铲刮擦破坏涂层并暴露铝基底，空烧超过涂层耐受温度会加速分解。",
     ["不粘锅", "铁铲", "PTFE", "涂层养护"]),
    # --- 网络黑话伞概念（4，别名=全部对应词条，INSERT 时并入）---
    ("25", "slang", "internet_slang", "chat_slang", "聊天黑话",
     "日常聊天中的缩写、谐音、情绪化表达总称（233/yyds/xswl/破防/真香…），多经由弹幕、微博、短视频扩散。",
     []),
    ("26", "slang", "internet_slang", "game_slang", "游戏黑话",
     "竞技与电子游戏术语进入日常语言（一血/上分/五杀/补刀/越塔/苟/老六…），常隐喻职场与协作情境。",
     []),
    ("27", "slang", "internet_slang", "fan_slang", "圈黑话",
     " fandom/同人/追星与互联网行业社群用语（CP/二创/入坑/产粮/删库跑路/灰度/回滚/炼丹…），圈层识别功能强。",
     []),
    ("28", "slang", "internet_slang", "forum_slang", "群黑话",
     "论坛、群组与楼盖文化用语（沙发/板凳/前排/盖楼/挖坟/鞭尸/借楼/插楼/火钳留名…），沿 BBS 时代沿用至今。",
     []),
    # --- 心理/哲学概念（32，与 psych_philosophy 文档一一对应）---
    ("29", "psych_philosophy", "relationships", "intimate_boundaries", "亲密关系中的边界",
     "融合与独立的平衡：边界过软导致自我感丧失，过硬阻断亲密；成熟关系在「我们」与「我」之间弹性切换。",
     ["边界", "融合与独立"]),
    ("2A", "psych_philosophy", "personality", "big_five_traits", "大五人格特质",
     "开放性、尽责性、外向性、宜人性、神经质五维描述人格；特质论与情境论之争聚焦行为跨情境一致性。",
     ["大五", "OCEAN", "人格特质"]),
    ("2B", "psych_philosophy", "identity", "values_narrative_identity", "价值观澄清与叙事身份",
     "价值观澄清帮助在权衡中识别真正看重什么；叙事身份把经历整合成连贯自我故事——「知道自己是谁」。",
     ["价值观澄清", "叙事身份"]),
    ("2C", "psych_philosophy", "relationships", "gottman_four_horsemen", "戈特曼四骑士",
     "预测关系破裂的四种沟通姿态：批评、 contempt、防御与冷战；修复尝试（幽默、直接道歉、肢体接触）是解药。",
     ["四骑士", "批评", "防御", "冷战", "修复尝试"]),
    ("2D", "psych_philosophy", "relationships", "attachment_theory", "依恋理论",
     "从婴儿陌生情境（安全/回避/矛盾/混乱）到成人亲密风格（安全/焦虑/回避/混乱）；早期内部工作模型影响成年关系。",
     ["陌生情境", "焦虑型", "回避型", "内部工作模型"]),
    ("2E", "psych_philosophy", "empathy", "cognitive_affective_empathy", "认知共情与情绪共情",
     "认知共情是推断他人状态的「读心」，情绪共情是被感染共同感受；安慰误区常出在用错通道（说教 vs 共情）。",
     ["认知共情", "情绪共情", "安慰"]),
    ("2F", "psych_philosophy", "motivation", "self_determination_flow", "自我决定理论与心流",
     "自主、胜任、归属三大心理需求驱动内在动机；技能与挑战匹配时进入忘我的心流状态。",
     ["自我决定", "心流", "内在动机"]),
    ("30", "psych_philosophy", "stress", "stress_response", "压力反应与管理",
     "威胁 vs 挑战评价决定心血管反应模式；恢复（睡眠、放松）与成长（压力接种）是管理两翼。",
     ["威胁反应", "挑战反应", "压力接种"]),
    ("31", "psych_philosophy", "feedback", "sbi_feedback", "SBI反馈与心理安全",
     "Situation-Behavior-Impact 结构让反馈具体不评判；心理安全让反馈与犯错可以被公开讨论。",
     ["SBI", "feedforward", "心理安全"]),
    ("32", "psych_philosophy", "attraction", "attraction_psychology", "吸引力心理学",
     "proximity（曝光效应）、相似性与唤醒错误归因（吊桥效应）共同塑造初始吸引。",
     ["曝光效应", "吊桥效应", "唤醒错误归因"]),
    ("33", "psych_philosophy", "philosophy", "confucian_ren_li", "孔子的仁礼与恕道",
     "仁为内在自觉、礼为外在规范、恕为「己所不欲勿施于人」的推己之道；克己复礼为仁。",
     ["仁", "礼", "恕道", "己所不欲勿施于人"]),
    ("34", "psych_philosophy", "philosophy", "existentialism", "存在主义",
     "存在先于本质：人先存在后经选择定义自己；自由随之带来责任与焦虑（萨特、加缪）。",
     ["存在先于本质", "自由与责任", "萨特"]),
    ("35", "psych_philosophy", "cognition", "attribution_error", "归因错误",
     "基本归因错误高估人格、低估情境；行动者-观察者不对称：看别人是「他怎样」，看自己是「环境怎样」。",
     ["基本归因错误", "行动者-观察者"]),
    ("36", "psych_philosophy", "philosophy", "first_principles", "第一性原理与思想实验",
     "把问题拆到不可再拆的基本事实再重构（vs 类比推理）；思想实验（缸中之脑、电车难题）以想象检验原则。",
     ["第一性原理", "思想实验", "辩证追问"]),
    ("37", "psych_philosophy", "relationships", "pursuit_withdrawal", "追-逃循环",
     "依恋焦虑一方追、回避一方逃，追逐激发更逃的负反馈环；破环点在追者停追、逃者主动靠近。",
     ["追逃循环", "依恋模式"]),
    ("38", "psych_philosophy", "emotion", "cognitive_appraisal_emotion", "情绪认知评价理论",
     "情绪不是事件直接引发，而是认知评价（是否相关、能否应对）先行；生理唤醒+认知标签共同成情绪。",
     ["认知评价", "情绪二因论"]),
    ("39", "psych_philosophy", "emotion", "emotion_regulation", "情绪调节与认知重评",
     "Gross 过程模型：情境选择→修正→注意分配→认知重评→反应调节；重评发生在早端、成本最低效果最稳。",
     ["Gross", "认知重评", "过程模型"]),
    ("40", "psych_philosophy", "growth", "growth_mindset", "成长型思维",
     "能力可塑（growth）vs 能力固定（fixed）信念；「尚未」（not yet）把失败重估为学习路径上的位置。",
     ["成长型思维", "固定型思维", "not yet"]),
    ("41", "psych_philosophy", "philosophy", "stoic_dichotomy", "斯多葛控制二分法",
     "二分可控与不可控：对可控尽人事、对不可控保持宁静；情绪即判断——扰乱我们的是对事件的判断而非事件。",
     ["控制二分法", "情绪即判断", "埃皮克提图"]),
    ("42", "psych_philosophy", "relationships", "love_languages", "爱的语言",
     "五种表达与接收方式：肯定话语、陪伴时间、礼物、行动服务、身体接触；错频付出是「爱了但没说到」的主因。",
     ["五种爱的语言", "爱的表达"]),
    ("43", "psych_philosophy", "communication", "active_listening", "积极倾听",
     "倾听层次（虚应→内容→共情）；复述确认与开放式提问让对方感到被理解，减少防御。",
     ["倾听层次", "复述", "开放式提问"]),
    ("44", "psych_philosophy", "self", "self_compassion", "自我关怀",
     "像对待好朋友一样对待自己：共同人性（人人都会失败）、正念（不排斥痛苦）、自我善待（vs 自我批判）。",
     ["自我关怀", "自我善待"]),
    ("45", "psych_philosophy", "self", "task_separation", "课题分离",
     "阿德勒：分清「谁的课题」——别人的评价是别人的课题；干涉课题是人际冲突的根源，也是边界练习。",
     ["课题分离", "阿德勒", "谁的课题"]),
    ("46", "psych_philosophy", "philosophy", "socratic_questioning", "苏格拉底式提问",
     "通过追问暴露对方（与自己）信念中的矛盾，产婆术助产思想；「认识你自己」是德尔斐神庙的起点。",
     ["产婆术", "认识你自己", "苏格拉底反诘"]),
    ("47", "psych_philosophy", "communication", "i_messages", "「我」信息与表达",
     "描述行为+说明感受+表达需要+提出请求，替代「你总是」式评判；金字塔结构结论先行降低认知负荷。",
     ["我信息", "描述不评价", "金字塔结构"]),
    ("48", "psych_philosophy", "cognition", "cognitive_biases", "认知偏差与启发式",
     "启发式（锚定、可得性、代表性）是认知经济的捷径，也是系统性偏离的来源。",
     ["启发式", "锚定效应", "可得性"]),
    ("49", "psych_philosophy", "cognition", "cognitive_dissonance", "认知失调",
     "行为与态度不一致产生心理不适，人倾向调整态度或为行为辩护（酸葡萄/甜柠檬）。",
     ["认知失调", "自我辩护"]),
    ("50", "psych_philosophy", "memory", "memory_laws", "记忆规律",
     "艾宾浩斯遗忘曲线先快后慢；间隔效应与提取练习比重读有效；记忆是重构而非回放（误导信息效应）。",
     ["遗忘曲线", "间隔效应", "记忆重构"]),
    ("51", "psych_philosophy", "negotiation", "negotiation_batna", "谈判与BATNA",
     "立场之争常两败俱伤，聚焦利益找互补整合；BATNA（谈判协议最佳替代方案）决定你的底线与底气。",
     ["BATNA", "立场与利益", "整合谈判"]),
    ("52", "psych_philosophy", "logic", "logic_fallacies", "逻辑有效性与谬误",
     "有效性看推理形式而非内容真实；常见谬误：稻草人、滑坡、诉诸权威、以偏概全、假二难。",
     ["有效性", "谬误", "稻草人"]),
    ("53", "psych_philosophy", "philosophy", "daoist_wuwei", "道家无为",
     "道法自然：无为不是不做，是不妄为、顺着事物纹理用力；「反者道之动」——物极必反，柔弱胜刚强。",
     ["道法自然", "无为", "反者道之动"]),
    ("54", "psych_philosophy", "relationships", "long_term_relationship", "长期关系维护",
     "从激情爱（多巴胺风暴）到伴侣爱（催产素依恋）；意义共建（共同目标、仪式、叙事）让关系穿越平淡期。",
     ["激情爱", "伴侣爱", "意义共建"]),
    ("55", "psych_philosophy", "communication", "nonviolent_communication", "非暴力沟通",
     "观察（不评判）→感受（不是想法）→需要（感受的根源）→请求（具体可行）；卢森堡四步。",
     ["NVC", "观察感受需要请求", "卢森堡"]),
]

# 梯度下降概念的图谱边（INSERT 时按标题解析为既有 id）。
GRADIENT_DESCENT_EDGES = {
    "related_concept_titles": ["导数", "监督学习", "神经网络"],
    "related_entity_titles": ["沈心沫"],
    "related_decision_ids": [EV["自研模型"]],
}

# ---------------------------------------------------------------------------
# ② 文档→概念规则
# ---------------------------------------------------------------------------
TEXTBOOK_CONCEPTS = {
    ("小学", "数学"): ["四则运算", "分数", "面积", "几何"],
    ("小学", "科学"): ["物质科学", "生命科学"],
    ("小学", "英语"): ["自然拼读", "日常交际用语"],
    ("小学", "语文"): ["识字写字", "阅读理解"],
    ("初中", "化学"): ["元素", "化学方程式"],
    ("初中", "历史"): ["中国古代史", "世界近现代史"],
    ("初中", "地理"): ["气候"],
    ("初中", "数学"): ["代数", "几何"],
    ("初中", "物理"): ["力", "电学", "光学"],
    ("初中", "生物"): ["细胞", "生态系统"],
    ("初中", "英语"): ["英语时态", "从句"],
    ("初中", "语文"): ["阅读理解", "写作"],
    ("高中", "化学"): ["有机化学", "化学平衡"],
    ("高中", "数学"): ["函数", "导数", "概率"],  # 「函数」取 ed84ec04（变量依赖定义）
    ("高中", "物理"): ["电磁学", "近代物理"],
    ("高中", "生物"): ["遗传学", "细胞", "稳态"],
    ("高中", "英语"): ["从句", "非谓语动词", "虚拟语气"],
    ("高中", "语文"): ["阅读理解", "写作", "议论文写作", "高中文言文"],
}
TEXTBOOK_CS_CONCEPTS = {
    "操作系统": ["进程", "死锁"],
    "数据库": ["事务", "范式"],
    "数据结构": ["数据结构", "排序算法"],
    "机器学习": ["监督学习", "神经网络"],
    "离散数学": ["图论", "数理逻辑", "离散数学"],
    "算法": ["动态规划", "贪心算法", "算法复杂度"],
    "组成": ["中央处理器", "流水线"],
    "编译": ["词法分析", "语法分析"],
    "网络": ["HTTP", "TCP/IP"],
    "软件工程": ["软件工程", "敏捷开发"],
}
STUDY_CONCEPTS = {
    "留学衔接·专业文献检索与阅读": ["文献综述", "同行评审"],
    "留学衔接·学术英语与论文写作": ["学术英语", "IMRaD"],
    "留学衔接·跨文化学术交际": ["学术礼仪", "跨文化交际"],
}
SCIENCE_CONCEPTS = {
    "半导体与晶体管": ["近代物理"],
    "布尔电路": ["数理逻辑"],
    "微积分：导数": ["导数", "梯度下降"],
    "操作系统：进程/线程": ["进程", "死锁"],
    "数据库：ACID": ["事务", "范式"],
    "机器学习原理": ["监督学习", "神经网络", "梯度下降"],
    "概率统计：贝叶斯": ["概率"],
    "电磁学：为什么可以无线传输": ["电学", "电磁学"],
    "离散数学：图灵机": ["离散数学", "数理逻辑"],
    "算法复杂度与P/NP": ["算法复杂度"],
    "编译原理：正则表达式": ["词法分析", "语法分析", "离散数学"],
    "计算机网络：TCP三次握手": ["TCP/IP", "HTTP"],
    "逻辑基础：布尔代数": ["数理逻辑"],
    "量子计算概念": ["近代物理"],
}
LIFE_CONCEPTS = {
    "为什么不粘锅不能用铁铲": ["不粘锅涂层与养护"],
    "为什么不能空腹喝大量酒": ["空腹饮酒与酒精吸收"],
    "为什么伤口消毒用碘伏不用酒精": ["消毒剂原理：碘伏与酒精"],
    "为什么借东西要还": ["借还互惠规范"],
    "为什么别人说话别打断": ["倾听与话轮交替"],
    "为什么土豆发芽不能吃": ["龙葵素与块茎毒素"],
    "为什么微波炉不能放金属": ["微波加热与金属反射"],
    "为什么感冒要多喝水": ["发热补水与代谢"],
    "为什么油锅起火不能浇水": ["燃烧三要素与灭火"],
    "为什么洗衣机要定期清槽": ["霉菌滋生与清洁"],
    "为什么炒菜要热锅冷油": ["热锅冷油与防粘"],
    "为什么烧烫伤要冲脱泡盖送": ["烧烫伤五字处理"],
    "为什么熬夜伤身": ["昼夜节律与内分泌"],
    "为什么燃气泄漏不能开灯": ["燃气爆炸极限与电火花"],
    "为什么生熟要分开": ["交叉污染与食品安全"],
    "为什么白衣服发黄要用小苏打": ["小苏打去渍原理"],
    "为什么肉要冷水焯水去腥": ["焯水与腥味物质"],
    "为什么触电要先断电再救人": ["触电急救与断电"],
    "为什么道歉要具体": ["具体道歉与关系修复"],
    "为什么饭前要洗手": ["洗手与病原传播"],
    "为什么高压锅不能强行开盖": ["压力锅压力原理"],
}
PSYCH_CONCEPTS = {
    "亲密关系中的边界": ["亲密关系中的边界"],
    "人格心理学：大五": ["大五人格特质"],
    "价值观澄清与叙事身份": ["价值观澄清与叙事身份"],
    "伴侣冲突": ["戈特曼四骑士"],
    "依恋理论：从婴儿": ["依恋理论"],
    "共情：认知共情": ["认知共情与情绪共情"],
    "动机：自我决定": ["自我决定理论与心流"],
    "压力管理": ["压力反应与管理"],
    "反馈：SBI": ["SBI反馈与心理安全"],
    "吸引力心理学": ["吸引力心理学"],
    "孔子：仁、礼与恕道": ["孔子的仁礼与恕道"],
    "存在主义": ["存在主义"],
    "归因错误": ["归因错误"],
    "思辨方法": ["第一性原理与思想实验"],
    "恋爱中的依恋模式": ["追-逃循环", "依恋理论"],
    "情绪理论：认知评价": ["情绪认知评价理论"],
    "情绪调节": ["情绪调节与认知重评"],
    "成长型思维": ["成长型思维"],
    "斯多葛": ["斯多葛控制二分法"],
    "爱的语言": ["爱的语言"],
    "积极倾听": ["积极倾听"],
    "自我关怀": ["自我关怀"],
    "自我边界与课题分离": ["课题分离"],
    "苏格拉底": ["苏格拉底式提问"],
    "表达：「我」信息": ["「我」信息与表达"],
    "认知偏差": ["认知偏差与启发式"],
    "认知失调": ["认知失调"],
    "记忆规律": ["记忆规律"],
    "谈判与妥协": ["谈判与BATNA"],
    "逻辑基础：有效性": ["逻辑有效性与谬误"],
    "道家：道法自然": ["道家无为"],
    "长期关系维护": ["长期关系维护"],
    "非暴力沟通": ["非暴力沟通"],
}
EXTRA_CONCEPTS = {
    "实用技能四：急救与应急": ["烧烫伤五字处理", "触电急救与断电"],
    "南方气候与生活": ["气候"],
    "文化·二十四节气": ["气候"],
    "文化·诸子百家": ["孔子的仁礼与恕道", "道家无为"],
    "中国地理·气候与河流": ["气候"],
    "世界地理·大国与自然地理条件": ["气候"],
    "世界史·": ["世界近现代史"],
    "中国史·朝代脉络": ["中国古代史"],
    "网络文化一": ["聊天黑话"],
    "网络文化二": ["聊天黑话", "圈黑话"],
    "网络文化三": ["聊天黑话", "圈黑话"],
    "网络文化四": ["圈黑话"],
    "网络文化五": ["聊天黑话"],
    "网络文化六": ["聊天黑话"],
    "网络文化七": ["群黑话"],
    "网络文化八": ["聊天黑话"],
    "抉择点｜为什么做「读不舍手」": ["模型算力与数字阅读"],
    "抉择点｜为什么砍掉第一个方向转做阅读": ["模型算力与数字阅读"],
}
SLANG_CATEGORY = {"聊天黑话": "聊天黑话", "游戏黑话": "游戏黑话",
                  "圈黑话": "圈黑话", "群黑话": "群黑话"}

# ---------------------------------------------------------------------------
# ④ 抉择主题挂载（文档标题子串 → 抉择事件 key）
# ---------------------------------------------------------------------------
DECISION_THEMED = {
    "大学·计算机": ["选计算机"],
    "离散数学：图灵机": ["选计算机"],
    "算法复杂度与P/NP": ["选计算机"],
    "编译原理：正则表达式": ["选计算机"],
    "计算机网络：TCP三次握手": ["选计算机"],
    "操作系统：进程/线程": ["选计算机"],
    "数据库：ACID": ["选计算机"],
    "机器学习原理": ["选计算机", "自研模型"],
    "微积分：导数": ["自研模型"],
    "留学衔接": ["留学御茶水"],
    "语文课本知识": ["读不舍手", "转做阅读"],
    "南方气候与生活": ["凝冻2008", "凝冻过年"],
    "储蓄、投资、保险、税务": ["拿天使"],
    "资产配置与家庭": ["拿天使"],
    "刑法常识与经济法": ["拿天使"],
    "民法常识": ["结婚", "招人", "数据红线"],
    "求职、简历、面试": ["先打工"],
    "职场劳动权益": ["先打工"],
    "亲密关系中的边界": ["结婚", "怎么认识"],
    "伴侣冲突": ["结婚", "怎么认识", "金华挣钱"],
    "依恋理论：从婴儿": ["结婚", "怎么认识"],
    "恋爱中的依恋模式": ["结婚", "怎么认识"],
    "爱的语言": ["结婚", "怎么认识"],
    "长期关系维护": ["结婚", "怎么认识", "金华挣钱"],
    "吸引力心理学": ["怎么认识"],
}

# ---------------------------------------------------------------------------
# ③ 事实挂载规则
# ---------------------------------------------------------------------------
GEO_KEYWORDS = ["德江", "复兴", "贾村", "铜仁", "贵阳", "煎茶", "佛山",
                "梵净山", "九龙洞", "许家湾", "田家坳", "梅子小学",
                "复兴中学", "铜仁一中"]
GEO_DOMAINS = {"humanities", "customs_current"}
FOOD_DOMAINS = {"customs_current"}


def school_fact_docs(stage: str, subject: str, topic: str) -> list[str]:
    """bio_profile:school_knowledge 事实 → 文档标题子串。"""
    if stage == "PRIMARY":
        if subject == "数学":
            return ["小学·数学"]
        if subject == "语文":
            docs = ["语文课本知识"]
            if any(k in topic for k in ("写字", "阅读", "看图写话", "背诵")):
                docs.append("小学·语文")
            return docs
        if subject == "英语":
            return ["小学·英语"]
        if subject == "家乡地理":
            return ["乡土地理·贵州与铜仁德江", "德江县风土"]
        if subject == "急救常识":
            return ["实用技能四：急救与应急", "为什么烧烫伤要冲脱泡盖送"]
        if subject == "民俗":
            return ["节日节气与生活日历", "文化·传统节日", "文化·民俗与民间工艺"]
        if subject == "音乐":
            return ["艺术·音乐基础"]
        return []
    if stage == "MIDDLE":
        if subject == "数学":
            return ["初中·数学"]
        if subject == "语文":
            return ["初中·语文"]
        if subject == "英语":
            return ["初中·英语"]
        if subject == "物理":
            return ["初中·物理"]
        if subject == "化学":
            return ["初中·化学"]
        if subject == "历史":
            docs = ["初中·历史"]
            if "三国" in topic:
                docs.append("文化·四大名著")
            return docs
        if subject == "地理":
            return ["中国地理·地形三级阶梯", "中国地理·气候与河流"]
        if subject == "生物":
            return ["初中·生物"]
        if subject == "政治":
            return ["政体与国家制度总论", "中国政治制度与国际关系常识"]
        if subject == "计算机常识":
            if "路由器" in topic or "Wi-Fi" in topic:
                return ["计算机网络：TCP三次握手"]
            return []
        return []
    if stage == "HIGH":
        if subject == "数学":
            return ["高中·数学"]
        if subject == "语文":
            return ["高中·语文"]
        if subject == "英语":
            return ["高中·英语"]
        if subject == "物理":
            return ["高中·物理"]
        if subject == "化学":
            return ["高中·化学"]
        if subject == "生物":
            return ["高中·生物"]
        if subject == "历史":
            return ["中国史·朝代脉络"]
        if subject == "地理":
            return ["乡土地理·贵州与铜仁德江", "中国地理·地形三级阶梯"]
        return []
    if stage == "UNIVERSITY":
        if subject == "计算机专业课":
            m = {
                "操作系统": ["大学·计算机·操作系统"],
                "数据库": ["大学·计算机·数据库系统"],
                "数据结构": ["大学·计算机·数据结构"],
                "机器学习导论": ["大学·计算机·机器学习"],
                "人工智能导论": ["大学·计算机·机器学习"],
                "大模型与 Transformer 科普（课外视频）": ["大学·计算机·机器学习"],
                "信息检索与自然语言处理（研究室方向）": ["大学·计算机·机器学习"],
                "算法设计与分析": ["大学·计算机·算法设计与分析"],
                "编译原理": ["大学·计算机·编译原理"],
                "计算机网络": ["大学·计算机·计算机网络"],
                "软件工程与小组协作": ["大学·计算机·软件工程"],
                "企业实习与工程实践": ["大学·计算机·软件工程"],
                "计算机组成与硬件": ["大学·计算机·组成原理"],
                "二进制与计算机原理视频入门": ["大学·计算机·组成原理"],
                "数字逻辑电路": ["大学·计算机·组成原理"],
                "装机与装系统（自己看教程学会）": ["大学·计算机·组成原理"],
                "C语言与编程基础": ["大学·计算机·数据结构"],
                "Java与Python": ["大学·计算机·数据结构"],
                "Python 数据处理（自己看网络教程学会）": ["大学·计算机·数据结构"],
                "毕业研究（论文）": ["留学衔接·学术英语与论文写作"],
            }
            return m.get(topic, [])
        if subject == "数学":
            return {
                "微积分（极限、单变量与多变量）": ["微积分：导数"],
                "线性代数": ["线性代数：矩阵运算"],
                "概率统计与实验数据分析": ["概率统计：贝叶斯"],
                "离散数学与信息科学数学": ["离散数学：图灵机", "大学·计算机·离散数学"],
            }.get(topic, [])
        if subject == "日语":
            return ["抉择点｜为什么留学御茶水"]
        if subject == "英语":
            return ["留学衔接·学术英语与论文写作", "留学衔接·专业文献检索与阅读"]
        if subject == "信息素养":
            return ["留学衔接·专业文献检索与阅读"]
        if subject == "地理":
            return ["乡土地理·贵州与铜仁德江", "中国地理·地形三级阶梯"]
        if subject == "生物":
            return ["高中·生物"]
        if subject == "生活常识" and "鱼汤" in topic:
            return ["为什么肉要冷水焯水去腥"]
        return []
    return []


ENTITY_FACT_DOCS = {
    "f0b8f4dc-0fa9-40d9-9294-18e9e752c032": {  # 读不舍手
        "default": ["抉择点｜为什么做「读不舍手」"],
    },
    "a3a60bbe-fdb4-4677-91e7-a0283798492c": {  # 智慧幻方
        "company.founded_at": ["抉择点｜为什么创智慧幻方", "抉择点｜为什么把公司做到国内、落地杭州"],
        "company.legal_form": ["抉择点｜为什么创智慧幻方", "抉择点｜为什么叫「智慧幻方」"],
        "company.name_meaning": ["抉择点｜为什么创智慧幻方", "抉择点｜为什么叫「智慧幻方」"],
        "company.slogan": ["抉择点｜为什么创智慧幻方"],
        "company.culture": ["抉择点｜为什么创智慧幻方", "抉择点｜为什么把公司做到这个规模", "抉择点｜为什么这样招人"],
        "company.organization_design_reference": ["抉择点｜为什么创智慧幻方", "抉择点｜为什么这样招人", "抉择点｜为什么自研模型"],
        "architecture_reference": ["抉择点｜为什么创智慧幻方"],
        "company.team_size": ["抉择点｜为什么创智慧幻方", "抉择点｜为什么把公司做到这个规模", "抉择点｜为什么这样招人"],
        "company.financial": ["抉择点｜为什么拿天使、拒对赌 A 轮、拒收购", "抉择点｜为什么把公司做到这个规模", "抉择点｜最难的坎"],
        "company.funding_angel": ["抉择点｜为什么拿天使、拒对赌 A 轮、拒收购"],
        "company.funding_series_a": ["抉择点｜为什么拿天使、拒对赌 A 轮、拒收购"],
        "company.acquisition_offer": ["抉择点｜为什么拿天使、拒对赌 A 轮、拒收购"],
        "company.office_china": ["抉择点｜为什么把公司做到国内、落地杭州"],
        "company.office_tokyo": ["抉择点｜为什么把公司做到国内、落地杭州"],
        "company.data_policy": ["抉择点｜为什么定数据红线"],
        "company.early_failure": ["抉择点｜为什么砍掉第一个方向转做阅读"],
        "company.turning_point": ["抉择点｜为什么做「读不舍手」"],
    },
    "6ad8aa8d-9737-411f-bde5-62d5a7c45a5a": {  # AiopAmo
        "default": ["抉择点｜为什么自研模型"],
        "model.architecture": ["抉择点｜为什么自研模型", "机器学习原理"],
        "model.positioning": ["抉择点｜为什么自研模型", "机器学习原理"],
        "model.compute": ["抉择点｜为什么自研模型", "机器学习原理"],
    },
}
PERSON_FACT_DOCS = {
    "languages": ["抉择点｜为什么留学御茶水"],
    "university_major_direction": ["抉择点｜为什么选计算机", "抉择点｜选专业方向"],
    "education_sequence": ["抉择点｜为什么选计算机", "抉择点｜选专业方向"],
    "academic_performance": ["抉择点｜高材生怎么熬过来的"],
    "award": ["抉择点｜高材生怎么熬过来的"],
    "marriage.spouse": ["抉择点｜为什么和他结婚", "民法常识"],
    "spouse": ["抉择点｜为什么和他结婚", "抉择点｜婚后为什么让他去金华挣钱"],
    "relationship_origin": ["抉择点｜怎么认识的、为什么在一起", "抉择点｜初中毕业分开"],
    "promise": ["抉择点｜初中毕业分开", "抉择点｜为什么和他结婚"],
}
MO_FACT_DOCS = {
    "academic_performance": ["抉择点｜初中毕业分开"],
}


# ---------------------------------------------------------------------------
# DB 访问与工具
# ---------------------------------------------------------------------------
def psql(sql: str) -> str:
    # 大批量 SQL 走 stdin，避免超出 argv 长度限制（MAX_ARG_STRLEN）。
    proc = subprocess.run(PSQL, input=sql, capture_output=True, text=True)
    if proc.returncode != 0:
        raise RuntimeError(f"psql failed: {proc.stderr.strip()[:500]}\nSQL: {sql[:300]}")
    return proc.stdout


def psql_rows(query: str) -> list[dict]:
    sql = f"COPY ({query.rstrip().rstrip(';')}) TO STDOUT WITH (FORMAT csv, HEADER);"
    proc = subprocess.run(PSQL + ["-c", sql], capture_output=True, text=True)
    if proc.returncode != 0:
        raise RuntimeError(f"psql COPY failed: {proc.stderr.strip()[:500]}")
    return list(csv.DictReader(io.StringIO(proc.stdout)))


def q(text: str) -> str:
    return "'" + str(text).replace("'", "''") + "'"


def arr_literal(ids) -> str:
    # 统一小写：预测概念 id 的 hex 位可能带大写（0A），库里存小写（0a），
    # 不归一会把同一 UUID 以两种大小写写进数组造成重复元素。
    ids = sorted(set(str(i).lower() for i in ids))
    if not ids:
        return "'{}'::uuid[]"
    return "ARRAY[" + ", ".join(q(i) for i in ids) + "]::uuid[]"


def text_arr_literal(items) -> str:
    items = sorted(set(str(i) for i in items))
    if not items:
        return "'{}'::text[]"
    return "ARRAY[" + ", ".join(q(i) for i in items) + "]::text[]"


def arr_from_pg(text: str) -> list[str]:
    return re.findall(r"[0-9a-f-]{36}", text or "")


def umbrella_aliases(docs) -> dict[str, list[str]]:
    """伞概念别名 = 全部对应黑话词条（标题去括号）。"""
    out: dict[str, list[str]] = {c: [] for c in SLANG_CATEGORY}
    for d in docs:
        if d["domain"] != "slang":
            continue
        m = re.search(r"（(聊天黑话|游戏黑话|圈黑话|群黑话)）$", d["title"])
        if not m:
            continue
        term = re.sub(r"（.*?）$", "", d["title"]).strip()
        if term:
            out[m.group(1)].append(term)
    return out


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--apply", action="store_true", help="真正写库（默认干跑）")
    args = parser.parse_args()

    docs = psql_rows(
        "SELECT id, domain, title, related_entity_ids, related_fact_ids,"
        " related_concept_ids, related_decision_ids FROM knowledge_documents;")
    chunks = psql_rows(
        "SELECT id, document_id, section_title, content, related_entity_ids,"
        " related_fact_ids, related_concept_ids, related_decision_ids"
        " FROM knowledge_document_chunks;")
    entities = psql_rows(
        "SELECT id, canonical_name, entity_type FROM entities WHERE deleted_at IS NULL;")
    facts = psql_rows(
        "SELECT id, subject_id, predicate, object_value::text AS ov"
        " FROM facts WHERE deleted_at IS NULL;")
    events = psql_rows("SELECT id, title FROM timeline_events;")

    # 校验 EV 表中的事件 id 真实存在
    event_ids = {e["id"] for e in events}
    missing = {k: v for k, v in EV.items() if v not in event_ids}
    if missing:
        print(f"[FATAL] EV 中不存在的事件 id: {missing}")
        return 2

    doc_by_id = {d["id"]: d for d in docs}
    chunk_text: dict[str, list[str]] = {}
    for c in chunks:
        chunk_text.setdefault(c["document_id"], []).append(
            (c["section_title"] or "") + "\n" + (c["content"] or ""))
    doc_text = {d["id"]: d["title"] + "\n" + "\n".join(chunk_text.get(d["id"], []))
                for d in docs}

    entity_names = [(e["id"], e["canonical_name"]) for e in entities
                    if e["entity_type"] != "TEST" and len(e["canonical_name"]) >= 2]
    entity_names.append((MO_CIYAN, "阿墨"))
    event_by_title = {e["title"]: e["id"] for e in events}

    # life_decisions 标题互配自检
    ld_unmatched = []
    for d in docs:
        if d["domain"] != "life_decisions":
            continue
        norm = re.sub(r"（沈心沫）$", "", d["title"]).strip()
        if norm not in event_by_title:
            ld_unmatched.append(d["title"])
    if ld_unmatched:
        print(f"[WARN] {len(ld_unmatched)} 篇 life_decisions 未匹配到抉择事件: {ld_unmatched[:5]}")

    # ---- 概念表（既有 + 新增；干跑也用预测 id，保证计数一致）----
    concept_by_title: dict[str, list[str]] = {}
    existing_concepts = psql_rows("SELECT id, title FROM knowledge_concepts;")
    for c in existing_concepts:
        concept_by_title.setdefault(c["title"], []).append(c["id"])
    concept_by_title["函数"] = ["ed84ec04-e611-4de4-8322-e0905a702696"]
    aliases_map = umbrella_aliases(docs)
    for hexs, dom, subj, key, title, definition, aliases in NEW_CONCEPTS:
        cid = f"a1000000-0000-0000-0000-0000000000{hexs.lower()}"
        concept_by_title.setdefault(title, []).append(cid)
        if title in aliases_map:
            aliases = aliases + sorted(set(aliases_map[title]))

    # ---- 计算每篇文档的引用并集 ----
    plan: dict[str, dict[str, set[str]]] = {}
    for d in docs:
        did, domain, title = d["id"], d["domain"], d["title"]
        text = doc_text[did]
        refs = {"entities": set(), "facts": set(), "concepts": set(), "decisions": set()}

        # ① 概念
        if domain == "textbook":
            m = re.match(r"^(小学|初中|高中|大学)·([^·]+)·(.+)$", title)
            if m and m.group(1) in ("小学", "初中", "高中"):
                for ct in TEXTBOOK_CONCEPTS.get((m.group(1), m.group(2)), []):
                    refs["concepts"].update(concept_by_title.get(ct, []))
            elif m and m.group(1) == "大学" and "计算机" in m.group(2):
                for key, cts in TEXTBOOK_CS_CONCEPTS.items():
                    if key in m.group(3):
                        for ct in cts:
                            refs["concepts"].update(concept_by_title.get(ct, []))
                        break
            elif title in STUDY_CONCEPTS:
                for ct in STUDY_CONCEPTS[title]:
                    refs["concepts"].update(concept_by_title.get(ct, []))
        elif domain == "science":
            for key, cts in SCIENCE_CONCEPTS.items():
                if title.startswith(key):
                    for ct in cts:
                        refs["concepts"].update(concept_by_title.get(ct, []))
                    break
        elif domain == "life_commonsense":
            for key, cts in LIFE_CONCEPTS.items():
                if title.startswith(key):
                    for ct in cts:
                        refs["concepts"].update(concept_by_title.get(ct, []))
                    break
        elif domain == "psych_philosophy":
            for key, cts in PSYCH_CONCEPTS.items():
                if title.startswith(key):
                    for ct in cts:
                        refs["concepts"].update(concept_by_title.get(ct, []))
                    break
        elif domain == "slang":
            m = re.search(r"（(聊天黑话|游戏黑话|圈黑话|群黑话)）$", title)
            if m:
                refs["concepts"].update(
                    concept_by_title.get(SLANG_CATEGORY[m.group(1)], []))
        for key, cts in EXTRA_CONCEPTS.items():
            if title.startswith(key):
                for ct in cts:
                    refs["concepts"].update(concept_by_title.get(ct, []))

        # ② 实体
        if domain == "life_decisions":
            refs["entities"].update({SHEN_XINMO, MO_CIYAN})
        for eid, name in entity_names:
            if name in text:
                refs["entities"].add(eid)

        # ③ 事实
        for f in facts:
            pred, subj, ov = f["predicate"], f["subject_id"], f["ov"]
            if pred == "bio_profile:school_knowledge":
                try:
                    o = json.loads(ov)
                except ValueError:
                    continue
                subs = school_fact_docs(o.get("stage", ""), o.get("subject", ""),
                                        o.get("topic", ""))
                if subs and any(sub in title for sub in subs):
                    refs["facts"].add(f["id"])
            elif pred == "bio_profile:food" and domain in FOOD_DOMAINS:
                try:
                    name = json.loads(ov).get("name", "")
                except ValueError:
                    name = ""
                if name and len(name) >= 2 and name in text:
                    refs["facts"].add(f["id"])
            elif pred == "bio_profile:geography" and domain in GEO_DOMAINS:
                try:
                    region = json.loads(ov).get("region", "")
                except ValueError:
                    region = ""
                if region and any(k in region and k in text for k in GEO_KEYWORDS):
                    refs["facts"].add(f["id"])
            elif subj in ENTITY_FACT_DOCS:
                mapping = ENTITY_FACT_DOCS[subj]
                subs = mapping.get(pred, mapping.get("default", []))
                if subs and any(sub in title for sub in subs):
                    refs["facts"].add(f["id"])
            elif subj == SHEN_XINMO and pred in PERSON_FACT_DOCS:
                if any(sub in title for sub in PERSON_FACT_DOCS[pred]):
                    refs["facts"].add(f["id"])
            elif subj == MO_CIYAN and pred in MO_FACT_DOCS:
                if any(sub in title for sub in MO_FACT_DOCS[pred]):
                    refs["facts"].add(f["id"])
            elif pred == "founder_of" and subj == SHEN_XINMO:
                if any(k in title for k in ("为什么创智慧幻方", "为什么把公司做到")):
                    refs["facts"].add(f["id"])
            elif pred == "model.founder_and_owner" and subj == SHEN_XINMO:
                if any(k in title for k in ("为什么自研模型", "机器学习原理")):
                    refs["facts"].add(f["id"])

        # ④ 抉择
        if domain == "life_decisions":
            norm = re.sub(r"（沈心沫）$", "", title).strip()
            if norm in event_by_title:
                refs["decisions"].add(event_by_title[norm])
        for key, ev_keys in DECISION_THEMED.items():
            if key in title:
                for ek in ev_keys:
                    refs["decisions"].add(EV[ek])

        # 与既有引用取并集（幂等）
        refs["entities"] |= set(arr_from_pg(d["related_entity_ids"]))
        refs["facts"] |= set(arr_from_pg(d["related_fact_ids"]))
        refs["concepts"] |= set(arr_from_pg(d["related_concept_ids"]))
        refs["decisions"] |= set(arr_from_pg(d["related_decision_ids"]))
        plan[did] = refs

    # ---- 汇报 ----
    domain_stats: dict[str, dict[str, int]] = {}
    changed = 0
    for did, refs in plan.items():
        d = doc_by_id[did]
        s = domain_stats.setdefault(d["domain"], {"docs": 0, "with_refs": 0,
                                                  "entities": 0, "facts": 0,
                                                  "concepts": 0, "decisions": 0})
        s["docs"] += 1
        if any(refs.values()):
            s["with_refs"] += 1
            changed += 1
        for k in ("entities", "facts", "concepts", "decisions"):
            s[k] += len(refs[k])
    print(f"文档总数: {len(docs)}，回填后有引用的文档: {changed}")
    print(f"{'domain':<18}{'docs':>6}{'with_refs':>10}{'entity':>8}{'fact':>7}"
          f"{'concept':>9}{'decision':>9}")
    for dom in sorted(domain_stats):
        s = domain_stats[dom]
        print(f"{dom:<18}{s['docs']:>6}{s['with_refs']:>10}{s['entities']:>8}"
              f"{s['facts']:>7}{s['concepts']:>9}{s['decisions']:>9}")
    tot = {k: sum(s[k] for s in domain_stats.values())
           for k in ("entities", "facts", "concepts", "decisions")}
    print(f"合计挂载（含 seed 既有）: entity={tot['entities']} fact={tot['facts']} "
          f"concept={tot['concepts']} decision={tot['decisions']}")
    empty = [f"{doc_by_id[did]['domain']}/{doc_by_id[did]['title']}"
             for did, refs in plan.items() if not any(refs.values())]
    print(f"仍无引用的文档（{len(empty)}）:")
    for t in sorted(empty):
        print(f"  - {t}")
    if not args.apply:
        print("\n[干跑] 未写库。加 --apply 执行。")
        return 0

    # ---- 备份 ----
    ts = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S")
    bdir = BACKUP_ROOT / f"kb_crossref_prebackfill_{ts}"
    bdir.mkdir(parents=True, exist_ok=True)
    for table in ("knowledge_documents", "knowledge_document_chunks"):
        rows = psql_rows(
            f"SELECT id, related_entity_ids, related_fact_ids, related_concept_ids,"
            f" related_decision_ids FROM {table};")
        with open(bdir / f"{table}_refs.csv", "w", newline="") as fh:
            w = csv.DictWriter(fh, fieldnames=list(rows[0].keys()))
            w.writeheader()
            w.writerows(rows)
        with open(bdir / f"{table}_restore.sql", "w") as fh:
            fh.write(f"-- 恢复 {table} 交叉引用（备份于 {ts}，UTC）\nBEGIN;\n")
            for r in rows:
                fh.write(
                    f"UPDATE {table} SET related_entity_ids={arr_literal(arr_from_pg(r['related_entity_ids']))},"
                    f" related_fact_ids={arr_literal(arr_from_pg(r['related_fact_ids']))},"
                    f" related_concept_ids={arr_literal(arr_from_pg(r['related_concept_ids']))},"
                    f" related_decision_ids={arr_literal(arr_from_pg(r['related_decision_ids']))}"
                    f" WHERE id={q(r['id'])};\n")
            fh.write("COMMIT;\n")
    print(f"备份写入 {bdir}")

    # ---- ① 插入新概念（固定 UUID，幂等；伞概念带别名）----
    concept_sql = ["BEGIN;"]
    for hexs, dom, subj, key, title, definition, aliases in NEW_CONCEPTS:
        cid = f"a1000000-0000-0000-0000-0000000000{hexs.lower()}"
        if title in aliases_map:
            aliases = aliases + sorted(set(aliases_map[title]))
        cols = ("id, domain, subject, concept_key, title, definition, aliases,"
                " verification, visibility, partition, source_ref")
        vals = [q(cid), q(dom), q(subj), q(key), q(title), q(definition),
                text_arr_literal(aliases), "'INFERRED'", "'PRIVATE'", "'GROWTH'",
                "'backfill:tools/backfill_cross_references.py'"]
        if title == "梯度下降":
            cols += ", related_concept_ids, related_entity_ids, related_decision_ids"
            vals += [
                arr_literal([concept_by_title.get(t, [""])[0]
                             for t in GRADIENT_DESCENT_EDGES["related_concept_titles"]]),
                arr_literal([entity_id_for(concept_by_title, t)
                             for t in GRADIENT_DESCENT_EDGES["related_entity_titles"]]),
                arr_literal(GRADIENT_DESCENT_EDGES["related_decision_ids"]),
            ]
        concept_sql.append(
            f"INSERT INTO knowledge_concepts ({cols}) VALUES ({', '.join(vals)})"
            f" ON CONFLICT (id) DO NOTHING;")
    concept_sql.append("COMMIT;")
    psql("\n".join(concept_sql))
    print(f"概念插入: {len(NEW_CONCEPTS)} 条（固定 UUID，幂等）")

    # ---- ② UPDATE 文档与块（事务内临时关 immutable 触发器）----
    doc_updates = ["BEGIN;",
                   "ALTER TABLE knowledge_documents DISABLE TRIGGER"
                   " immutable_knowledge_documents;",
                   "ALTER TABLE knowledge_document_chunks DISABLE TRIGGER"
                   " immutable_knowledge_document_chunks;"]
    n_doc = n_chunk = 0
    chunks_by_doc: dict[str, list[dict]] = {}
    for c in chunks:
        chunks_by_doc.setdefault(c["document_id"], []).append(c)
    for did, refs in sorted(plan.items()):
        doc_updates.append(
            f"UPDATE knowledge_documents SET related_entity_ids={arr_literal(refs['entities'])},"
            f" related_fact_ids={arr_literal(refs['facts'])},"
            f" related_concept_ids={arr_literal(refs['concepts'])},"
            f" related_decision_ids={arr_literal(refs['decisions'])}"
            f" WHERE id={q(did)};")
        n_doc += 1
        for c in chunks_by_doc.get(did, []):
            ce = set(arr_from_pg(c["related_entity_ids"])) | refs["entities"]
            cf = set(arr_from_pg(c["related_fact_ids"])) | refs["facts"]
            cc = set(arr_from_pg(c["related_concept_ids"])) | refs["concepts"]
            cd = set(arr_from_pg(c["related_decision_ids"])) | refs["decisions"]
            doc_updates.append(
                f"UPDATE knowledge_document_chunks SET related_entity_ids={arr_literal(ce)},"
                f" related_fact_ids={arr_literal(cf)},"
                f" related_concept_ids={arr_literal(cc)},"
                f" related_decision_ids={arr_literal(cd)}"
                f" WHERE id={q(c['id'])};")
            n_chunk += 1
    doc_updates += [
        "ALTER TABLE knowledge_documents ENABLE TRIGGER"
        " immutable_knowledge_documents;",
        "ALTER TABLE knowledge_document_chunks ENABLE TRIGGER"
        " immutable_knowledge_document_chunks;",
        "COMMIT;"]
    psql("\n".join(doc_updates))
    print(f"UPDATE: knowledge_documents {n_doc} 行, knowledge_document_chunks {n_chunk} 行")

    # ---- 校验 ----
    check = psql_rows(
        "SELECT count(*)::int AS docs,"
        " count(*) FILTER (WHERE related_entity_ids <> '{}')::int AS with_entity,"
        " count(*) FILTER (WHERE related_fact_ids <> '{}')::int AS with_fact,"
        " count(*) FILTER (WHERE related_concept_ids <> '{}')::int AS with_concept,"
        " count(*) FILTER (WHERE related_decision_ids <> '{}')::int AS with_decision"
        " FROM knowledge_documents;")[0]
    print(f"校验: {check}")
    return 0


def entity_id_for(concept_by_title: dict, name: str) -> str:
    """按 canonical_name 找实体 id（概念边挂实体用）。"""
    rows = psql_rows(
        f"SELECT id FROM entities WHERE canonical_name={q(name)}"
        " AND deleted_at IS NULL LIMIT 1;")
    return rows[0]["id"] if rows else ""


if __name__ == "__main__":
    sys.exit(main())