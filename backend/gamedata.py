from __future__ import annotations

from typing import Any

# All consumable tokens and Omnium Tome entries below are directly extracted
# and verified against the local WoW 12.1.7.71535 Live SimulationCraft binary.

FLASKS_12_1_7: list[dict[str, Any]] = [
    {
        "value": "auto",
        "label_zh": "跟随默认 (引擎自动)",
        "short_zh": "默认合剂",
        "label_en": "Default (Auto)",
        "effect_zh": "使用档案或 SimC 专精默认合剂",
        "stat": "auto",
    },
    {
        "value": "disabled",
        "label_zh": "无合剂 (禁用)",
        "short_zh": "无合剂",
        "label_en": "Disabled",
        "effect_zh": "不使用任何合剂",
        "stat": "none",
    },
    {
        "value": "flask_of_the_shattered_sun_2",
        "label_zh": "碎日合剂 ★2 (+165 暴击)",
        "short_zh": "碎日 (+165暴)",
        "label_en": "Flask of the Shattered Sun (R2)",
        "effect_zh": "暴击等级提高 165，持续 1 小时",
        "stat": "crit",
        "spell_id": 1235111,
    },
    {
        "value": "flask_of_the_blood_knights_2",
        "label_zh": "血骑士合剂 ★2 (+165 急速)",
        "short_zh": "血骑士 (+165急)",
        "label_en": "Flask of the Blood Knights (R2)",
        "effect_zh": "急速等级提高 165，持续 1 小时",
        "stat": "haste",
        "spell_id": 1235110,
    },
    {
        "value": "flask_of_the_magisters_2",
        "label_zh": "魔导师合剂 ★2 (+165 精通)",
        "short_zh": "魔导师 (+165精)",
        "label_en": "Flask of the Magisters (R2)",
        "effect_zh": "精通等级提高 165，持续 1 小时",
        "stat": "mastery",
        "spell_id": 1235108,
    },
    {
        "value": "flask_of_thalassian_resistance_2",
        "label_zh": "萨拉斯抗性合剂 ★2 (+165 全能)",
        "short_zh": "萨拉斯 (+165全)",
        "label_en": "Flask of Thalassian Resistance (R2)",
        "effect_zh": "全能等级提高 165，持续 1 小时",
        "stat": "versatility",
        "spell_id": 1235057,
    },
]

POTIONS_12_1_7: list[dict[str, Any]] = [
    {
        "value": "auto",
        "label_zh": "跟随默认 (引擎自动)",
        "short_zh": "默认药水",
        "label_en": "Default (Auto)",
        "effect_zh": "使用档案或 SimC 专精默认战斗药水",
        "tag": "auto",
    },
    {
        "value": "disabled",
        "label_zh": "无战斗药水 (禁用)",
        "short_zh": "无药水",
        "label_en": "Disabled",
        "effect_zh": "战斗中不喝战斗药水",
        "tag": "none",
    },
    {
        "value": "lights_potential_2",
        "label_zh": "圣光潜能药水 ★2 (+695 主属性)",
        "short_zh": "圣光潜能 (+695主)",
        "label_en": "Light's Potential (R2)",
        "effect_zh": "本机 12.1.7 实测主属性 +695，持续 30 秒（通用稳定首选）",
        "tag": "primary",
        "spell_id": 1236616,
    },
    {
        "value": "draught_of_rampant_abandon_2",
        "label_zh": "狂放药水 ★2 (+774 主属性/虚空风险)",
        "short_zh": "狂放药水 (+774主)",
        "label_en": "Draught of Rampant Abandon (R2)",
        "effect_zh": "本机 12.1.7 实测主属性 +774，持续 30 秒（脚下可能生成虚空区）",
        "tag": "primary_risk",
        "spell_id": 1236998,
    },
    {
        "value": "potion_of_recklessness_2",
        "label_zh": "鲁莽药水 ★2 (+1725 最高 / -232 最低绿字)",
        "short_zh": "鲁莽 (+1725/-232)",
        "label_en": "Potion of Recklessness (R2)",
        "effect_zh": "本机 12.1.7 实测最高副属性 +1725、最低副属性 -232，持续 30 秒",
        "tag": "secondary",
        "spell_id": 1236994,
    },
    {
        "value": "liquid_luster_2",
        "label_zh": "流光药水 ★2 (每6s叠 +420 全能)",
        "short_zh": "流光 (+420全×5)",
        "label_en": "Liquid Luster (R2)",
        "effect_zh": "本机 12.1.7 实测每 6 秒叠加 +420 全能（30 秒内最高 5 层 +2100 全能）",
        "tag": "versatility",
        "spell_id": 1295132,
    },
    {
        "value": "potion_of_zealotry_2",
        "label_zh": "狂热药水 ★2 (神圣伤害触发 +10%易伤)",
        "short_zh": "狂热 (神圣触发)",
        "label_en": "Potion of Zealotry (R2)",
        "effect_zh": "30 秒内攻击触发神圣伤害并施加狂热印记（提高狂热爆发伤害 10%，单体向）",
        "tag": "proc_st",
        "spell_id": 1238443,
    },
    {
        "value": "alluring_nostrum_2",
        "label_zh": "诱惑秘药 ★2 (暗影虚空顺劈 · 5目标)",
        "short_zh": "诱惑秘药 (AOE)",
        "label_en": "Alluring Nostrum (R2)",
        "effect_zh": "30 秒内伤害技能触发暗影虚空齐射（最多 5 目标，AOE 向）",
        "tag": "proc_aoe",
        "spell_id": 1295015,
    },
]

