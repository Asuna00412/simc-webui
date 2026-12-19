from __future__ import annotations

import itertools
import re
from typing import Any

from .config import (
    DEFAULT_THREADS,
    MAX_COMPARE_PROFILESETS,
    MAX_STAT_OPT_JOINT_COMBOS,
    MAX_TOP_GEAR_COMBINATIONS,
)
from .consumable_matrix import compute_consumable_matrix_combinations
from .joint_runner import compute_unified_joint_combinations, normalize_joint_dimensions
from .gamedata import (
    describe_omnium_talents,
    get_consumable_label,
    sanitize_omnium_string,
    validate_consumable,
)
from .parser import WOW_CLASSES, parse_simc_profile
from .sanitizer import CONSUMABLE_DIRECTIVES, sanitize_override_snippet, sanitize_simc_text
from .stat_optimizer import SECONDARY_STATS, STAT_META

ALLOWED_FIGHT_STYLES = {
    "Patchwerk",
    "DungeonSlice",
    "HecticAddCleave",
    "TargetDummy",
    "CleaveAdd",
}

ACCURACY_PRESETS = {
    "fast": {"label": "快速", "target_error": 0.5, "iterations": 1000, "est_sec_per_set": 0.18},
    "standard": {"label": "标准", "target_error": 0.2, "iterations": 10000, "est_sec_per_set": 0.65},
    "high": {"label": "高精度", "target_error": 0.1, "iterations": 50000, "est_sec_per_set": 2.4},
}

PAWN_STAT_MAP = {
    "Int": "Intellect",
    "Agi": "Agility",
    "Str": "Strength",
    "Crit": "CritRating",
    "Haste": "HasteRating",
    "Mastery": "MasteryRating",
    "Vers": "Versatility",
    "WDPS": "Dps",
    "WO_DPS": "OffHandDps",
    "AP": "Ap",
    "SP": "SpellPower",
}

STAT_ZH_LABELS = {
    "Int": "智力",
    "Agi": "敏捷",
    "Str": "力量",
    "Crit": "暴击",
    "Haste": "急速",
    "Mastery": "精通",
    "Vers": "全能",
    "SP": "法术强度",
    "AP": "攻击强度",
    "WDPS": "武器秒伤",
    "WO_DPS": "副手秒伤",
}


def _safe_profileset_name(name: str, fallback: str) -> str:
    cleaned = re.sub(r'["\r\n\t\\]+', " ", name).strip()
    cleaned = re.sub(r"\s+", " ", cleaned)
    return cleaned[:90] if cleaned else fallback