FOODS_12_1_7: list[dict[str, Any]] = [
    {
        "value": "auto",
        "label_zh": "跟随默认 (引擎自动)",
        "short_zh": "默认食物",
        "label_en": "Default (Auto)",
        "effect_zh": "使用档案或 SimC 专精默认食物",
        "group": "auto",
    },
    {
        "value": "disabled",
        "label_zh": "无食物 (禁用)",
        "short_zh": "无食物",
        "label_en": "Disabled",
        "effect_zh": "无进食充分增益",
        "group": "none",
    },
    {
        "value": "silvermoon_parade",
        "label_zh": "银月巡游大餐 (+50 主属性)",
        "short_zh": "银月大餐 (+50主)",
        "label_en": "Silvermoon Parade",
        "effect_zh": "本机 12.1.7 实测裸值主属性 +50（满团 Buff/护甲专精叠乘后约 +55，主流团队大餐）",
        "group": "primary",
    },
    {
        "value": "harandar_celebration",
        "label_zh": "哈兰达尔庆典 (+50 主属性)",
        "short_zh": "哈兰庆典 (+50主)",
        "label_en": "Harandar Celebration",
        "effect_zh": "本机 12.1.7 实测裸值主属性 +50（团队主属性大餐）",
        "group": "primary",
    },
    {
        "value": "royal_roast",
        "label_zh": "皇家烤肉 (+50 主属性)",
        "short_zh": "皇家烤肉 (+50主)",
        "label_en": "Royal Roast",
        "effect_zh": "本机 12.1.7 实测裸值主属性 +50（单人主属性食物）",
        "group": "primary",
    },
    {
        "value": "blooming_feast",
        "label_zh": "绽放大餐 (+65 最高副属性 · SimC 实测)",
        "short_zh": "绽放大餐 (+65最高)",
        "label_en": "Blooming Feast",
        "effect_zh": "本机 12.1.7.71535 SimC 实测最高副属性 +65（游戏客户端面板常因截断显示 +64，随合剂动态变化）",
        "group": "highest",
    },
    {
        "value": "queldorei_medley",
        "label_zh": "奎尔多雷什锦 (+65 最高副属性 · SimC 实测)",
        "short_zh": "奎尔什锦 (+65最高)",
        "label_en": "Quel'dorei Medley",
        "effect_zh": "本机 12.1.7.71535 SimC 实测最高副属性 +65（客户端面板常显示 +64）",
        "group": "highest",
    },
    {
        "value": "champions_bento",
        "label_zh": "冠军便当 (+65 最高副属性 · SimC 实测)",
        "short_zh": "冠军便当 (+65最高)",
        "label_en": "Champion's Bento",
        "effect_zh": "本机 12.1.7.71535 SimC 实测最高副属性 +65（客户端面板常显示 +64，单人食物）",
        "group": "highest",
    },
    {
        "value": "tasty_smoked_tetra",
        "label_zh": "美味熏脂鲤 (+58 暴击)",
        "short_zh": "熏脂鲤 (+58暴)",
        "label_en": "Tasty Smoked Tetra",
        "effect_zh": "本机 12.1.7 实测暴击等级 +58",
        "group": "single",
        "stat": "crit",
    },
    {
        "value": "crimson_calamari",
        "label_zh": "猩红鱿鱼 (+58 急速)",
        "short_zh": "猩红鱿鱼 (+58急)",
        "label_en": "Crimson Calamari",
        "effect_zh": "本机 12.1.7 实测急速等级 +58",
        "group": "single",
        "stat": "haste",
    },
    {
        "value": "glitter_skewers",
        "label_zh": "闪光烤串 (+58 精通)",
        "short_zh": "闪光烤串 (+58精)",
        "label_en": "Glitter Skewers",
        "effect_zh": "本机 12.1.7 实测精通等级 +58",
        "group": "single",
        "stat": "mastery",
    },
    {
        "value": "braised_blood_hunter",
        "label_zh": "红烧血猎手 (+58 全能)",
        "short_zh": "红烧血猎 (+58全)",
        "label_en": "Braised Blood Hunter",
        "effect_zh": "本机 12.1.7 实测全能等级 +58",
        "group": "single",
        "stat": "versatility",
    },
    {
        "value": "hearthflame_supper",
        "label_zh": "炉火晚餐 (+22 暴击/+22 急速)",
        "short_zh": "炉火晚餐 (+22暴/急)",
        "label_en": "Hearthflame Supper",
        "effect_zh": "本机 12.1.7 实测暴击与急速各 +22",
        "group": "dual",
    },
    {
        "value": "eversong_pudding",
        "label_zh": "永歌布丁 (+22 暴击/+22 精通)",
        "short_zh": "永歌布丁 (+22暴/精)",
        "label_en": "Eversong Pudding",
        "effect_zh": "本机 12.1.7 实测暴击与精通各 +22",
        "group": "dual",
    },
    {
        "value": "wise_tails",
        "label_zh": "智者尾排 (+22 暴击/+22 全能)",
        "short_zh": "智者尾排 (+22暴/全)",
        "label_en": "Wise Tails",
        "effect_zh": "本机 12.1.7 实测暴击与全能各 +22",
        "group": "dual",
    },
    {
        "value": "bloodthistlewrapped_cutlets",
        "label_zh": "血蓟裹肉排 (+22 急速/+22 精通)",
        "short_zh": "血蓟肉排 (+22急/精)",
        "label_en": "Bloodthistle-Wrapped Cutlets",
        "effect_zh": "本机 12.1.7 实测急速与精通各 +22",
        "group": "dual",
    },
    {
        "value": "sunwell_delight",
        "label_zh": "太阳之井佳肴 (+22 急速/+22 全能)",
        "short_zh": "日井佳肴 (+22急/全)",
        "label_en": "Sunwell Delight",
        "effect_zh": "本机 12.1.7 实测急速与全能各 +22",
        "group": "dual",
    },
    {
        "value": "fried_bloomtail",
        "label_zh": "炸绽尾鱼 (+22 精通/+22 全能)",
        "short_zh": "炸绽尾鱼 (+22精/全)",
        "label_en": "Fried Bloomtail",
        "effect_zh": "本机 12.1.7 实测精通与全能各 +22",
        "group": "dual",
    },
]

AUGMENTATIONS_12_1_7: list[dict[str, Any]] = [
    {
        "value": "auto",
        "label_zh": "跟随默认 (引擎自动)",
        "label_en": "Default (Auto)",
        "effect_zh": "使用档案或 SimC 默认强化符文",
    },
    {
        "value": "disabled",
        "label_zh": "禁用强化符文",
        "label_en": "Disabled",
        "effect_zh": "不使用强化符文",
    },
    {
        "value": "void_touched",
        "label_zh": "虚空之触强化符文 (+25 主属性)",
        "label_en": "Void-Touched Augment Rune",
        "effect_zh": "本机 12.1.7 实测裸值主属性 +25（含团 Buff/护甲专精约 +27），持续 1 小时",
    },
]

TEMP_ENCHANTS_12_1_7: list[dict[str, Any]] = [
    {
        "value": "auto",
        "label_zh": "跟随默认 (引擎自动)",
        "label_en": "Default (Auto)",
        "effect_zh": "使用档案或 SimC 默认武器油/磨刀石",
    },
    {
        "value": "disabled",
        "label_zh": "禁用武器油/磨刀石",
        "label_en": "Disabled",
        "effect_zh": "不涂抹临时武器附魔",
    },
    {
        "value": "main_hand:thalassian_phoenix_oil_2",
        "label_zh": "萨拉斯凤凰之油 ★2 · 主手 (+16 暴击/+16 急速)",
        "label_en": "Thalassian Phoenix Oil (MH)",
        "effect_zh": "主手涂抹，暴击与急速各提高 16，持续 2 小时",
    },
    {
        "value": "main_hand:thalassian_phoenix_oil_2/off_hand:thalassian_phoenix_oil_2",
        "label_zh": "萨拉斯凤凰之油 ★2 · 双持 (+32 暴击/+32 急速)",
        "label_en": "Thalassian Phoenix Oil (MH+OH)",
        "effect_zh": "双持武器涂抹（仅限双武器职业）",
    },
    {
        "value": "main_hand:smugglers_enchanted_edge_2",
        "label_zh": "走私者的附魔利刃 ★2 · 主手 (奥术触发伤害)",
        "label_en": "Smuggler's Enchanted Edge (MH)",
        "effect_zh": "主手涂抹，攻击有几率造成额外奥术伤害",
    },
    {
        "value": "main_hand:smugglers_enchanted_edge_2/off_hand:smugglers_enchanted_edge_2",
        "label_zh": "走私者的附魔利刃 ★2 · 双持 (双触发)",
        "label_en": "Smuggler's Enchanted Edge (MH+OH)",
        "effect_zh": "双持武器涂抹，两把武器独立触发奥术伤害",
    },
    {
        "value": "main_hand:oil_of_dawn_2",
        "label_zh": "黎明之油 ★2 · 主手 (治疗护盾)",
        "label_en": "Oil of Dawn (MH)",
        "effect_zh": "治疗技能有几率赋予目标吸收护盾",
    },
    {
        "value": "main_hand:refulgent_whetstone_2",
        "label_zh": "辉光磨刀石 ★2 · 主手 (利刃攻强)",
        "label_en": "Refulgent Whetstone (MH)",
        "effect_zh": "利刃武器提高攻击强度，持续 2 小时",
    },
    {
        "value": "main_hand:refulgent_weightstone_2",
        "label_zh": "辉光平衡石 ★2 · 主手 (钝器攻强)",
        "label_en": "Refulgent Weightstone (MH)",
        "effect_zh": "钝器武器提高攻击强度，持续 2 小时",
    },
]

CONSUMABLE_CATALOG: dict[str, list[dict[str, Any]]] = {
    "flask": FLASKS_12_1_7,
    "potion": POTIONS_12_1_7,
    "food": FOODS_12_1_7,
    "augmentation": AUGMENTATIONS_12_1_7,
    "temporary_enchant": TEMP_ENCHANTS_12_1_7,
}

ALLOWED_CONSUMABLE_VALUES: dict[str, set[str]] = {
    cat: {item["value"] for item in items}
    for cat, items in CONSUMABLE_CATALOG.items()
}
# Also allow canonical alias for void_touched_augment_rune
ALLOWED_CONSUMABLE_VALUES["augmentation"].add("void_touched_augment_rune")