def compute_top_gear_combinations(
    parsed: dict[str, Any],
    selected_uids: list[str],
    include_empty_offhand: bool = False,
    compare_flasks: list[str] | None = None,
    compare_potions: list[str] | None = None,
    compare_omnium_sets: list[dict[str, str]] | None = None,
) -> dict[str, Any]:
    """
    Compute Raidbots-style Top Gear item combinations from equipped items + selected bag items,
    plus optional 12.1.7 consumable (flask / potion) and Omnium Tome comparison axes.
    Handles single slots and paired slots (finger1/finger2, trinket1/trinket2) properly.
    """
    equipped_by_slot: dict[str, dict[str, Any]] = {item["slot"]: item for item in parsed["equipped"]}
    bag_by_uid: dict[str, dict[str, Any]] = {item["uid"]: item for item in parsed["bag_items"]}

    selected_by_group: dict[str, list[dict[str, Any]]] = {}
    for uid in selected_uids:
        item = bag_by_uid.get(uid)
        if item:
            selected_by_group.setdefault(item["group"], []).append(item)

    # Each axis in `axes` is a list of choices; each choice is:
    #   {"is_baseline": bool, "overrides": list[tuple[slot, payload]], "diff_items": list[dict]}
    axes: list[list[dict[str, Any]]] = []

    # 1. Paired groups: trinket, finger
    for grp, s1, s2 in (("trinket", "trinket1", "trinket2"), ("finger", "finger1", "finger2")):
        sel_bags = selected_by_group.get(grp, [])
        if not sel_bags:
            continue

        eq1 = equipped_by_slot.get(s1)
        eq2 = equipped_by_slot.get(s2)
        baseline_pool = [x for x in (eq1, eq2) if x is not None]
        allow_same_id = bool(eq1 and eq2 and eq1.get("item_id") and eq1.get("item_id") == eq2.get("item_id"))

        pool = baseline_pool + sel_bags
        choices: list[dict[str, Any]] = []
        seen_signatures: set[tuple[str, str]] = set()

        for a, b in itertools.combinations(pool, 2):
            # Prevent equipping two copies of the same unique item id (unless already worn in baseline)
            if (
                not allow_same_id
                and a.get("item_id")
                and b.get("item_id")
                and a["item_id"] == b["item_id"]
            ):
                continue

            sig = tuple(sorted((a["payload"], b["payload"])))
            if sig in seen_signatures:
                continue
            seen_signatures.add(sig)

            is_base = (
                len(baseline_pool) == 2
                and {a["uid"], b["uid"]} == {baseline_pool[0]["uid"], baseline_pool[1]["uid"]}
            )

            overrides = []
            diff_items = []
            if not is_base:
                overrides.append((s1, a["payload"]))
                overrides.append((s2, b["payload"]))
                base_uids = {x["uid"] for x in baseline_pool}
                for chosen in (a, b):
                    is_new = chosen["uid"] not in base_uids
                    diff_items.append({
                        "slot": grp,
                        "name": chosen["name"],
                        "ilvl": chosen.get("ilvl"),
                        "item_id": chosen.get("item_id"),
                        "is_new": is_new,
                    })

            choices.append({
                "is_baseline": is_base,
                "overrides": overrides,
                "diff_items": diff_items,
            })

        if choices:
            axes.append(choices)

    # 2. Single slots (including main_hand & off_hand)
    single_slots = [
        "head", "neck", "shoulder", "back", "chest", "wrist",
        "hands", "waist", "legs", "feet", "main_hand", "off_hand",
    ]
    for slot in single_slots:
        sel_bags = selected_by_group.get(slot, [])
        if not sel_bags and not (slot == "off_hand" and include_empty_offhand):
            continue

        eq = equipped_by_slot.get(slot)
        choices = []
        if eq is not None:
            choices.append({
                "is_baseline": True,
                "overrides": [],
                "diff_items": [],
            })
        for bag in sel_bags:
            choices.append({
                "is_baseline": False,
                "overrides": [(slot, bag["payload"])],
                "diff_items": [{
                    "slot": slot,
                    "name": bag["name"],
                    "ilvl": bag.get("ilvl"),
                    "item_id": bag.get("item_id"),
                }],
            })
        if slot == "off_hand" and include_empty_offhand and eq is not None:
            choices.append({
                "is_baseline": False,
                "overrides": [("off_hand", "")],
                "diff_items": [{
                    "slot": "off_hand",
                    "name": "空副手 (配双手武器)",
                    "ilvl": None,
                    "item_id": None,
                }],
            })

        if choices:
            axes.append(choices)

    # 3. Optional 12.1.7 Consumable comparison axes (Flasks / Potions)
    valid_flasks: list[str] = []
    for fv in compare_flasks or []:
        v = validate_consumable("flask", fv)
        if v != "auto" and v not in valid_flasks:
            valid_flasks.append(v)
    if valid_flasks:
        fl_choices: list[dict[str, Any]] = []
        # Include baseline if gear axes also present or only 1 flask checked
        if axes or len(valid_flasks) == 1:
            fl_choices.append({"is_baseline": True, "overrides": [], "diff_items": []})
        for fv in valid_flasks:
            lbl = get_consumable_label("flask", fv).split(" (")[0]
            fl_choices.append({
                "is_baseline": False,
                "overrides": [("flask", fv)],
                "diff_items": [{"slot": "flask", "name": f"合剂: {lbl}", "ilvl": None, "item_id": None}],
            })
        axes.append(fl_choices)

    valid_potions: list[str] = []
    for pv in compare_potions or []:
        v = validate_consumable("potion", pv)
        if v != "auto" and v not in valid_potions:
            valid_potions.append(v)
    if valid_potions:
        pot_choices: list[dict[str, Any]] = []
        if axes or len(valid_potions) == 1:
            pot_choices.append({"is_baseline": True, "overrides": [], "diff_items": []})
        for pv in valid_potions:
            lbl = get_consumable_label("potion", pv).split(" (")[0]
            pot_choices.append({
                "is_baseline": False,
                "overrides": [("potion", pv)],
                "diff_items": [{"slot": "potion", "name": f"药水: {lbl}", "ilvl": None, "item_id": None}],
            })
        axes.append(pot_choices)

    # 4. Optional Omnium Tome comparison axis
    valid_omnium: list[dict[str, str]] = []
    seen_omnium_str: set[str] = set()
    for om in compare_omnium_sets or []:
        canon = sanitize_omnium_string(om.get("omnium_talents", ""))
        if canon and canon not in seen_omnium_str:
            seen_omnium_str.add(canon)
            valid_omnium.append({
                "name": _safe_profileset_name(om.get("name", ""), "万奥配置"),
                "omnium_talents": canon,
            })
    if valid_omnium:
        om_choices: list[dict[str, Any]] = []
        if axes or len(valid_omnium) == 1:
            om_choices.append({"is_baseline": True, "overrides": [], "diff_items": []})
        for om in valid_omnium:
            om_choices.append({
                "is_baseline": False,
                "overrides": [("omnium_talents", om["omnium_talents"])],
                "diff_items": [{"slot": "omnium", "name": f"万奥: {om['name']}", "ilvl": None, "item_id": None}],
            })
        axes.append(om_choices)

    if not axes:
        return {
            "total_combinations": 1,
            "profilesets_count": 0,
            "exceeds_limit": False,
            "max_limit": MAX_TOP_GEAR_COMBINATIONS,
            "combinations": [],
        }

    total = 1
    for ax in axes:
        total *= len(ax)

    exceeds = total > MAX_TOP_GEAR_COMBINATIONS
    combos: list[dict[str, Any]] = []
    if not exceeds:
        idx = 0
        for product in itertools.product(*axes):
            if all(ch["is_baseline"] for ch in product):
                continue
            idx += 1
            overrides: list[tuple[str, str]] = []
            diff_items: list[dict[str, Any]] = []
            for ch in product:
                overrides.extend(ch["overrides"])
                diff_items.extend(ch["diff_items"])

            label_parts = [
                f"{d['name']}({d['ilvl']})" if d.get("ilvl") else d["name"]
                for d in diff_items
            ]
            name = _safe_profileset_name(" + ".join(label_parts), f"配装方案 #{idx}")
            # Ensure uniqueness across combinations
            combos.append({
                "name": name,
                "overrides": overrides,
                "diff_items": diff_items,
            })

        # Disambiguate identical display names if same-name different-bonus items exist
        name_counts: dict[str, int] = {}
        for c in combos:
            name_counts[c["name"]] = name_counts.get(c["name"], 0) + 1
        seen_names: dict[str, int] = {}
        for c in combos:
            nm = c["name"]
            if name_counts[nm] > 1:
                seen_names[nm] = seen_names.get(nm, 0) + 1
                c["name"] = f"{nm} #{seen_names[nm]}"

    return {
        "total_combinations": total,
        "profilesets_count": len(combos),
        "exceeds_limit": exceeds,
        "max_limit": MAX_TOP_GEAR_COMBINATIONS,
        "combinations": combos,
    }