# Omnium Tome (万奥宝典) — Extracted directly from `simc spell_query="talent.tree=6"` (WoW 12.1.7.71535 Live)
OMNIUM_SLOTS: list[dict[str, Any]] = [
    {
        "slot_id": "core",
        "node_id": 110275,
        "row": 1,
        "col": 1,
        "type": "choice",
        "title_zh": "第 1 层 · 核心符文 (2 选 1)",
        "title_en": "Row 1 · Core Rune",
        "entries": [
            {
                "entry_id": 136822,
                "spell_id": 1279599,
                "token": "rune_of_unleashed_fire",
                "name_en": "Rune of Unleashed Fire",
                "name_zh": "释放烈焰符文",
                "short_zh": "高频火焰伤害 (9 RPPM)",
                "effect_zh": "核心符文：法术与技能极高几率（9 RPPM）释放烈焰，对敌人造成火焰伤害或治疗附近受伤盟友。",
                "max_rank": 1,
                "dps_relevant": True,
            },
            {
                "entry_id": 136825,
                "spell_id": 1279596,
                "token": "rune_of_voidtouched_orbs",
                "name_en": "Rune of Void-Touched Orbs",
                "name_zh": "虚空之触宝珠符文",
                "short_zh": "每 10s 蓄能宇宙宝珠",
                "effect_zh": "核心符文：每 10 秒吸引 1 颗虚空之触宝珠，造成伤害时射出所有宝珠造成宇宙伤害（或治疗盟友）。",
                "max_rank": 1,
                "dps_relevant": True,
            },
        ],
    },
    {
        "slot_id": "utility",
        "node_id": 110274,
        "row": 2,
        "col": 1,
        "type": "choice",
        "title_zh": "第 2 层 · 生存/功能符文 (3 选 1)",
        "title_en": "Row 2 · Utility Rune",
        "entries": [
            {
                "entry_id": 136819,
                "spell_id": 1279603,
                "token": "rune_of_selfmending",
                "name_en": "Rune of Self-Mending",
                "name_zh": "自愈符文",
                "short_zh": "血量<75% 触发回血",
                "effect_zh": "核心符文造成伤害或治疗时，若自身生命值低于 75%，为你恢复一定生命值。",
                "max_rank": 1,
                "dps_relevant": False,
            },
            {
                "entry_id": 136816,
                "spell_id": 1279604,
                "token": "rune_of_voidtainted_shell",
                "name_en": "Rune of Void-Tainted Shell",
                "name_zh": "虚空染壳符文",
                "short_zh": "大额承伤触发护盾",
                "effect_zh": "单次受到超过 10% 最大生命值伤害时获得吸收护盾（伴随少量延迟反噬伤害），30 秒冷却。",
                "max_rank": 1,
                "dps_relevant": False,
            },
            {
                "entry_id": 136823,
                "spell_id": 1279605,
                "token": "rune_of_lynxlike_reflexes",
                "name_en": "Rune of Lynxlike Reflexes",
                "name_zh": "猞猁反射符文",
                "short_zh": "受击触发移速加成",
                "effect_zh": "受到伤害时获得加速（移动速度）提升，30 秒冷却。",
                "max_rank": 1,
                "dps_relevant": False,
            },
        ],
    },
    {
        "slot_id": "lingering",
        "node_id": 110273,
        "row": 3,
        "col": 1,
        "type": "toggle",
        "title_zh": "第 3 层 · 延绵符文 (被动开关)",
        "title_en": "Row 3 · Lingering Passive",
        "entries": [
            {
                "entry_id": 136817,
                "spell_id": 1287555,
                "token": "rune_of_lingering",
                "name_en": "Rune of Lingering",
                "name_zh": "延绵符文",
                "short_zh": "核心符文附加宇宙 DoT",
                "effect_zh": "核心符文附加持续宇宙伤害（或持续治疗），且优先选择未受延绵符文影响的目标。",
                "max_rank": 1,
                "dps_relevant": True,
            },
        ],
    },
    {
        "slot_id": "stat",
        "node_id": 110272,
        "row": 4,
        "col": 1,
        "type": "choice",
        "title_zh": "第 4 层 (左) · 绿字属性符文 (4 选 1)",
        "title_en": "Row 4 · Secondary Stat Rune",
        "entries": [
            {
                "entry_id": 136815,
                "spell_id": 1279609,
                "token": "rune_of_critical_power",
                "name_en": "Rune of Critical Power",
                "name_zh": "暴击之力符文",
                "short_zh": "触发叠加暴击",
                "effect_zh": "核心符文激活时获得暴击等级增益，多层效果可重叠。",
                "max_rank": 1,
                "stat": "crit",
                "dps_relevant": True,
            },
            {
                "entry_id": 136821,
                "spell_id": 1279610,
                "token": "rune_of_burning_haste",
                "name_en": "Rune of Burning Haste",
                "name_zh": "炽燃急速符文",
                "short_zh": "触发叠加急速",
                "effect_zh": "核心符文激活时获得急速等级增益，多层效果可重叠。",
                "max_rank": 1,
                "stat": "haste",
                "dps_relevant": True,
            },
            {
                "entry_id": 136818,
                "spell_id": 1279612,
                "token": "rune_of_masterful_cunning",
                "name_en": "Rune of Masterful Cunning",
                "name_zh": "精通狡黠符文",
                "short_zh": "触发叠加精通",
                "effect_zh": "核心符文激活时获得精通等级增益，多层效果可重叠。",
                "max_rank": 1,
                "stat": "mastery",
                "dps_relevant": True,
            },
            {
                "entry_id": 136820,
                "spell_id": 1279613,
                "token": "rune_of_the_versatile_warrior",
                "name_en": "Rune of the Versatile Warrior",
                "name_zh": "全能勇士符文",
                "short_zh": "触发叠加全能",
                "effect_zh": "核心符文激活时获得全能等级增益，多层效果可重叠。",
                "max_rank": 1,
                "stat": "versatility",
                "dps_relevant": True,
            },
        ],
    },
    {
        "slot_id": "empowerment",
        "node_id": 113632,
        "row": 4,
        "col": 2,
        "type": "toggle",
        "title_zh": "第 4 层 (右) · 增效符文 (被动开关)",
        "title_en": "Row 4 · Stat Empowerment",
        "entries": [
            {
                "entry_id": 141294,
                "spell_id": 1324888,
                "token": "rune_of_empowerment",
                "name_en": "Rune of Empowerment",
                "name_zh": "增效符文",
                "short_zh": "绿字符文效果 +50%",
                "effect_zh": "使第 4 层绿字属性符文提供的对应副属性额外提高 50%。",
                "max_rank": 1,
                "dps_relevant": True,
            },
        ],
    },
    {
        "slot_id": "capstone",
        "node_id": 113577,
        "row": 5,
        "col": 1,
        "type": "choice",
        "title_zh": "第 5 层 · 强化符文 (3 选 1)",
        "title_en": "Row 5 · Capstone Rune",
        "entries": [
            {
                "entry_id": 141201,
                "spell_id": 1279614,
                "token": "rune_of_overload",
                "name_en": "Rune of Overload",
                "name_zh": "过载符文",
                "short_zh": "核心符文伤害 +100%",
                "effect_zh": "核心符文（释放烈焰 / 虚空宝珠）造成的伤害与治疗提高 100%。",
                "max_rank": 1,
                "dps_relevant": True,
            },
            {
                "entry_id": 141200,
                "spell_id": 1279615,
                "token": "rune_of_residual_energy",
                "name_en": "Rune of Residual Energy",
                "name_zh": "残留能量符文",
                "short_zh": "延绵符文 DoT +100%",
                "effect_zh": "延绵符文造成的持续伤害与治疗提高 100%。",
                "max_rank": 1,
                "dps_relevant": True,
            },
            {
                "entry_id": 141199,
                "spell_id": 1279616,
                "token": "rune_of_echoes",
                "name_en": "Rune of Echoes",
                "name_zh": "回响符文",
                "short_zh": "蓄积 50% 伤害后引爆",
                "effect_zh": "核心符文施加回响诅咒，蓄积核心符文与延绵符文 50% 的伤害/治疗并在结束时引爆。",
                "max_rank": 1,
                "dps_relevant": True,
            },
        ],
    },
    {
        "slot_id": "apex",
        "node_id": 113576,
        "row": 6,
        "col": 1,
        "type": "toggle",
        "title_zh": "第 6 层 · 终极符文 (被动开关)",
        "title_en": "Row 6 · Apex Passive",
        "entries": [
            {
                "entry_id": 141198,
                "spell_id": 1324904,
                "token": "rune_of_critical_mass",
                "name_en": "Rune of Critical Mass",
                "name_zh": "临界质量符文",
                "short_zh": "2 RPPM 触发范围 AOE",
                "effect_zh": "核心符文触发时有几率（2 RPPM，受急速加成）引发烈焰爆破或召唤虚空宝珠造成分摊范围伤害/治疗。",
                "max_rank": 1,
                "dps_relevant": True,
            },
        ],
    },
]

OMNIUM_BY_ID: dict[int, dict[str, Any]] = {}
OMNIUM_BY_TOKEN: dict[str, dict[str, Any]] = {}
OMNIUM_SLOT_BY_ENTRY: dict[int, str] = {}
OMNIUM_SLOT_MAP: dict[str, dict[str, Any]] = {}

for _slot in OMNIUM_SLOTS:
    OMNIUM_SLOT_MAP[_slot["slot_id"]] = _slot
    for _entry in _slot["entries"]:
        _enriched = {
            **_entry,
            "slot_id": _slot["slot_id"],
            "node_id": _slot["node_id"],
            "row": _slot["row"],
            "col": _slot["col"],
        }
        OMNIUM_BY_ID[_entry["entry_id"]] = _enriched
        OMNIUM_BY_TOKEN[_entry["token"]] = _enriched
        OMNIUM_SLOT_BY_ENTRY[_entry["entry_id"]] = _slot["slot_id"]


def parse_omnium_talents(raw: str) -> dict[str, Any]:
    """
    Parse an `omnium_talents=...` value (either `136822:1/...` or `rune_of_unleashed_fire/...`)
    into structured active selections, preserving slot mutual exclusion rules.
    """
    raw_clean = (raw or "").strip()
    if raw_clean.lower().startswith("omnium_talents="):
        raw_clean = raw_clean.split("=", 1)[1].strip()

    slot_selected: dict[str, int] = {}
    ranks: dict[int, int] = {}
    unknown_tokens: list[str] = []

    if raw_clean:
        for part in raw_clean.split("/"):
            p = part.strip()
            if not p:
                continue
            rank = 1
            ident = p
            if ":" in p:
                ident, r_str = p.split(":", 1)
                ident = ident.strip()
                r_str = r_str.strip()
                if r_str.isdigit():
                    rank = int(r_str)
            if rank <= 0:
                continue

            entry = None
            if ident.isdigit():
                entry = OMNIUM_BY_ID.get(int(ident))
            else:
                norm_tok = ident.lower().replace("-", "_").replace(" ", "_")
                entry = OMNIUM_BY_TOKEN.get(norm_tok)

            if entry:
                eid = entry["entry_id"]
                sid = entry["slot_id"]
                slot_selected[sid] = eid
                ranks[eid] = min(rank, entry["max_rank"])
            else:
                unknown_tokens.append(p)

    # Canonical order by slot order
    ordered_entries: list[dict[str, Any]] = []
    canonical_parts: list[str] = []
    for slot in OMNIUM_SLOTS:
        eid = slot_selected.get(slot["slot_id"])
        if eid and eid in OMNIUM_BY_ID:
            ent = OMNIUM_BY_ID[eid]
            rk = ranks.get(eid, 1)
            ordered_entries.append({**ent, "rank": rk})
            canonical_parts.append(f"{eid}:{rk}")

    return {
        "raw": raw_clean,
        "canonical": "/".join(canonical_parts),
        "slot_selected": slot_selected,
        "active_ids": [e["entry_id"] for e in ordered_entries],
        "active_entries": ordered_entries,
        "unknown_tokens": unknown_tokens,
        "count": len(ordered_entries),
    }


def build_omnium_talents_string(selected_ids: list[int] | list[str]) -> str:
    """
    Build a canonical, valid `entry_id:1/...` string from selected entry IDs,
    enforcing single selection per choice slot.
    """
    slot_selected: dict[str, int] = {}
    for raw_id in selected_ids:
        eid: int | None = None
        if isinstance(raw_id, int):
            eid = raw_id
        elif isinstance(raw_id, str):
            s = raw_id.strip()
            if ":" in s:
                s = s.split(":", 1)[0].strip()
            if s.isdigit():
                eid = int(s)
            elif s.lower() in OMNIUM_BY_TOKEN:
                eid = OMNIUM_BY_TOKEN[s.lower()]["entry_id"]
        if eid and eid in OMNIUM_BY_ID:
            slot_selected[OMNIUM_BY_ID[eid]["slot_id"]] = eid

    parts = []
    for slot in OMNIUM_SLOTS:
        eid = slot_selected.get(slot["slot_id"])
        if eid:
            parts.append(f"{eid}:1")
    return "/".join(parts)


def sanitize_omnium_string(raw: str) -> str:
    parsed = parse_omnium_talents(raw)
    return parsed["canonical"]


def validate_consumable(category: str, value: str | None) -> str:
    if not value:
        return "auto"
    val = value.strip()
    allowed = ALLOWED_CONSUMABLE_VALUES.get(category, set())
    if val in allowed:
        return val
    return "auto"


def get_consumable_item(category: str, value: str) -> dict[str, Any] | None:
    for item in CONSUMABLE_CATALOG.get(category, []):
        if item["value"] == value:
            return item
    return None


def get_consumable_label(category: str, value: str) -> str:
    item = get_consumable_item(category, value)
    return item["label_zh"] if item else value


def get_consumable_short_label(category: str, value: str) -> str:
    item = get_consumable_item(category, value)
    if not item:
        return value
    return item.get("short_zh") or item["label_zh"].split(" (")[0]


def describe_omnium_talents(raw: str) -> dict[str, Any]:
    """
    Return a rich Chinese human-readable description of an omnium_talents string
    for results tables, champion banners, and compare cards.
    """
    parsed = parse_omnium_talents(raw)
    entries = parsed["active_entries"]
    slot_map = {e["slot_id"]: e for e in entries}
    stat_entry = slot_map.get("stat")
    core_entry = slot_map.get("core")
    cap_entry = slot_map.get("capstone")
    emp_entry = slot_map.get("empowerment")
    apex_entry = slot_map.get("apex")

    parts = []
    if core_entry:
        parts.append(f"{core_entry['name_zh']}({core_entry['short_zh']})")
    if stat_entry:
        emp_txt = "·含增效+50%" if emp_entry else ""
        parts.append(f"{stat_entry['name_zh']}[#{stat_entry['entry_id']}]({stat_entry['short_zh']}{emp_txt})")
    if cap_entry:
        parts.append(f"{cap_entry['name_zh']}({cap_entry['short_zh']})")
    if apex_entry:
        parts.append(apex_entry["name_zh"])

    return {
        "canonical": parsed["canonical"],
        "summary_zh": " / ".join(parts) if parts else "未激活万奥节点",
        "stat_rune": stat_entry,
        "core_rune": core_entry,
        "capstone_rune": cap_entry,
        "has_empowerment": bool(emp_entry),
        "nodes": [
            {
                "slot_id": e["slot_id"],
                "row": e["row"],
                "entry_id": e["entry_id"],
                "name_zh": e["name_zh"],
                "name_en": e["name_en"],
                "short_zh": e["short_zh"],
                "effect_zh": e["effect_zh"],
                "stat": e.get("stat"),
            }
            for e in entries
        ],
    }