def _describe_snippet_lines(safe_lines: list[str]) -> dict[str, Any]:
    omnium_info: dict[str, Any] | None = None
    readable_tags: list[str] = []
    for line in safe_lines:
        if "=" not in line:
            continue
        k, v = line.split("=", 1)
        kl = k.strip().lower()
        vs = v.strip()
        if kl == "omnium_talents":
            omnium_info = describe_omnium_talents(vs)
        elif kl in ("flask", "potion", "food", "augmentation", "temporary_enchant"):
            cat_zh = {
                "flask": "合剂",
                "potion": "药水",
                "food": "食物",
                "augmentation": "强化符文",
                "temporary_enchant": "武器油",
            }[kl]
            readable_tags.append(f"{cat_zh}: {get_consumable_label(kl, vs)}")
        elif kl == "talents":
            readable_tags.append(f"天赋串 ({vs[:18]}…)")
    return {
        "omnium_info": omnium_info,
        "readable_tags": readable_tags,
    }


def _merge_joint_dimensions(
    joint_dimensions: dict[str, Any] | None = None,
    flasks: list[str] | None = None,
    foods: list[str] | None = None,
    potions: list[str] | None = None,
    omnium_sets: list[dict[str, str]] | None = None,
    gems: dict[str, Any] | None = None,
    enchants: dict[str, Any] | None = None,
) -> dict[str, Any]:
    jd = joint_dimensions or {}
    merged_flasks = list(dict.fromkeys([*(jd.get("flasks") or []), *(flasks or [])]))
    merged_foods = list(dict.fromkeys([*(jd.get("foods") or []), *(foods or [])]))
    merged_potions = list(dict.fromkeys([*(jd.get("potions") or []), *(potions or [])]))
    merged_omnium: list[dict[str, str]] = []
    seen_om: set[str] = set()
    for item in [*(jd.get("omnium_sets") or []), *(omnium_sets or [])]:
        if not isinstance(item, dict):
            continue
        ot = str(item.get("omnium_talents") or "").strip()
        if ot and ot not in seen_om:
            seen_om.add(ot)
            merged_omnium.append({"name": str(item.get("name") or ""), "omnium_talents": ot})
    merged_gems = gems if gems is not None else jd.get("gems")
    merged_enchants = enchants if enchants is not None else jd.get("enchants")
    return {
        "flasks": merged_flasks,
        "foods": merged_foods,
        "potions": merged_potions,
        "omnium_sets": merged_omnium,
        "gems": merged_gems or {},
        "enchants": merged_enchants or {},
    }