# ---- WoW 12.1.7 Midnight Gems (★2) — 100% Calibrated Against Local SimC 12.1.7.71535 ----
GEMS_12_1_7: list[dict[str, Any]] = [
    # Unique-Equipped Diamonds (Limit 1 across all sockets)
    {
        "gem_id": 240983,
        "unique": True,
        "group": "unique",
        "label_zh": "高阶永歌钻石 (+32 主属性 · 独特限1)",
        "short_zh": "永歌钻(+32主)",
        "label_en": "Indecipherable Eversong Diamond (R2)",
        "effect_zh": "本机 12.1.7 实测主属性 +32，独特装备限 1 颗",
        "stats": {"primary": 32},
    },
    {
        "gem_id": 240967,
        "unique": True,
        "group": "unique",
        "label_zh": "强效永歌钻石 (+23 主属性 + 暴伤/色 · 独特限1)",
        "short_zh": "强效永歌钻(+23主/暴伤)",
        "label_en": "Powerful Eversong Diamond (R2)",
        "effect_zh": "本机 12.1.7 实测主属性 +23，且每种不同颜色宝石提供 +0.15% 暴击伤害效果，独特限 1 颗",
        "stats": {"primary": 23},
    },
    {
        "gem_id": 240969,
        "unique": True,
        "group": "unique",
        "label_zh": "大地永歌钻石 (+23 主属性 + 法力/色 · 独特限1)",
        "short_zh": "大地永歌钻(+23主/法力)",
        "label_en": "Telluric Eversong Diamond (R2)",
        "effect_zh": "本机 12.1.7 实测主属性 +23，且每种不同颜色宝石提供 +1% 最大法力，独特限 1 颗",
        "stats": {"primary": 23},
    },
    {
        "gem_id": 240971,
        "unique": True,
        "group": "unique",
        "label_zh": "坚韧永歌钻石 (+23 主属性 / +13 护甲 · 独特限1)",
        "short_zh": "坚韧永歌钻(+23主/护甲)",
        "label_en": "Enduring Eversong Diamond (R2)",
        "effect_zh": "本机 12.1.7 实测主属性 +23、额外护甲 +13，独特限 1 颗",
        "stats": {"primary": 23},
    },
    # Regular Dual-Stat & Single-Stat R2 Gems (Fill sockets)
    # Crit primary
    {"gem_id": 240906, "unique": False, "group": "crit", "label_zh": "迅捷石榴石 (+16 暴击 / +7 急速)", "short_zh": "+16暴/+7急", "label_en": "Quick Garnet (R2)", "effect_zh": "本机 12.1.7 实测暴击 +16、急速 +7", "stats": {"crit": 16, "haste": 7}},
    {"gem_id": 240908, "unique": False, "group": "crit", "label_zh": "精湛石榴石 (+16 暴击 / +7 精通)", "short_zh": "+16暴/+7精", "label_en": "Masterful Garnet (R2)", "effect_zh": "本机 12.1.7 实测暴击 +16、精通 +7", "stats": {"crit": 16, "mastery": 7}},
    {"gem_id": 240910, "unique": False, "group": "crit", "label_zh": "全能石榴石 (+16 暴击 / +7 全能)", "short_zh": "+16暴/+7全", "label_en": "Versatile Garnet (R2)", "effect_zh": "本机 12.1.7 实测暴击 +16、全能 +7", "stats": {"crit": 16, "versatility": 7}},
    {"gem_id": 240904, "unique": False, "group": "crit", "label_zh": "致命石榴石 (+17 纯暴击)", "short_zh": "+17纯暴", "label_en": "Deadly Garnet (R2)", "effect_zh": "本机 12.1.7 实测暴击 +17", "stats": {"crit": 17}},
    # Haste primary
    {"gem_id": 240890, "unique": False, "group": "haste", "label_zh": "致命橄榄石 (+16 急速 / +7 暴击)", "short_zh": "+16急/+7暴", "label_en": "Deadly Peridot (R2)", "effect_zh": "本机 12.1.7 实测急速 +16、暴击 +7", "stats": {"haste": 16, "crit": 7}},
    {"gem_id": 240892, "unique": False, "group": "haste", "label_zh": "精湛橄榄石 (+16 急速 / +7 精通)", "short_zh": "+16急/+7精", "label_en": "Masterful Peridot (R2)", "effect_zh": "本机 12.1.7 实测急速 +16、精通 +7", "stats": {"haste": 16, "mastery": 7}},
    {"gem_id": 240894, "unique": False, "group": "haste", "label_zh": "全能橄榄石 (+16 急速 / +7 全能)", "short_zh": "+16急/+7全", "label_en": "Versatile Peridot (R2)", "effect_zh": "本机 12.1.7 实测急速 +16、全能 +7", "stats": {"haste": 16, "versatility": 7}},
    {"gem_id": 240888, "unique": False, "group": "haste", "label_zh": "迅捷橄榄石 (+17 纯急速)", "short_zh": "+17纯急", "label_en": "Quick Peridot (R2)", "effect_zh": "本机 12.1.7 实测急速 +17", "stats": {"haste": 17}},
    # Mastery primary
    {"gem_id": 240898, "unique": False, "group": "mastery", "label_zh": "致命紫水晶 (+16 精通 / +7 暴击)", "short_zh": "+16精/+7暴", "label_en": "Deadly Amethyst (R2)", "effect_zh": "本机 12.1.7 实测精通 +16、暴击 +7", "stats": {"mastery": 16, "crit": 7}},
    {"gem_id": 240900, "unique": False, "group": "mastery", "label_zh": "迅捷紫水晶 (+16 精通 / +7 急速)", "short_zh": "+16精/+7急", "label_en": "Quick Amethyst (R2)", "effect_zh": "本机 12.1.7 实测精通 +16、急速 +7", "stats": {"mastery": 16, "haste": 7}},
    {"gem_id": 240902, "unique": False, "group": "mastery", "label_zh": "全能紫水晶 (+16 精通 / +7 全能)", "short_zh": "+16精/+7全", "label_en": "Versatile Amethyst (R2)", "effect_zh": "本机 12.1.7 实测精通 +16、全能 +7", "stats": {"mastery": 16, "versatility": 7}},
    {"gem_id": 240896, "unique": False, "group": "mastery", "label_zh": "精湛紫水晶 (+17 纯精通)", "short_zh": "+17纯精", "label_en": "Masterful Amethyst (R2)", "effect_zh": "本机 12.1.7 实测精通 +17", "stats": {"mastery": 17}},
    # Versatility primary
    {"gem_id": 240914, "unique": False, "group": "versatility", "label_zh": "致命青金石 (+16 全能 / +7 暴击)", "short_zh": "+16全/+7暴", "label_en": "Deadly Lapis (R2)", "effect_zh": "本机 12.1.7 实测全能 +16、暴击 +7", "stats": {"versatility": 16, "crit": 7}},
    {"gem_id": 240916, "unique": False, "group": "versatility", "label_zh": "迅捷青金石 (+16 全能 / +7 急速)", "short_zh": "+16全/+7急", "label_en": "Quick Lapis (R2)", "effect_zh": "本机 12.1.7 实测全能 +16、急速 +7", "stats": {"versatility": 16, "haste": 7}},
    {"gem_id": 240918, "unique": False, "group": "versatility", "label_zh": "精湛青金石 (+16 全能 / +7 精通)", "short_zh": "+16全/+7精", "label_en": "Masterful Lapis (R2)", "effect_zh": "本机 12.1.7 实测全能 +16、精通 +7", "stats": {"versatility": 16, "mastery": 7}},
    {"gem_id": 240912, "unique": False, "group": "versatility", "label_zh": "全能青金石 (+17 纯全能)", "short_zh": "+17纯全", "label_en": "Versatile Lapis (R2)", "effect_zh": "本机 12.1.7 实测全能 +17", "stats": {"versatility": 17}},
]