def build_simc_job_input(
    *,
    raw_profile: str,
    mode: str,
    options: dict[str, Any],
    top_gear_selected_uids: list[str] | None = None,
    top_gear_empty_offhand: bool = False,
    top_gear_compare_flasks: list[str] | None = None,
    top_gear_compare_foods: list[str] | None = None,
    top_gear_compare_potions: list[str] | None = None,
    top_gear_compare_omnium: list[dict[str, str]] | None = None,
    joint_dimensions: dict[str, Any] | None = None,
    compare_sets: list[dict[str, str]] | None = None,
    override_talents: str | None = None,
    override_omnium_talents: str | None = None,
    strip_experimental: bool = False,
    stat_optimize_config: dict[str, Any] | None = None,
    consumable_matrix_config: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """
    Build the complete sanitized .simc input text and metadata for a simulation job.
    """
    parsed = parse_simc_profile(raw_profile)
    if not parsed["valid"]:
        raise ValueError("无法识别角色档案，请确认粘贴了完整的 /simc 导出文本（需包含职业与角色名）。")

    use_consumables = bool(options.get("use_consumables", True))
    flask_opt = validate_consumable("flask", options.get("flask"))
    potion_opt = validate_consumable("potion", options.get("potion"))
    food_opt = validate_consumable("food", options.get("food"))
    aug_opt = validate_consumable("augmentation", options.get("augmentation"))
    temp_ench_opt = validate_consumable("temporary_enchant", options.get("temporary_enchant"))

    strip_keys: set[str] = set()
    if not use_consumables:
        strip_keys.update(CONSUMABLE_DIRECTIVES)
    else:
        if flask_opt != "auto":
            strip_keys.update({"flask", "phial"})
        if potion_opt != "auto":
            strip_keys.add("potion")
        if food_opt != "auto":
            strip_keys.add("food")
        if aug_opt != "auto":
            strip_keys.add("augmentation")
        if temp_ench_opt != "auto":
            strip_keys.add("temporary_enchant")

    clean_omnium_override: str | None = None
    if override_omnium_talents is not None and not strip_experimental:
        stripped_om = override_omnium_talents.strip()
        if stripped_om == "__clear__":
            strip_keys.add("omnium_talents")
            clean_omnium_override = ""
        elif stripped_om:
            canon = sanitize_omnium_string(stripped_om)
            if canon:
                strip_keys.add("omnium_talents")
                clean_omnium_override = canon

    san = sanitize_simc_text(
        raw_profile,
        strip_experimental=strip_experimental,
        strip_engine_options=True,
        allow_profileset=False,
        strip_keys=strip_keys or None,
    )

    fight_style = options.get("fight_style", "Patchwerk")
    if fight_style not in ALLOWED_FIGHT_STYLES:
        fight_style = "Patchwerk"

    desired_targets = max(1, min(10, int(options.get("desired_targets", 1))))
    max_time = max(20, min(1200, int(options.get("max_time", 300))))
    threads = max(1, min(128, int(options.get("threads", DEFAULT_THREADS))))

    accuracy = options.get("accuracy", "fast")
    preset = ACCURACY_PRESETS.get(accuracy, ACCURACY_PRESETS["fast"])
    custom_iterations = options.get("custom_iterations")
    target_error = options.get("target_error")

    optimal_raid = bool(options.get("optimal_raid", True))
    bloodlust = bool(options.get("bloodlust", True))

    header_lines = [
        "# Generated by SimC Forge WebUI (WoW 12.1.7)",
        f"fight_style={fight_style}",
        f"desired_targets={desired_targets}",
        f"max_time={max_time}",
        f"threads={threads}",
        f"optimal_raid={1 if optimal_raid else 0}",
        f"override.bloodlust={1 if bloodlust else 0}",
    ]

    if custom_iterations and int(custom_iterations) > 0:
        iters = max(50, min(100000, int(custom_iterations)))
        header_lines.append(f"iterations={iters}")
        header_lines.append("target_error=0")
    else:
        te = float(target_error) if target_error is not None else float(preset["target_error"])
        te = max(0.05, min(2.0, te))
        header_lines.append(f"target_error={te}")
        header_lines.append(f"iterations={preset['iterations']}")

    footer_lines: list[str] = []

    if override_talents and override_talents.strip():
        clean_t = re.sub(r"[^A-Za-z0-9+/=_-]", "", override_talents.strip())
        if clean_t:
            footer_lines.append(f"talents={clean_t}")

    if clean_omnium_override:
        footer_lines.append(f"omnium_talents={clean_omnium_override}")

    if not use_consumables:
        footer_lines.extend([
            "flask=disabled",
            "food=disabled",
            "augmentation=disabled",
            "potion=disabled",
            "temporary_enchant=disabled",
        ])
    else:
        if flask_opt != "auto":
            footer_lines.append(f"flask={flask_opt}")
        if potion_opt != "auto":
            footer_lines.append(f"potion={potion_opt}")
        if food_opt != "auto":
            footer_lines.append(f"food={food_opt}")
        if aug_opt != "auto":
            footer_lines.append(f"augmentation={aug_opt}")
        if temp_ench_opt != "auto":
            footer_lines.append(f"temporary_enchant={temp_ench_opt}")

    profileset_meta: dict[str, dict[str, Any]] = {}
    blocked_extra: list[str] = list(san.blocked_lines)
    consumable_matrix_meta: dict[str, Any] | None = None
    joint_sim_meta: dict[str, Any] | None = None
    eff_stat_opt_cfg: dict[str, Any] = dict(stat_optimize_config or {})

    if mode == "stat_weights":
        footer_lines.append("calculate_scale_factors=1")
        scale_stats = options.get("scale_stats")
        if isinstance(scale_stats, list) and scale_stats:
            allowed_stats = {"strength", "agility", "intellect", "crit", "haste", "mastery", "versatility", "wdps", "wo_dps"}
            filtered = [s for s in scale_stats if s in allowed_stats]
            if filtered:
                footer_lines.append(f"scale_only={','.join(filtered)}")

    elif mode == "quick":
        merged_jd = _merge_joint_dimensions(joint_dimensions)
        has_jd = bool(
            merged_jd["flasks"]
            or merged_jd["foods"]
            or merged_jd["potions"]
            or merged_jd["omnium_sets"]
            or (merged_jd["gems"].get("unique_gems") or merged_jd["gems"].get("fill_gems"))
            or any(merged_jd["enchants"].values())
        )
        if has_jd:
            qj = compute_unified_joint_combinations(
                parsed=parsed,
                selected_uids=[],
                include_empty_offhand=False,
                flasks=merged_jd["flasks"],
                foods=merged_jd["foods"],
                potions=merged_jd["potions"],
                omnium_sets=merged_jd["omnium_sets"],
                gems=merged_jd["gems"],
                enchants=merged_jd["enchants"],
                include_gear_in_formula=False,
            )
            if qj["exceeds_limit"]:
                raise ValueError(
                    f"快速基线联合对比组合数 {qj['total_combinations']}（{qj['formula']}）超过上限 {qj['max_limit']} 组，请缩小勾选范围。"
                )
            if qj["combinations"]:
                joint_sim_meta = {
                    "kind": "quick_joint",
                    "formula": qj["formula"],
                    "has_gear_swaps": False,
                    "dimensions": qj["dimensions"],
                    "combinations": qj["combinations"],
                }

    elif mode == "top_gear":
        merged_jd = _merge_joint_dimensions(
            joint_dimensions,
            flasks=top_gear_compare_flasks,
            foods=top_gear_compare_foods,
            potions=top_gear_compare_potions,
            omnium_sets=top_gear_compare_omnium,
        )
        tg = compute_unified_joint_combinations(
            parsed=parsed,
            selected_uids=top_gear_selected_uids or [],
            include_empty_offhand=top_gear_empty_offhand,
            flasks=merged_jd["flasks"],
            foods=merged_jd["foods"],
            potions=merged_jd["potions"],
            omnium_sets=merged_jd["omnium_sets"],
            gems=merged_jd["gems"],
            enchants=merged_jd["enchants"],
            include_gear_in_formula=True,
        )
        if tg["exceeds_limit"]:
            raise ValueError(
                f"组合总数 {tg['total_combinations']}（{tg['formula']}）超过上限 {tg['max_limit']} 组，请缩小勾选范围（97~{tg['max_limit']} 组会自动启用智能分层筛选）。"
            )
        if not tg["combinations"] or tg["profilesets_count"] == 0:
            raise ValueError("请至少勾选一件背包候选装备，或在联合对比维度中选择附魔 / 宝石 / 万奥 / 合剂 / 食物 / 药水后再运行。")

        joint_sim_meta = {
            "kind": "top_gear",
            "formula": tg["formula"],
            "has_gear_swaps": tg["has_gear_swaps"],
            "dimensions": tg["dimensions"],
            "combinations": tg["combinations"],
        }

    elif mode == "compare":
        csets = compare_sets or []
        if not csets:
            raise ValueError("请至少添加一个自定义对比方案。")
        if len(csets) > MAX_COMPARE_PROFILESETS:
            raise ValueError(f"自定义对比方案数 {len(csets)} 超过上限 {MAX_COMPARE_PROFILESETS} 组，请适当减少方案数量。")

        footer_lines.append("profileset_metric=dps")
        used_names: set[str] = set()
        valid_count = 0
        for idx, item in enumerate(csets, start=1):
            raw_name = item.get("name", f"方案 {idx}")
            cname = _safe_profileset_name(raw_name, f"方案 {idx}")
            if cname in used_names:
                cname = f"{cname} #{idx}"
            used_names.add(cname)

            safe_lines, bad_lines = sanitize_override_snippet(
                item.get("snippet", ""),
                strip_experimental=strip_experimental,
            )
            blocked_extra.extend(bad_lines)
            if not safe_lines:
                continue
            valid_count += 1
            desc = _describe_snippet_lines(safe_lines)
            profileset_meta[cname] = {
                "snippet_lines": safe_lines,
                "omnium_info": desc["omnium_info"],
                "readable_tags": desc["readable_tags"],
            }
            for sline in safe_lines:
                footer_lines.append(f'profileset."{cname}"+={sline}')

        if valid_count == 0:
            raise ValueError("所有对比方案均为空或包含被拦截的非法指令，请输入有效的 SimC 配置行（如 talents=... 或 flask=...）。")

    elif mode == "consumable_matrix":
        cm_cfg = consumable_matrix_config or {}
        cm = compute_consumable_matrix_combinations(
            flasks=cm_cfg.get("flasks") or [],
            foods=cm_cfg.get("foods") or [],
            potions=cm_cfg.get("potions") or [],
            omnium_sets=cm_cfg.get("omnium_sets") or [],
        )
        if cm["exceeds_limit"]:
            raise ValueError(
                f"组合总数 {cm['total_combinations']}（{cm['formula']}）超过上限 {cm['max_limit']} 组，请减少勾选数量。"
            )
        if not cm["combinations"]:
            raise ValueError("请至少勾选 1 项合剂、食物、药水或万奥宝典方案后再运行组合对比。")

        # Optional stat deltas overlay (e.g., passed from Stat Optimizer optimal allocation)
        raw_deltas = cm_cfg.get("stat_deltas") or {}
        clean_deltas: dict[str, int] = {}
        for s in SECONDARY_STATS:
            if s in raw_deltas and raw_deltas[s] is not None:
                d_int = int(round(float(raw_deltas[s])))
                if d_int != 0:
                    clean_deltas[s] = d_int
                    footer_lines.append(f"{STAT_META[s]['enchant_key']}={d_int}")

        footer_lines.append("profileset_metric=dps")
        for combo in cm["combinations"]:
            cid = combo["id"]
            for k, v in combo["overrides"]:
                footer_lines.append(f'profileset."{cid}"+={k}={v}')

        consumable_matrix_meta = {
            "formula": cm["formula"],
            "dimensions": cm["dimensions"],
            "combinations": cm["combinations"],
            "stat_deltas": clean_deltas,
        }

    elif mode == "stat_optimize":
        jd_top = joint_dimensions or {}
        jd_cfg = eff_stat_opt_cfg.get("joint_dimensions") or {}
        merged_jd = _merge_joint_dimensions(
            jd_cfg,
            flasks=jd_top.get("flasks"),
            foods=jd_top.get("foods"),
            potions=jd_top.get("potions"),
            omnium_sets=jd_top.get("omnium_sets"),
            gems=jd_top.get("gems") if (jd_top.get("gems") and (jd_top["gems"].get("unique_gems") or jd_top["gems"].get("fill_gems"))) else jd_cfg.get("gems"),
            enchants=jd_top.get("enchants") if (jd_top.get("enchants") and any(jd_top["enchants"].values())) else jd_cfg.get("enchants"),
        )
        eff_stat_opt_cfg["joint_dimensions"] = merged_jd
        j_norm = normalize_joint_dimensions(
            flasks=merged_jd["flasks"],
            foods=merged_jd["foods"],
            potions=merged_jd["potions"],
            omnium_sets=merged_jd["omnium_sets"],
            gems=merged_jd["gems"],
            enchants=merged_jd["enchants"],
        )
        if j_norm["total"] > MAX_STAT_OPT_JOINT_COMBOS:
            raise ValueError(
                f"最优属性分配的联合搭配总数 {j_norm['total']}（{j_norm['formula']}）超过上限 {MAX_STAT_OPT_JOINT_COMBOS} 组，请适当减少勾选数量。"
            )

    else:
        raise ValueError(f"不支持的模拟模式: {mode}")

    full_input = "\n".join(header_lines) + "\n\n" + san.cleaned_text + "\n" + "\n".join(footer_lines) + "\n"

    norm_opts: dict[str, Any] = {
        "fight_style": fight_style,
        "desired_targets": desired_targets,
        "max_time": max_time,
        "threads": threads,
        "accuracy": accuracy,
        "optimal_raid": optimal_raid,
        "bloodlust": bloodlust,
        "use_consumables": use_consumables,
        "flask": flask_opt,
        "potion": potion_opt,
        "food": food_opt,
        "augmentation": aug_opt,
        "temporary_enchant": temp_ench_opt,
        "omnium_talents": clean_omnium_override if clean_omnium_override is not None else parsed["character"].get("omnium_talents", ""),
    }
    if mode == "stat_optimize":
        norm_opts["stat_optimize"] = eff_stat_opt_cfg
    if mode == "consumable_matrix" and consumable_matrix_meta is not None:
        norm_opts["consumable_matrix_meta"] = consumable_matrix_meta
    if joint_sim_meta is not None:
        norm_opts["joint_sim_meta"] = joint_sim_meta

    return {
        "simc_input": full_input,
        "parsed_profile": parsed,
        "profileset_meta": profileset_meta,
        "blocked_lines": blocked_extra,
        "experimental_lines": san.experimental_lines,
        "strip_experimental": strip_experimental,
        "normalized_options": norm_opts,
    }


def generate_pawn_string(
    player_name: str,
    class_key: str,
    spec_key: str,
    spec_zh: str,
    scale_factors: dict[str, float],
    wow_version: str = "12.1.7",
) -> str:
    cls_info = WOW_CLASSES.get(class_key, {})
    pawn_cls = cls_info.get("pawn_class", class_key.title() if class_key else "Unknown")
    pawn_spec = "".join(w.capitalize() for w in spec_key.split("_")) if spec_key else "Unknown"

    pairs = []
    for key, val in scale_factors.items():
        pawn_key = PAWN_STAT_MAP.get(key)
        if pawn_key and isinstance(val, (int, float)):
            pairs.append(f"{pawn_key}={val:.2f}")

    label = f"{player_name} - {spec_zh or pawn_spec} ({wow_version})"
    stats_joined = ", ".join(pairs)
    return f'( Pawn: v1: "{label}": Class={pawn_cls}, Spec={pawn_spec}, {stats_joined} )'


def extract_results_from_json2(
    json2_data: dict[str, Any],
    mode: str,
    parsed_profile: dict[str, Any],
    profileset_meta: dict[str, dict[str, Any]],
) -> dict[str, Any]:
    sim = json2_data.get("sim", {})
    players = sim.get("players", [])
    if not players:
        raise ValueError("SimC 输出中未找到角色模拟数据。")

    pl = players[0]
    cd = pl.get("collected_data", {})
    dps_data = cd.get("dps", {})
    baseline_dps = float(dps_data.get("mean", 0.0))
    baseline_min = float(dps_data.get("min", 0.0))
    baseline_max = float(dps_data.get("max", 0.0))
    baseline_std = float(dps_data.get("std_dev", 0.0))
    baseline_err = float(dps_data.get("mean_std_dev", 0.0)) * 1.96
    iterations_run = int(dps_data.get("count", 0))

    fight_len = float(cd.get("fight_length", {}).get("mean", 0.0))
    stats_block = sim.get("statistics", {})
    wall_sec = float(stats_block.get("elapsed_time_seconds", 0.0))

    # Ability breakdown (top 12 damage sources)
    abilities: list[dict[str, Any]] = []
    total_ability_dps = 0.0
    for st in pl.get("stats", []):
        if st.get("type") != "damage":
            continue
        p_dps = float(st.get("portion_dps", 0.0))
        if p_dps <= 0:
            continue
        total_ability_dps += p_dps
        abilities.append({
            "name": st.get("spell_name") or st.get("name", "Unknown"),
            "dps": round(p_dps, 1),
            "portion_pct": round(float(st.get("portion_amount", 0.0)) * 100.0, 2),
            "num_executes": round(float(st.get("num_executes", {}).get("mean", 0.0)), 1),
            "crit_pct": round(float(st.get("total_intervals", {}).get("mean", 0.0)), 1),
        })
    abilities.sort(key=lambda x: x["dps"], reverse=True)
    abilities = abilities[:12]

    # Profilesets ranking (Top Gear & Compare)
    rankings: list[dict[str, Any]] = []
    winner_summary: dict[str, Any] | None = None
    ps_results = sim.get("profilesets", {}).get("results", [])
    if ps_results:
        base_om_raw = parsed_profile.get("character", {}).get("omnium_talents", "")
        has_any_omnium = any(bool(m.get("omnium_info")) for m in profileset_meta.values())
        base_meta: dict[str, Any] = {}
        if has_any_omnium and base_om_raw:
            base_meta["omnium_info"] = describe_omnium_talents(base_om_raw)

        rankings.append({
            "name": "当前已装备 (基线 Baseline)",
            "is_baseline": True,
            "mean": round(baseline_dps, 1),
            "min": round(baseline_min, 1),
            "max": round(baseline_max, 1),
            "mean_error": round(baseline_err, 1),
            "delta_dps": 0.0,
            "delta_pct": 0.0,
            "iterations": iterations_run,
            "meta": base_meta,
        })
        for ps in ps_results:
            mean_val = float(ps.get("mean", 0.0))
            delta = mean_val - baseline_dps
            delta_pct = (delta / baseline_dps * 100.0) if baseline_dps > 0 else 0.0
            ps_name = ps.get("name", "Unknown")
            rankings.append({
                "name": ps_name,
                "is_baseline": False,
                "mean": round(mean_val, 1),
                "min": round(float(ps.get("min", 0.0)), 1),
                "max": round(float(ps.get("max", 0.0)), 1),
                "mean_error": round(float(ps.get("mean_error", 0.0)), 1),
                "delta_dps": round(delta, 1),
                "delta_pct": round(delta_pct, 2),
                "iterations": int(ps.get("iterations", 0)),
                "meta": profileset_meta.get(ps_name, {}),
            })
        rankings.sort(key=lambda r: r["mean"], reverse=True)
        top_dps = rankings[0]["mean"] if rankings else round(baseline_dps, 1)
        for rank_i, row in enumerate(rankings, start=1):
            row["rank"] = rank_i
            gap = row["mean"] - top_dps
            gap_pct = (gap / top_dps * 100.0) if top_dps > 0 else 0.0
            row["gap_to_best_dps"] = round(gap, 1)
            row["gap_to_best_pct"] = round(gap_pct, 2)

        top_row = rankings[0]
        top_meta = top_row.get("meta") or {}
        sub_parts: list[str] = []
        if top_meta.get("omnium_info"):
            sub_parts.append(top_meta["omnium_info"].get("summary_zh", ""))
        elif top_meta.get("diff_items"):
            sub_parts.append(" + ".join(d["name"] for d in top_meta["diff_items"]))
        elif top_meta.get("readable_tags"):
            sub_parts.append(" · ".join(top_meta["readable_tags"]))

        winner_summary = {
            "category": "omnium" if has_any_omnium else mode,
            "title": top_row["name"],
            "subtitle": " | ".join(p for p in sub_parts if p),
            "dps": top_row["mean"],
            "delta_dps": top_row["delta_dps"],
            "delta_pct": top_row["delta_pct"],
            "is_baseline": bool(top_row["is_baseline"]),
            "omnium_info": top_meta.get("omnium_info"),
        }

    # Stat weights & Pawn string
    stat_weights_list: list[dict[str, Any]] = []
    pawn_string = ""
    raw_sf = pl.get("scale_factors") or {}
    if raw_sf:
        max_val = max((abs(float(v)) for v in raw_sf.values()), default=1.0) or 1.0
        for stat_key, val in raw_sf.items():
            fval = float(val)
            stat_weights_list.append({
                "key": stat_key,
                "label": STAT_ZH_LABELS.get(stat_key, stat_key),
                "dps_per_point": round(fval, 2),
                "normalized": round(fval / max_val, 3),
            })
        stat_weights_list.sort(key=lambda s: s["dps_per_point"], reverse=True)

        char = parsed_profile.get("character", {})
        live_dbc = sim.get("options", {}).get("dbc", {}).get("Live", {})
        wow_ver = live_dbc.get("wow_version", "12.1.7")
        short_ver = ".".join(wow_ver.split(".")[:3]) if wow_ver else "12.1.7"
        pawn_string = generate_pawn_string(
            player_name=char.get("name") or pl.get("name", "Player"),
            class_key=char.get("class", ""),
            spec_key=char.get("spec", ""),
            spec_zh=char.get("spec_zh", ""),
            scale_factors={k: float(v) for k, v in raw_sf.items()},
            wow_version=short_ver,
        )

    live_dbc = sim.get("options", {}).get("dbc", {}).get("Live", {})
    return {
        "baseline": {
            "dps": round(baseline_dps, 1),
            "min": round(baseline_min, 1),
            "max": round(baseline_max, 1),
            "std_dev": round(baseline_std, 1),
            "error": round(baseline_err, 1),
            "iterations": iterations_run,
            "fight_length": round(fight_len, 1),
            "wall_seconds": round(wall_sec, 2),
        },
        "best_dps": rankings[0]["mean"] if rankings else round(baseline_dps, 1),
        "winner_summary": winner_summary,
        "rankings": rankings,
        "stat_weights": stat_weights_list,
        "pawn_string": pawn_string,
        "abilities": abilities,
        "engine_meta": {
            "simc_version": json2_data.get("version", ""),
            "git_revision": json2_data.get("git_revision", ""),
            "wow_version": live_dbc.get("wow_version", ""),
            "hotfix_date": live_dbc.get("hotfix_date", ""),
        },
    }