GEMS_BY_ID: dict[int, dict[str, Any]] = {g["gem_id"]: g for g in GEMS_12_1_7}

# ---- WoW 12.1.7 Midnight Enchants (★2) — 100% Calibrated Against Local SimC 12.1.7.71535 ----
ENCHANTS_12_1_7: dict[str, dict[str, Any]] = {
    "main_hand": {
        "slot_zh": "武器附魔 (主手)",
        "slot_en": "Weapon",
        "target_slots": ["main_hand"],
        "dps_primary": True,
        "entries": [
            {"enchant_id": 8689, "label_zh": "哈什埃仪式 ★2 (触发 +141 副属性/偏最高)", "short_zh": "哈什埃仪式(+141副)", "label_en": "Rite of the Hash'ey (R2)", "effect_zh": "12.1.7 实测 3 RPPM 触发 +141 副属性持续 15s（血量>80%偏向最高副属性）"},
            {"enchant_id": 8039, "label_zh": "任多雷的敏锐 ★2 (触发 +66 主属性)", "short_zh": "任多雷敏锐(+66主)", "label_en": "Acuity of the Ren'dorei (R2)", "effect_zh": "12.1.7 实测 3 RPPM 触发 +66 主属性持续 15s"},
            {"enchant_id": 7981, "label_zh": "加亚莱的精准 ★2 (触发 +125 暴击)", "short_zh": "加亚莱精准(+125暴)", "label_en": "Jan'alai's Precision (R2)", "effect_zh": "12.1.7 实测 3 RPPM 触发 +125 暴击持续 15s"},
            {"enchant_id": 7983, "label_zh": "狂战士之怒 ★2 (触发 +125 急速)", "short_zh": "狂战士之怒(+125急)", "label_en": "Berserker's Rage (R2)", "effect_zh": "12.1.7 实测 3 RPPM 触发 +125 急速持续 15s"},
            {"enchant_id": 8041, "label_zh": "奥术精通 ★2 (触发 +125 精通)", "short_zh": "奥术精通(+125精)", "label_en": "Arcane Mastery (R2)", "effect_zh": "12.1.7 实测 3 RPPM 触发 +125 精通持续 15s"},
            {"enchant_id": 8011, "label_zh": "星魂韧性 ★2 (触发 +125 全能)", "short_zh": "星魂韧性(+125全)", "label_en": "Worldsoul Tenacity (R2)", "effect_zh": "12.1.7 实测 3 RPPM 触发 +125 全能持续 15s"},
            {"enchant_id": 7979, "label_zh": "哈拉兹之力 ★2 (2 RPPM 流血伤害)", "short_zh": "哈拉兹之力(流血)", "label_en": "Strength of Halazzi (R2)", "effect_zh": "12.1.7 实测 2 RPPM（受急速加成）触发持续流血伤害"},
            {"enchant_id": 8037, "label_zh": "辛多雷之焰 ★2 (2 RPPM 火焰伤害)", "short_zh": "辛多雷之焰(火焰)", "label_en": "Flames of the Sin'dorei (R2)", "effect_zh": "12.1.7 实测 2 RPPM（受急速加成）触发火焰伤害"},
        ],
    },
    "finger": {
        "slot_zh": "戒指附魔 (双戒同步)",
        "slot_en": "Rings",
        "target_slots": ["finger1", "finger2"],
        "dps_primary": True,
        "entries": [
            {"enchant_id": 7967, "label_zh": "雄鹰之眼 ★2 (+2% 暴击伤害效果)", "short_zh": "雄鹰之眼(+2%暴伤)", "label_en": "Eyes of the Eagle (R2)", "effect_zh": "12.1.7 实测每枚戒指提高 +2% 暴击伤害/效果"},
            {"enchant_id": 7997, "label_zh": "自然之怒 ★2 (+29 暴击)", "short_zh": "自然之怒(+29暴)", "label_en": "Nature's Fury (R2)", "effect_zh": "12.1.7 实测每枚戒指 +29 暴击（双戒 +58）", "stat": "crit", "amount": 29},
            {"enchant_id": 8025, "label_zh": "银月迅捷 ★2 (+29 急速)", "short_zh": "银月迅捷(+29急)", "label_en": "Silvermoon's Alacrity (R2)", "effect_zh": "12.1.7 实测每枚戒指 +29 急速（双戒 +58）", "stat": "haste", "amount": 29},
            {"enchant_id": 7969, "label_zh": "祖尔金的精通 ★2 (+29 精通)", "short_zh": "祖尔金精通(+29精)", "label_en": "Zul'jin's Mastery (R2)", "effect_zh": "12.1.7 实测每枚戒指 +29 精通（双戒 +58）", "stat": "mastery", "amount": 29},
            {"enchant_id": 8027, "label_zh": "银月韧性 ★2 (+29 全能)", "short_zh": "银月韧性(+29全)", "label_en": "Silvermoon's Tenacity (R2)", "effect_zh": "12.1.7 实测每枚戒指 +29 全能（双戒 +58）", "stat": "versatility", "amount": 29},
        ],
    },
    "chest": {
        "slot_zh": "胸甲附魔",
        "slot_en": "Chest",
        "target_slots": ["chest"],
        "dps_primary": True,
        "entries": [
            {"enchant_id": 7987, "label_zh": "星魂印记 ★2 (+50 全主属性)", "short_zh": "星魂印记(+50主)", "label_en": "Mark of the Worldsoul (R2)", "effect_zh": "12.1.7 实测智/敏/力全主属性 +50"},
            {"enchant_id": 8013, "label_zh": "魔导师印记 ★2 (+40 智力 + 法力)", "short_zh": "魔导师印记(+40智)", "label_en": "Mark of the Magister (R2)", "effect_zh": "12.1.7 实测智力 +40 并提高最大法力"},
            {"enchant_id": 7985, "label_zh": "护根者印记 ★2 (+40 敏捷 + 加速)", "short_zh": "护根者印记(+40敏)", "label_en": "Mark of the Rootwarden (R2)", "effect_zh": "12.1.7 实测敏捷 +40 并提供加速"},
            {"enchant_id": 7957, "label_zh": "纳洛拉克印记 ★2 (+40 力量 / +116 耐力)", "short_zh": "纳洛拉克(+40力)", "label_en": "Mark of Nalorakk (R2)", "effect_zh": "12.1.7 实测力量 +40、耐力 +116"},
        ],
    },
    "legs": {
        "slot_zh": "腿部附魔 (魔线/护甲片)",
        "slot_en": "Legs",
        "target_slots": ["legs"],
        "dps_primary": True,
        "entries": [
            {"enchant_id": 7935, "label_zh": "日炎丝绸魔线 ★2 (+41 智力 / +115 耐力)", "short_zh": "日炎魔线(+41智)", "label_en": "Sunfire Silk Spellthread (R2)", "effect_zh": "12.1.7 实测智力 +41、耐力 +115（法系通用）"},
            {"enchant_id": 7937, "label_zh": "奥纹魔线 ★2 (+41 智力 / +4% 法力)", "short_zh": "奥纹魔线(+41智/蓝)", "label_en": "Arcanoweave Spellthread (R2)", "effect_zh": "12.1.7 实测智力 +41、最大法力 +4%"},
            {"enchant_id": 8159, "label_zh": "林猎护甲片 ★2 (+41 敏/力 / +115 耐力)", "short_zh": "林猎护甲片(+41敏力)", "label_en": "Forest Hunter's Armor Kit (R2)", "effect_zh": "12.1.7 实测敏捷或力量 +41、耐力 +115"},
            {"enchant_id": 8163, "label_zh": "血骑士护甲片 ★2 (+41 敏/力 / +27 护甲)", "short_zh": "血骑士护甲片(+41敏力)", "label_en": "Blood Knight's Armor Kit (R2)", "effect_zh": "12.1.7 实测敏捷或力量 +41、护甲 +27"},
            {"enchant_id": 8161, "label_zh": "萨拉斯斥候护甲片 ★2 (+24 敏/力 + 闪避)", "short_zh": "斥候护甲片(+24敏力)", "label_en": "Thalassian Scout Armor Kit (R2)", "effect_zh": "12.1.7 实测敏捷或力量 +24 并提供闪避"},
        ],
    },
    "head": {
        "slot_zh": "头部附魔 (生存/三级)",
        "slot_en": "Head",
        "target_slots": ["head"],
        "dps_primary": False,
        "entries": [
            {"enchant_id": 7991, "label_zh": "强化速度祝福 ★2 (加速)", "short_zh": "头·速度祝福", "label_en": "Empowered Blessing of Speed (R2)", "effect_zh": "12.1.7 头部附魔，提高加速"},
            {"enchant_id": 7961, "label_zh": "强化吸血妖术 ★2 (吸血)", "short_zh": "头·吸血妖术", "label_en": "Empowered Hex of Leeching (R2)", "effect_zh": "12.1.7 头部附魔，提高吸血"},
            {"enchant_id": 8017, "label_zh": "强化闪避符文 ★2 (闪避)", "short_zh": "头·闪避符文", "label_en": "Empowered Rune of Avoidance (R2)", "effect_zh": "12.1.7 头部附魔，提高闪避"},
        ],
    },
    "shoulder": {
        "slot_zh": "肩部附魔 (生存/三级)",
        "slot_en": "Shoulders",
        "target_slots": ["shoulder"],
        "dps_primary": False,
        "entries": [
            {"enchant_id": 8001, "label_zh": "阿梅达希尔的优雅 ★2 (闪避)", "short_zh": "肩·优雅(闪避)", "label_en": "Amirdrassil's Grace (R2)", "effect_zh": "12.1.7 肩部附魔，提高闪避"},
            {"enchant_id": 7973, "label_zh": "阿基尔佐恩的迅捷 ★2 (加速)", "short_zh": "肩·迅捷(加速)", "label_en": "Akil'zon's Swiftness (R2)", "effect_zh": "12.1.7 肩部附魔，提高加速"},
            {"enchant_id": 8031, "label_zh": "银月愈合 ★2 (吸血)", "short_zh": "肩·愈合(吸血)", "label_en": "Silvermoon's Mending (R2)", "effect_zh": "12.1.7 肩部附魔，提高吸血"},
        ],
    },
    "feet": {
        "slot_zh": "靴子附魔 (耐力/三级)",
        "slot_en": "Feet",
        "target_slots": ["feet"],
        "dps_primary": False,
        "entries": [
            {"enchant_id": 8019, "label_zh": "远行者之猎 ★2 (+232 耐力/加速)", "short_zh": "靴·远行者(+232耐)", "label_en": "Farstrider's Hunt (R2)", "effect_zh": "12.1.7 实测耐力 +232 并提高加速"},
            {"enchant_id": 7993, "label_zh": "莎拉达希尔之根 ★2 (+232 耐力/吸血)", "short_zh": "靴·世界树根(+232耐)", "label_en": "Shaladrassil's Roots (R2)", "effect_zh": "12.1.7 实测耐力 +232 并提高吸血"},
            {"enchant_id": 7963, "label_zh": "猞猁敏捷 ★2 (+232 耐力/闪避)", "short_zh": "靴·猞猁敏捷(+232耐)", "label_en": "Lynx's Dexterity (R2)", "effect_zh": "12.1.7 实测耐力 +232 并提高闪避"},
        ],
    },
}

ENCHANTS_BY_ID: dict[int, dict[str, Any]] = {}
for _eslot, _egroup in ENCHANTS_12_1_7.items():
    for _eent in _egroup["entries"]:
        ENCHANTS_BY_ID[_eent["enchant_id"]] = {
            **_eent,
            "slot_group": _eslot,
            "slot_zh": _egroup["slot_zh"],
            "target_slots": _egroup["target_slots"],
        }


def get_gem_item(gem_id: int) -> dict[str, Any] | None:
    return GEMS_BY_ID.get(int(gem_id))


def get_enchant_item(enchant_id: int) -> dict[str, Any] | None:
    return ENCHANTS_BY_ID.get(int(enchant_id))


def get_gamedata_catalog() -> dict[str, Any]:
    return {
        "wow_version": "12.1.7",
        "consumables": CONSUMABLE_CATALOG,
        "omnium_slots": OMNIUM_SLOTS,
        "gems": GEMS_12_1_7,
        "enchants": ENCHANTS_12_1_7,
    }
