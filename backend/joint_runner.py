from __future__ import annotations

import asyncio
import itertools
import json
import re
import time
from pathlib import Path
from typing import Any, Callable

from .config import (
    MAX_JOINT_COMBINATIONS,
    SIMC_PHASE_TIMEOUT_SECONDS,
    SMART_SCREEN_BATCH_SIZE,
    SMART_SCREEN_MID_THRESHOLD,
    SMART_SCREEN_MID_TOP_K,
    SMART_SCREEN_THRESHOLD,
    SMART_SCREEN_TOP_K,
    WARN_TOP_GEAR_COMBINATIONS,
    get_subprocess_kwargs,
)
from .gamedata import (
    ENCHANTS_12_1_7,
    ENCHANTS_BY_ID,
    GEMS_BY_ID,
    describe_omnium_talents,
    get_consumable_label,
    get_consumable_short_label,
    sanitize_omnium_string,
    validate_consumable,
)
from .stat_optimizer import SECONDARY_STATS, STAT_META

PROGRESS_STAGE_RE = re.compile(r"^(.*?):\s*(\d+)/(\d+)\s*\[.*?\]\s*(\d+)/(\d+)")
PROGRESS_ERR_RE = re.compile(r"^(.*?):\s*(\d+)/(\d+)\s*\[.*?\]\s*([\d.]+)%")
PROGRESS_SIMPLE_RE = re.compile(r"^(Generating\s+[^:]+):\s*(\d+)/(\d+)")

SOCKET_SCAN_ORDER = [
    "neck", "finger1", "finger2", "wrist", "waist", "head",
    "shoulder", "back", "chest", "hands", "legs", "feet",
    "trinket1", "trinket2", "main_hand", "off_hand",
]

UNIQUE_GEM_IDS = {gid for gid, g in GEMS_BY_ID.items() if g.get("unique")}


def _safe_label(name: str, fallback: str) -> str:
    cleaned = re.sub(r'["\r\n\t\\]+', " ", name or "").strip()
    cleaned = re.sub(r"\s+", " ", cleaned)
    return cleaned[:96] if cleaned else fallback


def _short_omnium_name(desc: dict[str, Any], raw_name: str = "") -> str:
    stat_r = desc.get("stat_rune")
    core_r = desc.get("core_rune")
    cap_r = desc.get("capstone_rune")
    if raw_name:
        return _safe_label(raw_name, "自定义万奥")
    if stat_r:
        return stat_r["name_zh"]
    parts = []
    if core_r:
        parts.append(core_r["name_zh"].replace("符文", ""))
    if cap_r:
        parts.append(cap_r["name_zh"].replace("符文", ""))
    return " + ".join(parts) if parts else "万奥配置"


def _extract_payload_gem_ids(payload: str) -> list[int]:
    m = re.search(r"(?:^|,)gem_id=([\d/]+)", payload)
    if not m:
        return []
    return [int(x) for x in m.group(1).split("/") if x.isdigit()]


def _rewrite_item_payload(
    payload: str,
    *,
    new_enchant_id: int | None = None,
    new_gem_ids: list[int] | None = None,
) -> str:
    """
    Safely rewrite `enchant_id=` and/or `gem_id=` on a SimC item payload string
    while preserving all other attributes (id, bonus_id, crafted_stats, etc.).
    """
    if not payload:
        return payload
    leading_comma = payload.startswith(",")
    raw_parts = payload[1:].split(",") if leading_comma else payload.split(",")
    parts = [p for p in raw_parts if p != ""]

    if new_enchant_id is not None:
        replaced = False
        new_parts = []
        for p in parts:
            if p.startswith("enchant_id=") or p.startswith("enchant="):
                if not replaced:
                    new_parts.append(f"enchant_id={int(new_enchant_id)}")
                    replaced = True
            else:
                new_parts.append(p)
        if not replaced:
            new_parts.append(f"enchant_id={int(new_enchant_id)}")
        parts = new_parts

    if new_gem_ids is not None:
        gem_str = "/".join(str(int(g)) for g in new_gem_ids)
        replaced = False
        new_parts = []
        for p in parts:
            if p.startswith("gem_id="):
                if not replaced:
                    new_parts.append(f"gem_id={gem_str}")
                    replaced = True
            else:
                new_parts.append(p)
        if not replaced and gem_str:
            new_parts.append(f"gem_id={gem_str}")
        parts = new_parts

    return ("," if leading_comma else "") + ",".join(parts)


def count_profile_sockets(parsed: dict[str, Any] | None) -> dict[str, Any]:
    """
    Inspect the character's currently equipped items to count total gem sockets
    and detect any currently socketed unique gem.
    """
    if not parsed:
        return {"total_sockets": 0, "socketed_slots": [], "current_unique_gem": None}
    total = 0
    slots_info: list[dict[str, Any]] = []
    cur_unique: int | None = None
    eq_map = {it["slot"]: it for it in parsed.get("equipped", [])}
    for slot in SOCKET_SCAN_ORDER:
        it = eq_map.get(slot)
        if not it:
            continue
        gids = _extract_payload_gem_ids(it.get("payload", ""))
        if gids:
            total += len(gids)
            slots_info.append({"slot": slot, "slot_label": it.get("slot_label", slot), "count": len(gids), "gem_ids": gids})
            for g in gids:
                if g in UNIQUE_GEM_IDS and cur_unique is None:
                    cur_unique = g
    return {
        "total_sockets": total,
        "socketed_slots": slots_info,
        "current_unique_gem": cur_unique,
    }


def _normalize_gem_plans(gems_cfg: dict[str, Any] | None) -> list[dict[str, Any]]:
    """
    Build valid Gem comparison plans from:
      {"keep_current": bool, "unique_gems": [int], "fill_gems": [int]}
    Strictly enforces at most 1 Unique-Equipped diamond per plan.
    """
    if not gems_cfg or not isinstance(gems_cfg, dict):
        return []
    keep_current = bool(gems_cfg.get("keep_current", False))
    unique_ids: list[int] = []
    for raw_g in gems_cfg.get("unique_gems") or []:
        try:
            gid = int(raw_g)
        except (TypeError, ValueError):
            continue
        if gid == 0 and 0 not in unique_ids:
            unique_ids.append(0)  # explicit "不插独特钻石"
        elif gid in GEMS_BY_ID and GEMS_BY_ID[gid].get("unique") and gid not in unique_ids:
            unique_ids.append(gid)

    fill_ids: list[int] = []
    for raw_g in gems_cfg.get("fill_gems") or []:
        try:
            gid = int(raw_g)
        except (TypeError, ValueError):
            continue
        if gid in GEMS_BY_ID and not GEMS_BY_ID[gid].get("unique") and gid not in fill_ids:
            fill_ids.append(gid)

    if not unique_ids and not fill_ids:
        return []

    plans: list[dict[str, Any]] = []
    if keep_current:
        plans.append({
            "key": "keep",
            "is_keep": True,
            "unique_gem": None,
            "fill_gem": None,
            "label": "保持原宝石",
            "short": "保持原宝石",
            "stat_bias": {},
        })

    ax_u = unique_ids if unique_ids else [None]
    ax_f = fill_ids if fill_ids else [None]
    for u, f in itertools.product(ax_u, ax_f):
        if u is None and f is None:
            continue
        parts_lbl: list[str] = []
        parts_short: list[str] = []
        bias: dict[str, int] = {}
        if u == 0:
            parts_lbl.append("无独特钻")
            parts_short.append("无独特钻")
        elif u is not None:
            ug = GEMS_BY_ID[u]
            parts_lbl.append(ug["label_zh"].split(" (")[0])
            parts_short.append(ug["short_zh"])
        if f is not None:
            fg = GEMS_BY_ID[f]
            parts_lbl.append(f"填充 {fg['label_zh']}")
            parts_short.append(f"填{fg['short_zh']}")
            for sk, sv in (fg.get("stats") or {}).items():
                if sk in SECONDARY_STATS:
                    bias[sk] = bias.get(sk, 0) + int(sv) * 3
        plans.append({
            "key": f"u{u or 0}_f{f or 0}",
            "is_keep": False,
            "unique_gem": u,
            "fill_gem": f,
            "label": " + ".join(parts_lbl),
            "short": " + ".join(parts_short),
            "stat_bias": bias,
        })
    return plans


def _normalize_enchant_axes(enchants_cfg: dict[str, Any] | None) -> list[dict[str, Any]]:
    """
    Build per-slot Enchant axes from:
      {"main_hand": [8689, 8039], "finger": [7967, 7997], ...}
    Where `0` inside a slot's list explicitly means "保持原附魔".
    """
    if not enchants_cfg or not isinstance(enchants_cfg, dict):
        return []
    axes: list[dict[str, Any]] = []
    for slot_grp, meta in ENCHANTS_12_1_7.items():
        raw_list = enchants_cfg.get(slot_grp)
        if not raw_list or not isinstance(raw_list, list):
            continue
        valid_entries: list[dict[str, Any]] = []
        seen_ids: set[int] = set()
        for raw_id in raw_list:
            try:
                eid = int(raw_id)
            except (TypeError, ValueError):
                continue
            if eid in seen_ids:
                continue
            if eid == 0:
                seen_ids.add(0)
                valid_entries.append({
                    "enchant_id": 0,
                    "is_keep": True,
                    "slot_group": slot_grp,
                    "slot_zh": meta["slot_zh"],
                    "target_slots": meta["target_slots"],
                    "label_zh": f"保持原{meta['slot_zh'].split(' ')[0]}",
                    "short_zh": f"原{meta['slot_zh'][:2]}附魔",
                })
            elif eid in ENCHANTS_BY_ID and ENCHANTS_BY_ID[eid]["slot_group"] == slot_grp:
                seen_ids.add(eid)
                ent = ENCHANTS_BY_ID[eid]
                valid_entries.append({
                    **ent,
                    "is_keep": False,
                })
        if valid_entries:
            axes.append({
                "slot_group": slot_grp,
                "slot_zh": meta["slot_zh"],
                "target_slots": meta["target_slots"],
                "choices": valid_entries,
            })
    return axes


def apply_enchants_and_gems_to_slots(
    *,
    equipped_payloads: dict[str, str],
    gear_overrides: list[tuple[str, str]],
    enchant_choices: list[dict[str, Any]],
    gem_plan: dict[str, Any] | None,
) -> list[tuple[str, str]]:
    """
    Combine Gear Swaps + Enchant Overrides + Gem Plan on a per-slot basis so
    every modified slot produces ONE clean, conflict-free SimC slot override.
    """
    slot_payloads = dict(equipped_payloads)
    modified_slots: set[str] = set()

    # 1. Apply gear swaps
    for slot, payload in gear_overrides:
        slot_payloads[slot] = payload
        modified_slots.add(slot)

    # 2. Apply enchants
    for ench in enchant_choices:
        if ench.get("is_keep"):
            continue
        eid = int(ench["enchant_id"])
        for tslot in ench["target_slots"]:
            cur_p = slot_payloads.get(tslot, "")
            if cur_p:
                slot_payloads[tslot] = _rewrite_item_payload(cur_p, new_enchant_id=eid)
                modified_slots.add(tslot)

    # 3. Apply gem plan across all currently socketed items (respecting unique limit = 1)
    if gem_plan and not gem_plan.get("is_keep"):
        u_gem = gem_plan.get("unique_gem")  # None (keep existing unique), 0 (no unique), or int gem_id
        f_gem = gem_plan.get("fill_gem")    # None (keep existing regular) or int gem_id

        # Find all socketed slots in deterministic order
        socket_entries: list[tuple[str, list[int]]] = []
        existing_unique_loc: tuple[int, int] | None = None
        for slot in SOCKET_SCAN_ORDER:
            p = slot_payloads.get(slot, "")
            if not p:
                continue
            gids = _extract_payload_gem_ids(p)
            if gids:
                idx_slot = len(socket_entries)
                for pos, g in enumerate(gids):
                    if g in UNIQUE_GEM_IDS and existing_unique_loc is None:
                        existing_unique_loc = (idx_slot, pos)
                socket_entries.append((slot, gids))

        if socket_entries:
            # Determine where unique gem (if any) will sit
            unique_placed = False
            target_unique_loc = existing_unique_loc if existing_unique_loc is not None else (0, 0)

            for s_idx, (slot, orig_gids) in enumerate(socket_entries):
                new_gids: list[int] = []
                for pos, og in enumerate(orig_gids):
                    if u_gem is not None and u_gem > 0 and not unique_placed and (s_idx, pos) == target_unique_loc:
                        new_gids.append(int(u_gem))
                        unique_placed = True
                    elif u_gem == 0:
                        # Explicitly remove unique gem; replace with fill_gem if provided
                        if f_gem is not None:
                            new_gids.append(int(f_gem))
                        elif og in UNIQUE_GEM_IDS:
                            # Fallback to neutral Crit/Mastery R2 if removing unique without fill_gem
                            new_gids.append(240908)
                        else:
                            new_gids.append(og)
                    elif u_gem is None and og in UNIQUE_GEM_IDS and not unique_placed:
                        # User only picked fill gems: preserve existing unique diamond!
                        new_gids.append(og)
                        unique_placed = True
                    else:
                        if f_gem is not None:
                            new_gids.append(int(f_gem))
                        else:
                            # Keep original gem (unless it was a duplicate unique)
                            new_gids.append(240908 if (og in UNIQUE_GEM_IDS and unique_placed) else og)

                if new_gids != orig_gids:
                    slot_payloads[slot] = _rewrite_item_payload(slot_payloads[slot], new_gem_ids=new_gids)
                    modified_slots.add(slot)

    return [(slot, slot_payloads[slot]) for slot in sorted(modified_slots)]


def normalize_joint_dimensions(
    *,
    flasks: list[str] | None = None,
    foods: list[str] | None = None,
    potions: list[str] | None = None,
    omnium_sets: list[dict[str, str]] | None = None,
    gems: dict[str, Any] | None = None,
    enchants: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """
    Validate and normalize ALL multi-selected dimensions:
      Omnium Tome, Flasks, Foods, Combat Potions, Gems, and Enchants (per slot).
    Explicit `disabled` ("无合剂" / "无食物" / "无战斗药水") IS preserved.
    """
    valid_flasks: list[str] = []
    for fv in flasks or []:
        v = validate_consumable("flask", fv)
        if v != "auto" and v not in valid_flasks:
            valid_flasks.append(v)

    valid_foods: list[str] = []
    for fdv in foods or []:
        v = validate_consumable("food", fdv)
        if v != "auto" and v not in valid_foods:
            valid_foods.append(v)

    valid_potions: list[str] = []
    for pv in potions or []:
        v = validate_consumable("potion", pv)
        if v != "auto" and v not in valid_potions:
            valid_potions.append(v)

    valid_omnium: list[dict[str, Any]] = []
    seen_om: set[str] = set()
    for om in omnium_sets or []:
        canon = sanitize_omnium_string(om.get("omnium_talents", ""))
        if canon and canon not in seen_om:
            seen_om.add(canon)
            desc = describe_omnium_talents(canon)
            nm = _short_omnium_name(desc, om.get("name", ""))
            valid_omnium.append({
                "name": nm,
                "omnium_talents": canon,
                "desc": desc,
            })

    gem_plans = _normalize_gem_plans(gems)
    enchant_axes = _normalize_enchant_axes(enchants)

    enchant_combo_count = 1
    for ax in enchant_axes:
        enchant_combo_count *= len(ax["choices"])
    if not enchant_axes:
        enchant_combo_count = 0

    has_any = bool(
        valid_flasks or valid_foods or valid_potions or valid_omnium or gem_plans or enchant_axes
    )
    dim_total = (
        max(1, len(valid_omnium))
        * max(1, len(valid_flasks))
        * max(1, len(valid_foods))
        * max(1, len(valid_potions))
        * max(1, len(gem_plans))
        * max(1, enchant_combo_count)
        if has_any
        else 0
    )

    f_parts: list[str] = []
    if enchant_axes:
        f_parts.append(f"{enchant_combo_count} 附魔")
    if gem_plans:
        f_parts.append(f"{len(gem_plans)} 宝石")
    if valid_omnium:
        f_parts.append(f"{len(valid_omnium)} 万奥")
    if valid_flasks:
        f_parts.append(f"{len(valid_flasks)} 合剂")
    if valid_foods:
        f_parts.append(f"{len(valid_foods)} 食物")
    if valid_potions:
        f_parts.append(f"{len(valid_potions)} 药水")

    return {
        "has_any": has_any,
        "flasks": valid_flasks,
        "foods": valid_foods,
        "potions": valid_potions,
        "omnium": valid_omnium,
        "gem_plans": gem_plans,
        "enchant_axes": enchant_axes,
        "enchant_combo_count": enchant_combo_count,
        "total": dim_total,
        "formula": f"{' × '.join(f_parts)} = {dim_total} 组" if has_any else "仅当前单项配置",
        "dimensions_meta": {
            "omnium": [
                {
                    "name": o["name"],
                    "omnium_talents": o["omnium_talents"],
                    "summary_zh": o["desc"]["summary_zh"],
                }
                for o in valid_omnium
            ],
            "flasks": [
                {
                    "value": v,
                    "label": get_consumable_label("flask", v),
                    "short": get_consumable_short_label("flask", v),
                }
                for v in valid_flasks
            ],
            "foods": [
                {
                    "value": v,
                    "label": get_consumable_label("food", v),
                    "short": get_consumable_short_label("food", v),
                }
                for v in valid_foods
            ],
            "potions": [
                {
                    "value": v,
                    "label": get_consumable_label("potion", v),
                    "short": get_consumable_short_label("potion", v),
                }
                for v in valid_potions
            ],
            "gems": [
                {"key": g["key"], "label": g["label"], "short": g["short"]}
                for g in gem_plans
            ],
            "enchants": [
                {
                    "slot_group": ax["slot_group"],
                    "slot_zh": ax["slot_zh"],
                    "choices": [
                        {"enchant_id": c["enchant_id"], "label": c["label_zh"], "short": c["short_zh"]}
                        for c in ax["choices"]
                    ],
                }
                for ax in enchant_axes
            ],
        },
    }


def compute_gear_loadouts(
    parsed: dict[str, Any],
    selected_uids: list[str] | None = None,
    include_empty_offhand: bool = False,
) -> list[dict[str, Any]]:
    """
    Compute deduplicated gear loadouts from equipped gear + selected bag items.
    Always returns at least 1 loadout (baseline "保持当前装备").
    """
    equipped_by_slot: dict[str, dict[str, Any]] = {
        item["slot"]: item for item in parsed.get("equipped", [])
    }
    bag_by_uid: dict[str, dict[str, Any]] = {
        item["uid"]: item for item in parsed.get("bag_items", [])
    }

    selected_by_group: dict[str, list[dict[str, Any]]] = {}
    for uid in selected_uids or []:
        item = bag_by_uid.get(uid)
        if item:
            selected_by_group.setdefault(item["group"], []).append(item)

    axes: list[list[dict[str, Any]]] = []

    # 1. Paired slots: trinket1/trinket2, finger1/finger2
    for grp, s1, s2 in (("trinket", "trinket1", "trinket2"), ("finger", "finger1", "finger2")):
        sel_bags = selected_by_group.get(grp, [])
        if not sel_bags:
            continue

        eq1 = equipped_by_slot.get(s1)
        eq2 = equipped_by_slot.get(s2)
        baseline_pool = [x for x in (eq1, eq2) if x is not None]
        allow_same_id = bool(
            eq1 and eq2 and eq1.get("item_id") and eq1.get("item_id") == eq2.get("item_id")
        )

        pool = baseline_pool + sel_bags
        choices: list[dict[str, Any]] = []
        seen_signatures: set[tuple[str, str]] = set()

        for a, b in itertools.combinations(pool, 2):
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

            overrides: list[tuple[str, str]] = []
            diff_items: list[dict[str, Any]] = []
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

    # 2. Single slots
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
                    "is_new": True,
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
                    "is_new": True,
                }],
            })

        if choices:
            axes.append(choices)

    if not axes:
        return [{
            "is_baseline": True,
            "label": "保持当前装备",
            "overrides": [],
            "diff_items": [],
        }]

    raw_total = 1
    for ax in axes:
        raw_total *= len(ax)
    if raw_total > MAX_JOINT_COMBINATIONS:
        return [{"_placeholder": True, "_raw_total": raw_total}]

    loadouts: list[dict[str, Any]] = []
    for product in itertools.product(*axes):
        is_base = all(ch["is_baseline"] for ch in product)
        overrides = []
        diff_items = []
        for ch in product:
            overrides.extend(ch["overrides"])
            diff_items.extend(ch["diff_items"])
        if is_base:
            label = "保持当前装备"
        else:
            parts = [
                f"{d['name']}({d['ilvl']})" if d.get("ilvl") else d["name"]
                for d in diff_items
            ]
            label = _safe_label(" + ".join(parts), "替换配装")
        loadouts.append({
            "is_baseline": is_base,
            "label": label,
            "overrides": overrides,
            "diff_items": diff_items,
        })

    counts: dict[str, int] = {}
    for lo in loadouts:
        counts[lo["label"]] = counts.get(lo["label"], 0) + 1
    seen: dict[str, int] = {}
    for lo in loadouts:
        nm = lo["label"]
        if counts[nm] > 1:
            seen[nm] = seen.get(nm, 0) + 1
            lo["label"] = f"{nm} #{seen[nm]}"

    return loadouts


def compute_unified_joint_combinations(
    *,
    parsed: dict[str, Any],
    selected_uids: list[str] | None = None,
    include_empty_offhand: bool = False,
    flasks: list[str] | None = None,
    foods: list[str] | None = None,
    potions: list[str] | None = None,
    omnium_sets: list[dict[str, str]] | None = None,
    gems: dict[str, Any] | None = None,
    enchants: dict[str, Any] | None = None,
    include_gear_in_formula: bool = True,
) -> dict[str, Any]:
    """
    Build the full Cartesian product of:
      Gear Loadouts × Enchants × Gems × Omnium Tome × Flasks × Foods × Combat Potions
    Supports up to MAX_JOINT_COMBINATIONS (2000), automatically enabling sharded
    Multi-Stage Smart Screening when total > SMART_SCREEN_THRESHOLD (96).
    """
    gear_loadouts = (
        compute_gear_loadouts(parsed, selected_uids, include_empty_offhand)
        if include_gear_in_formula
        else [{
            "is_baseline": True,
            "label": "保持当前装备",
            "overrides": [],
            "diff_items": [],
        }]
    )
    dims = normalize_joint_dimensions(
        flasks=flasks,
        foods=foods,
        potions=potions,
        omnium_sets=omnium_sets,
        gems=gems,
        enchants=enchants,
    )

    if len(gear_loadouts) == 1 and gear_loadouts[0].get("_placeholder"):
        gear_count = int(gear_loadouts[0]["_raw_total"])
    else:
        gear_count = len(gear_loadouts)
    has_gear_swaps = gear_count > 1
    ench_count = dims["enchant_combo_count"]
    gem_count = len(dims["gem_plans"])
    om_count = len(dims["omnium"])
    fl_count = len(dims["flasks"])
    fd_count = len(dims["foods"])
    pot_count = len(dims["potions"])

    if not has_gear_swaps and not dims["has_any"]:
        return {
            "gear_count": 1,
            "enchant_count": 0,
            "gem_count": 0,
            "omnium_count": 0,
            "flask_count": 0,
            "food_count": 0,
            "potion_count": 0,
            "total_combinations": 1 if include_gear_in_formula else 0,
            "profilesets_count": 0,
            "formula": "保持当前配置 (1 组)" if include_gear_in_formula else "仅当前单项配置",
            "will_two_stage": False,
            "will_three_stage": False,
            "screening_stages": 1,
            "exceeds_limit": False,
            "warn_limit": WARN_TOP_GEAR_COMBINATIONS,
            "smart_threshold": SMART_SCREEN_THRESHOLD,
            "smart_mid_threshold": SMART_SCREEN_MID_THRESHOLD,
            "smart_mid_top_k": SMART_SCREEN_MID_TOP_K,
            "smart_top_k": SMART_SCREEN_TOP_K,
            "batch_size": SMART_SCREEN_BATCH_SIZE,
            "max_limit": MAX_JOINT_COMBINATIONS,
            "dimensions": dims["dimensions_meta"],
            "combinations": [],
        }

    total = (
        gear_count
        * max(1, ench_count)
        * max(1, gem_count)
        * max(1, om_count)
        * max(1, fl_count)
        * max(1, fd_count)
        * max(1, pot_count)
    )

    f_parts: list[str] = []
    if include_gear_in_formula and (has_gear_swaps or not dims["has_any"]):
        f_parts.append(f"{gear_count} 套配装")
    if ench_count:
        f_parts.append(f"{ench_count} 附魔")
    if gem_count:
        f_parts.append(f"{gem_count} 宝石")
    if om_count:
        f_parts.append(f"{om_count} 万奥")
    if fl_count:
        f_parts.append(f"{fl_count} 合剂")
    if fd_count:
        f_parts.append(f"{fd_count} 食物")
    if pot_count:
        f_parts.append(f"{pot_count} 药水")
    formula = f"{' × '.join(f_parts)} = {total} 组"

    exceeds = total > MAX_JOINT_COMBINATIONS
    will_two_stage = (not exceeds) and (total > SMART_SCREEN_THRESHOLD)
    will_three_stage = (not exceeds) and (total > SMART_SCREEN_MID_THRESHOLD)
    screening_stages = 3 if will_three_stage else (2 if will_two_stage else 1)

    equipped_payloads: dict[str, str] = {
        it["slot"]: it["payload"] for it in parsed.get("equipped", [])
    }

    combos: list[dict[str, Any]] = []
    if not exceeds:
        ax_ench_tuples = (
            list(itertools.product(*[ax["choices"] for ax in dims["enchant_axes"]]))
            if dims["enchant_axes"]
            else [()]
        )
        ax_gem = dims["gem_plans"] if dims["gem_plans"] else [None]
        ax_om = dims["omnium"] if dims["omnium"] else [None]
        ax_fl = dims["flasks"] if dims["flasks"] else [None]
        ax_fd = dims["foods"] if dims["foods"] else [None]
        ax_pot = dims["potions"] if dims["potions"] else [None]

        for idx, (gear, ench_tuple, gp, om, fl, fd, pot) in enumerate(
            itertools.product(gear_loadouts, ax_ench_tuples, ax_gem, ax_om, ax_fl, ax_fd, ax_pot),
            start=1,
        ):
            cid = f"JS_{idx:04d}"
            ench_list = list(ench_tuple)
            slot_overrides = apply_enchants_and_gems_to_slots(
                equipped_payloads=equipped_payloads,
                gear_overrides=gear["overrides"],
                enchant_choices=ench_list,
                gem_plan=gp,
            )

            overrides: list[tuple[str, str]] = list(slot_overrides)
            name_parts: list[str] = []

            if include_gear_in_formula and has_gear_swaps:
                name_parts.append(gear["label"])

            enchant_label = None
            enchant_short = None
            if ench_list:
                enchant_label = " / ".join(e["label_zh"] for e in ench_list)
                enchant_short = " / ".join(e["short_zh"] for e in ench_list)
                name_parts.append(enchant_short)

            gem_label = None
            gem_short = None
            if gp is not None:
                gem_label = gp["label"]
                gem_short = gp["short"]
                name_parts.append(gem_short)

            if om is not None:
                overrides.append(("omnium_talents", om["omnium_talents"]))
                name_parts.append(om["name"])
            if fl is not None:
                overrides.append(("flask", fl))
                name_parts.append(get_consumable_short_label("flask", fl))
            if fd is not None:
                overrides.append(("food", fd))
                name_parts.append(get_consumable_short_label("food", fd))
            if pot is not None:
                overrides.append(("potion", pot))
                name_parts.append(get_consumable_short_label("potion", pot))

            is_pure_baseline = (
                bool(gear["is_baseline"])
                and len(overrides) == 0
                and not ench_list
                and gp is None
            )

            combos.append({
                "id": cid,
                "name": " + ".join(name_parts) if name_parts else "保持当前配置",
                "is_pure_baseline": is_pure_baseline,
                "gear_is_baseline": bool(gear["is_baseline"]),
                "gear_label": gear["label"],
                "gear_diff_items": gear["diff_items"],
                "enchant_label": enchant_label,
                "enchant_short": enchant_short,
                "enchant_overridden": bool(ench_list),
                "gem_label": gem_label,
                "gem_short": gem_short,
                "gem_overridden": gp is not None,
                "omnium_name": om["name"] if om is not None else None,
                "omnium_talents": om["omnium_talents"] if om is not None else None,
                "omnium_desc": om["desc"] if om is not None else None,
                "flask": fl,
                "flask_label": get_consumable_label("flask", fl) if fl is not None else None,
                "flask_short": get_consumable_short_label("flask", fl) if fl is not None else None,
                "food": fd,
                "food_label": get_consumable_label("food", fd) if fd is not None else None,
                "food_short": get_consumable_short_label("food", fd) if fd is not None else None,
                "potion": pot,
                "potion_label": get_consumable_label("potion", pot) if pot is not None else None,
                "potion_short": get_consumable_short_label("potion", pot) if pot is not None else None,
                "overrides": overrides,
            })

    profilesets_count = sum(1 for c in combos if not c["is_pure_baseline"])
    return {
        "gear_count": gear_count,
        "enchant_count": ench_count,
        "gem_count": gem_count,
        "omnium_count": om_count,
        "flask_count": fl_count,
        "food_count": fd_count,
        "potion_count": pot_count,
        "has_gear_swaps": has_gear_swaps,
        "has_joint_dims": dims["has_any"],
        "total_combinations": total,
        "profilesets_count": profilesets_count,
        "formula": formula,
        "will_two_stage": will_two_stage,
        "will_three_stage": will_three_stage,
        "screening_stages": screening_stages,
        "exceeds_limit": exceeds,
        "warn_limit": WARN_TOP_GEAR_COMBINATIONS,
        "smart_threshold": SMART_SCREEN_THRESHOLD,
        "smart_mid_threshold": SMART_SCREEN_MID_THRESHOLD,
        "smart_mid_top_k": SMART_SCREEN_MID_TOP_K,
        "smart_top_k": SMART_SCREEN_TOP_K,
        "batch_size": SMART_SCREEN_BATCH_SIZE,
        "max_limit": MAX_JOINT_COMBINATIONS,
        "dimensions": dims["dimensions_meta"],
        "combinations": combos,
    }


def _strip_sim_control_lines(simc_text: str) -> str:
    out = []
    for line in simc_text.splitlines():
        s = line.strip().lower()
        if (
            s.startswith("profileset.")
            or s.startswith("profileset_metric=")
            or s.startswith("iterations=")
            or s.startswith("target_error=")
        ):
            continue
        out.append(line)
    return "\n".join(out)


def _strip_probe_control_lines(simc_text: str) -> str:
    out = []
    for line in simc_text.splitlines():
        s = line.strip().lower()
        if (
            s.startswith("profileset.")
            or s.startswith("profileset_metric=")
            or s.startswith("iterations=")
            or s.startswith("target_error=")
            or s.startswith("threads=")
            or s.startswith("max_time=")
        ):
            continue
        out.append(line)
    return "\n".join(out)


def _extract_player_buffed_stats(pl: dict[str, Any]) -> dict[str, Any]:
    bs = pl.get("collected_data", {}).get("buffed_stats", {})
    st = bs.get("stats", {})
    attr = bs.get("attribute", {})

    ratings: dict[str, int] = {}
    pcts: dict[str, float] = {}
    for s in SECONDARY_STATS:
        meta = STAT_META[s]
        ratings[s] = int(round(float(st.get(meta["rating_key"], 0.0) or 0.0)))
        pcts[s] = round(float(st.get(meta["pct_key"], 0.0) or 0.0) * 100.0, 2)

    primary = {
        "intellect": int(round(float(attr.get("intellect", 0.0) or 0.0))),
        "agility": int(round(float(attr.get("agility", 0.0) or 0.0))),
        "strength": int(round(float(attr.get("strength", 0.0) or 0.0))),
        "stamina": int(round(float(attr.get("stamina", 0.0) or 0.0))),
    }
    main_primary_key = max(("intellect", "agility", "strength"), key=lambda k: primary[k])
    main_primary_zh = {"intellect": "智力", "agility": "敏捷", "strength": "力量"}[main_primary_key]

    return {
        "ratings": ratings,
        "pcts": pcts,
        "total_secondary_rating": sum(ratings.values()),
        "primary": primary,
        "main_primary": {
            "key": main_primary_key,
            "zh": main_primary_zh,
            "value": primary[main_primary_key],
        },
        "active_consumables": {
            "flask": pl.get("flask") or "",
            "potion": pl.get("potion") or "",
            "food": pl.get("food") or "",
            "augmentation": pl.get("augmentation") or "",
            "temporary_enchant": pl.get("temporary_enchant") or "",
        },
    }


async def probe_joint_buffed_stats(
    *,
    simc_bin: str,
    base_simc_input: str,
    player_name: str,
    combinations: list[dict[str, Any]],
    run_dir: Path,
    probe_tag: str = "probe_joint_stats",
) -> tuple[dict[str, Any], dict[str, dict[str, Any]]]:
    clean_base = _strip_probe_control_lines(base_simc_input)
    safe_src_name = player_name.replace('"', "")

    probe_lines = [
        "iterations=1",
        "target_error=0",
        "threads=1",
        "max_time=10",
        clean_base,
    ]
    for combo in combinations:
        if combo.get("is_pure_baseline"):
            continue
        probe_lines.append(f'copy={combo["id"]},"{safe_src_name}"')
        for k, v in combo.get("overrides", []):
            probe_lines.append(f"{k}={v}")

    probe_in = run_dir / f"{probe_tag}.simc"
    probe_json = run_dir / f"{probe_tag}.json"
    probe_in.write_text("\n".join(probe_lines) + "\n", encoding="utf-8")

    proc = await asyncio.create_subprocess_exec(
        simc_bin,
        str(probe_in),
        f"json2={probe_json}",
        cwd=str(run_dir),
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.STDOUT,
        **get_subprocess_kwargs(),
    )
    out_bytes, _ = await proc.communicate()
    if proc.returncode != 0 or not probe_json.is_file():
        out_txt = out_bytes.decode("utf-8", errors="replace")
        err_lines = [l for l in out_txt.splitlines() if "Error" in l or "Unable" in l or "invalid" in l.lower()]
        msg = "\n".join(err_lines[-5:]) if err_lines else f"次属性探测退出码 {proc.returncode}"
        raise RuntimeError(f"组合次属性探测失败：{msg}")

    data = json.loads(probe_json.read_text(encoding="utf-8", errors="replace"))
    players = data.get("sim", {}).get("players", [])
    if not players:
        raise RuntimeError("组合次属性探测未返回角色数据。")

    baseline_stats = _extract_player_buffed_stats(players[0])
    combo_stats: dict[str, dict[str, Any]] = {}
    for pl in players[1:]:
        pname = pl.get("name", "")
        if pname:
            combo_stats[pname] = _extract_player_buffed_stats(pl)

    return baseline_stats, combo_stats


async def _terminate_proc(proc: asyncio.subprocess.Process | None) -> None:
    if proc is None or proc.returncode is not None:
        return
    try:
        proc.terminate()
    except (ProcessLookupError, PermissionError, OSError):
        return
    try:
        await asyncio.wait_for(proc.wait(), timeout=3.0)
    except asyncio.TimeoutError:
        try:
            proc.kill()
        except (ProcessLookupError, PermissionError, OSError):
            pass
        try:
            await proc.wait()
        except Exception:
            pass


async def _run_simc_phase(
    *,
    job: Any,
    simc_bin: str,
    simc_path: Path,
    json_path: Path,
    html_path: Path | None,
    text_path: Path | None,
    run_dir: Path,
    stage_label: str,
    pct_start: float,
    pct_end: float,
    notify_cb: Callable[[str, dict[str, Any]], None],
    raw_log_lines: list[str],
    timeout_sec: float = SIMC_PHASE_TIMEOUT_SECONDS,
) -> dict[str, Any]:
    if job._cancel_requested:
        return {}

    args = [simc_bin, str(simc_path), f"json2={json_path}"]
    if text_path is not None:
        args.append(f"output={text_path}")
    if html_path is not None:
        args.append(f"html={html_path}")

    proc = await asyncio.create_subprocess_exec(
        *args,
        cwd=str(run_dir),
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.STDOUT,
        **get_subprocess_kwargs(),
    )
    job._proc = proc
    buf = ""
    last_emit = 0.0
    deadline = time.monotonic() + timeout_sec

    assert proc.stdout is not None
    try:
        while True:
            if job._cancel_requested:
                await _terminate_proc(proc)
                job._proc = None
                return {}
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                await _terminate_proc(proc)
                job._proc = None
                raise RuntimeError(f"{stage_label} 执行超时（超过 {int(timeout_sec)} 秒）")
            try:
                chunk = await asyncio.wait_for(proc.stdout.read(512), timeout=min(1.0, remaining))
            except asyncio.TimeoutError:
                continue
            if not chunk:
                break
            buf += chunk.decode("utf-8", errors="replace")
            parts = re.split(r"[\r\n]+", buf)
            buf = parts[-1]
            for line in parts[:-1]:
                s = line.strip()
                if not s:
                    continue
                sub_frac = None
                m1 = PROGRESS_STAGE_RE.match(s)
                if m1:
                    sc, st = int(m1.group(2)), max(1, int(m1.group(3)))
                    ic, it = int(m1.group(4)), max(1, int(m1.group(5)))
                    sub_frac = ((sc - 1) + min(1.0, ic / it)) / st
                else:
                    m2 = PROGRESS_ERR_RE.match(s)
                    if m2:
                        sc, st = int(m2.group(2)), max(1, int(m2.group(3)))
                        sub_frac = ((sc - 1) + min(100.0, float(m2.group(4))) / 100.0) / st
                    else:
                        m3 = PROGRESS_SIMPLE_RE.match(s)
                        if m3:
                            sc, st = int(m3.group(2)), max(1, int(m3.group(3)))
                            sub_frac = (sc - 0.5) / st

                is_prog = sub_frac is not None
                if is_prog:
                    mapped = pct_start + (pct_end - pct_start) * max(0.0, min(1.0, sub_frac))
                    job.progress = max(job.progress, min(pct_end, mapped))
                    job.stage = f"{stage_label} · {int(round(sub_frac * 100))}%"
                else:
                    raw_log_lines.append(s)
                    job.logs.append(s)
                    if len(job.logs) > 300:
                        job.logs = job.logs[-300:]

                now = time.time()
                if now - last_emit >= 0.14 or not is_prog:
                    last_emit = now
                    notify_cb(
                        job.run_id,
                        {
                            "type": "progress",
                            "progress": round(job.progress, 1),
                            "stage": job.stage,
                            "log": None if is_prog else s,
                        },
                    )
    finally:
        if job._cancel_requested and proc.returncode is None:
            await _terminate_proc(proc)

    if buf.strip():
        raw_log_lines.append(buf.strip())
        job.logs.append(buf.strip())

    rc = await proc.wait()
    job._proc = None

    if job._cancel_requested:
        return {}

    if rc != 0 or not json_path.is_file():
        err_lines = [l for l in raw_log_lines if "Error" in l or "Unable" in l or "invalid" in l.lower()]
        err_msg = "\n".join(err_lines[-6:]) if err_lines else f"{stage_label} 失败（退出码 {rc}）"
        raise RuntimeError(err_msg)

    return json.loads(json_path.read_text(encoding="utf-8", errors="replace"))


def _build_profileset_block(combos: list[dict[str, Any]]) -> str:
    lines = ["profileset_metric=dps"]
    for c in combos:
        if c.get("is_pure_baseline") or not c.get("overrides"):
            continue
        cid = c["id"]
        for k, v in c.get("overrides", []):
            lines.append(f'profileset."{cid}"+={k}={v}')
    return "\n".join(lines) + "\n"


def _extract_user_iter_header(simc_input: str) -> tuple[str, str]:
    iters_line = "iterations=1000"
    te_line = "target_error=0.5"
    for line in simc_input.splitlines():
        s = line.strip()
        sl = s.lower()
        if sl.startswith("iterations="):
            iters_line = s
        elif sl.startswith("target_error="):
            te_line = s
    return iters_line, te_line


async def run_joint_sim_job(
    *,
    job: Any,
    simc_bin: str,
    run_dir: Path,
    notify_cb: Callable[[str, dict[str, Any]], None],
    persist_cb: Callable[[Any], None],
) -> None:
    """
    Unified One-Stop Joint Simulation runner for:
      - Quick Sim Joint (Enchants × Gems × Omnium × Flask × Food × Combat Potion)
      - Top Gear All-in-One (Gear × Enchants × Gems × Omnium × Flask × Food × Combat Potion)
    Supports 1 ~ 2000 combinations:
      - 1 ~ 96: Single-stage direct precision run
      - 97 ~ 300: Two-stage sharded smart screening (Stage 1 sharded screen -> Stage 2 Top 24 refine)
      - 301 ~ 2000: Three-stage sharded smart screening (Stage 1 sharded rapid screen ->
        Stage 2 Top 72 mid-screen -> Stage 3 Top 24 precision refine)
    """
    t0 = time.time()
    json_path = run_dir / "output.json"
    html_path = run_dir / "report.html"
    text_path = run_dir / "text_report.txt"
    log_path = run_dir / "run.log"
    raw_log_lines: list[str] = []

    meta = job.options.get("joint_sim_meta") or {}
    kind: str = meta.get("kind") or ("top_gear" if job.mode == "top_gear" else "quick_joint")
    combinations: list[dict[str, Any]] = meta.get("combinations") or []
    dimensions: dict[str, Any] = meta.get("dimensions") or {}
    formula: str = meta.get("formula") or f"{len(combinations)} 组"
    has_gear_swaps: bool = bool(meta.get("has_gear_swaps", False))
    total_evaluated = len(combinations)
    ps_combos = [c for c in combinations if not c.get("is_pure_baseline") and c.get("overrides")]
    n_ps = len(ps_combos)
    use_two_stage = n_ps > SMART_SCREEN_THRESHOLD
    use_three_stage = n_ps > SMART_SCREEN_MID_THRESHOLD
    screening_stages = 3 if use_three_stage else (2 if use_two_stage else 1)

    def emit(progress: float, stage: str, log_line: str | None = None) -> None:
        job.progress = max(job.progress, progress)
        job.stage = stage
        if log_line:
            raw_log_lines.append(log_line)
            job.logs.append(log_line)
        notify_cb(
            job.run_id,
            {
                "type": "progress",
                "progress": round(job.progress, 1),
                "stage": job.stage,
                "log": log_line,
            },
        )

    clean_base = _strip_sim_control_lines(job.simc_input)
    user_iters_line, user_te_line = _extract_user_iter_header(job.simc_input)
    final_combos = list(combinations)
    stage1_evaluated = total_evaluated
    stage1_batches = 1
    stage2_mid_count = 0

    if use_two_stage:
        batch_size = SMART_SCREEN_BATCH_SIZE
        batches = [ps_combos[i : i + batch_size] for i in range(0, n_ps, batch_size)]
        n_batches = len(batches)
        stage1_batches = n_batches

        if n_ps > 800:
            s1_iters, s1_te = 220, 0.85
        elif use_three_stage:
            s1_iters, s1_te = 300, 0.75
        else:
            s1_iters, s1_te = 450, 0.6

        s1_tag = "阶段 1/3 初筛" if use_three_stage else "阶段 1/2 初筛"
        emit(
            4.0,
            f"{s1_tag} · 共 {total_evaluated} 组，分 {n_batches} 批极速扫描 (每批 ≤{batch_size} 组, target_error={s1_te}%)...",
            f"[JointSim] 组合数 {total_evaluated} > {SMART_SCREEN_THRESHOLD}，自动启用{'三阶段' if use_three_stage else '两阶段'}分片智能筛选：阶段 1 拆为 {n_batches} 批（每批≤{batch_size} 组，iterations={s1_iters}, target_error={s1_te}%）",
        )

        s1_scores: dict[str, float] = {}
        s1_base_samples: list[float] = []
        done_so_far = 0
        s1_pct_total = 48.0  # 4% -> 52%

        for b_idx, batch in enumerate(batches, start=1):
            if job._cancel_requested:
                return
            b_pct_start = 4.0 + s1_pct_total * ((b_idx - 1) / n_batches)
            b_pct_end = 4.0 + s1_pct_total * (b_idx / n_batches)
            b_simc = (
                f"iterations={s1_iters}\ntarget_error={s1_te}\n"
                + clean_base
                + "\n"
                + _build_profileset_block(batch)
            )
            b_in = run_dir / f"stage1_batch_{b_idx:02d}.simc"
            b_json = run_dir / f"stage1_batch_{b_idx:02d}.json"
            b_in.write_text(b_simc, encoding="utf-8")

            next_done = done_so_far + len(batch)
            b_label = f"{s1_tag}：第 {b_idx}/{n_batches} 批 ({next_done}/{n_ps} 组)"
            emit(
                b_pct_start,
                f"{b_label} · 启动中...",
                f"[JointSim] {b_label}（本批 {len(batch)} 组）",
            )
            b_data = await _run_simc_phase(
                job=job,
                simc_bin=simc_bin,
                simc_path=b_in,
                json_path=b_json,
                html_path=None,
                text_path=None,
                run_dir=run_dir,
                stage_label=b_label,
                pct_start=b_pct_start,
                pct_end=b_pct_end,
                notify_cb=notify_cb,
                raw_log_lines=raw_log_lines,
            )
            if job._cancel_requested:
                return

            b_base_dps = float(b_data["sim"]["players"][0]["collected_data"]["dps"]["mean"])
            s1_base_samples.append(b_base_dps)
            for ps in b_data.get("sim", {}).get("profilesets", {}).get("results", []):
                s1_scores[ps.get("name", "")] = float(ps.get("mean", 0.0))
            done_so_far = next_done

        s1_base_dps = sum(s1_base_samples) / max(1, len(s1_base_samples))
        ranked_s1 = sorted(
            combinations,
            key=lambda c: s1_base_dps if (c.get("is_pure_baseline") or not c.get("overrides")) else s1_scores.get(c["id"], -1.0),
            reverse=True,
        )

        if use_three_stage:
            # ---- Stage 2/3: Mid-Screen Precision Filter (Top 72 at target_error=0.4%) ----
            mid_combos = ranked_s1[:SMART_SCREEN_MID_TOP_K]
            stage2_mid_count = len(mid_combos)
            mid_ps = [c for c in mid_combos if not c.get("is_pure_baseline") and c.get("overrides")]

            emit(
                53.0,
                f"阶段 1 完成 · 已筛选 Top {stage2_mid_count} 组，进入阶段 2/3 中精度过滤 (target_error=0.4%)...",
                f"[JointSim] 阶段 1 共 {n_batches} 批扫描完毕，暂定 Top1 {ranked_s1[0]['name']} ({s1_scores.get(ranked_s1[0]['id'], s1_base_dps):.1f} DPS)，进入阶段 2 Top {stage2_mid_count} 中筛...",
            )

            s2_mid_simc = (
                "iterations=800\ntarget_error=0.4\n"
                + clean_base
                + "\n"
                + _build_profileset_block(mid_ps)
            )
            s2_mid_in = run_dir / "stage2_midscreen.simc"
            s2_mid_json = run_dir / "stage2_midscreen.json"
            s2_mid_in.write_text(s2_mid_simc, encoding="utf-8")

            s2_mid_data = await _run_simc_phase(
                job=job,
                simc_bin=simc_bin,
                simc_path=s2_mid_in,
                json_path=s2_mid_json,
                html_path=None,
                text_path=None,
                run_dir=run_dir,
                stage_label=f"阶段 2/3 中筛 (Top {stage2_mid_count} 组)",
                pct_start=54.0,
                pct_end=74.0,
                notify_cb=notify_cb,
                raw_log_lines=raw_log_lines,
            )
            if job._cancel_requested:
                return

            s2_mid_scores: dict[str, float] = {}
            s2_mid_base_dps = float(s2_mid_data["sim"]["players"][0]["collected_data"]["dps"]["mean"])
            for ps in s2_mid_data.get("sim", {}).get("profilesets", {}).get("results", []):
                s2_mid_scores[ps.get("name", "")] = float(ps.get("mean", 0.0))

            ranked_s2 = sorted(
                mid_combos,
                key=lambda c: s2_mid_base_dps if (c.get("is_pure_baseline") or not c.get("overrides")) else s2_mid_scores.get(c["id"], -1.0),
                reverse=True,
            )
            final_combos = ranked_s2[:SMART_SCREEN_TOP_K]
            top_ps = [c for c in final_combos if not c.get("is_pure_baseline") and c.get("overrides")]

            emit(
                75.0,
                f"阶段 2 完成 · 已锁定 Top {len(final_combos)} 优胜组合，启动阶段 3/3 终局高精度复跑...",
                f"[JointSim] 阶段 2 中筛完成，Top1 暂定 {ranked_s2[0]['name']} ({s2_mid_scores.get(ranked_s2[0]['id'], s2_mid_base_dps):.1f} DPS)，进入阶段 3 Top {len(final_combos)} 终局精跑...",
            )

            final_simc = (
                f"{user_iters_line}\n{user_te_line}\n"
                + clean_base
                + "\n"
                + _build_profileset_block(top_ps)
            )
            final_in = run_dir / "stage3_refine.simc"
            final_in.write_text(final_simc, encoding="utf-8")

            final_data = await _run_simc_phase(
                job=job,
                simc_bin=simc_bin,
                simc_path=final_in,
                json_path=json_path,
                html_path=html_path,
                text_path=text_path,
                run_dir=run_dir,
                stage_label=f"阶段 3/3 终局精跑 (Top {len(final_combos)} 组)",
                pct_start=76.0,
                pct_end=91.0,
                notify_cb=notify_cb,
                raw_log_lines=raw_log_lines,
            )
            if job._cancel_requested:
                return
        else:
            # ---- Stage 2/2: Final Precision Refine (Top 24 at user accuracy) ----
            final_combos = ranked_s1[:SMART_SCREEN_TOP_K]
            top_ps = [c for c in final_combos if not c.get("is_pure_baseline") and c.get("overrides")]

            emit(
                53.0,
                f"阶段 1 完成 · 已筛选 Top {len(final_combos)} 优胜组合，启动阶段 2/2 高精度复跑...",
                f"[JointSim] 阶段 1 初筛完成，Top1 暂定 {ranked_s1[0]['name']} ({s1_scores.get(ranked_s1[0]['id'], s1_base_dps):.1f} DPS)，进入阶段 2 Top {len(final_combos)} 精跑...",
            )

            s2_simc = (
                f"{user_iters_line}\n{user_te_line}\n"
                + clean_base
                + "\n"
                + _build_profileset_block(top_ps)
            )
            s2_in = run_dir / "stage2_refine.simc"
            s2_in.write_text(s2_simc, encoding="utf-8")

            final_data = await _run_simc_phase(
                job=job,
                simc_bin=simc_bin,
                simc_path=s2_in,
                json_path=json_path,
                html_path=html_path,
                text_path=text_path,
                run_dir=run_dir,
                stage_label=f"阶段 2/2 精跑 (Top {len(final_combos)} 组)",
                pct_start=54.0,
                pct_end=90.0,
                notify_cb=notify_cb,
                raw_log_lines=raw_log_lines,
            )
            if job._cancel_requested:
                return
    else:
        s1_simc = (
            f"{user_iters_line}\n{user_te_line}\n"
            + clean_base
            + "\n"
            + _build_profileset_block(ps_combos)
        )
        input_path = run_dir / "input.simc"
        input_path.write_text(s1_simc, encoding="utf-8")

        emit(
            5.0,
            f"步骤 1/2 · 多核联合模拟全部 {total_evaluated} 组组合 ({formula})...",
            f"[JointSim] 启动单阶段高精度联合模拟：{formula}",
        )
        final_data = await _run_simc_phase(
            job=job,
            simc_bin=simc_bin,
            simc_path=input_path,
            json_path=json_path,
            html_path=html_path,
            text_path=text_path,
            run_dir=run_dir,
            stage_label=f"步骤 1/2 联合模拟 ({total_evaluated} 组)",
            pct_start=6.0,
            pct_end=88.0,
            notify_cb=notify_cb,
            raw_log_lines=raw_log_lines,
        )
        if job._cancel_requested:
            return

    # ---- Parse Final DPS Results ----
    sim = final_data.get("sim", {})
    pl = sim["players"][0]
    cd = pl["collected_data"]
    dps_data = cd["dps"]
    baseline_dps = float(dps_data.get("mean", 0.0))
    baseline_min = float(dps_data.get("min", 0.0))
    baseline_max = float(dps_data.get("max", 0.0))
    baseline_std = float(dps_data.get("std_dev", 0.0))
    baseline_err = float(dps_data.get("mean_std_dev", 0.0)) * 1.96
    iterations_run = int(dps_data.get("count", 0))
    fight_len = float(cd.get("fight_length", {}).get("mean", 0.0))

    ps_by_id: dict[str, dict[str, Any]] = {}
    for ps in sim.get("profilesets", {}).get("results", []):
        ps_by_id[ps.get("name", "")] = ps

    scored_combos: list[tuple[dict[str, Any], float, float, int]] = []
    for combo in final_combos:
        if combo.get("is_pure_baseline") or not combo.get("overrides"):
            scored_combos.append((combo, baseline_dps, baseline_err, iterations_run))
        else:
            ps = ps_by_id.get(combo["id"])
            if not ps:
                continue
            scored_combos.append((
                combo,
                float(ps.get("mean", 0.0)),
                float(ps.get("mean_error", 0.0)),
                int(ps.get("iterations", 0)),
            ))
    scored_combos.sort(key=lambda x: x[1], reverse=True)

    probe_limit = len(scored_combos) if len(scored_combos) <= 48 else 32
    combos_to_probe = [x[0] for x in scored_combos[:probe_limit]]
    emit(
        92.0,
        f"精确探测 Top {len(combos_to_probe)} 方案的满 Buff 四次属性与面板百分比...",
        f"[JointSim] 精确探测 Top {len(combos_to_probe)} 组合的满 Buff 四次属性...",
    )
    player_name = job.character.get("name") or pl.get("name") or "Player"
    baseline_stats, combo_stats_map = await probe_joint_buffed_stats(
        simc_bin=simc_bin,
        base_simc_input=job.simc_input,
        player_name=player_name,
        combinations=combos_to_probe,
        run_dir=run_dir,
    )
    if job._cancel_requested:
        return

    base_om_raw = job.options.get("omnium_talents") or job.character.get("omnium_talents") or ""
    base_om_desc = describe_omnium_talents(base_om_raw) if base_om_raw else None
    base_om_label = (
        base_om_desc["stat_rune"]["name_zh"]
        if base_om_desc and base_om_desc.get("stat_rune")
        else ("当前万奥" if base_om_raw else "默认万奥")
    )
    ac = baseline_stats.get("active_consumables") or {}
    base_fl_val = ac.get("flask") or job.options.get("flask") or "auto"
    base_fd_val = ac.get("food") or job.options.get("food") or "auto"
    base_pot_val = ac.get("potion") or job.options.get("potion") or "auto"

    base_fl_short = get_consumable_short_label("flask", base_fl_val) if base_fl_val and base_fl_val != "auto" else "当前合剂"
    base_fl_label = get_consumable_label("flask", base_fl_val) if base_fl_val and base_fl_val != "auto" else "沿用当前合剂"
    base_fd_short = get_consumable_short_label("food", base_fd_val) if base_fd_val and base_fd_val != "auto" else "当前食物"
    base_fd_label = get_consumable_label("food", base_fd_val) if base_fd_val and base_fd_val != "auto" else "沿用当前食物"
    base_pot_short = get_consumable_short_label("potion", base_pot_val) if base_pot_val and base_pot_val != "auto" else "当前药水"
    base_pot_label = get_consumable_label("potion", base_pot_val) if base_pot_val and base_pot_val != "auto" else "沿用当前药水"

    has_enchant_col = bool(dimensions.get("enchants"))
    has_gem_col = bool(dimensions.get("gems"))
    has_potion_col = bool(dimensions.get("potions"))

    rows: list[dict[str, Any]] = []
    for idx, (combo, mean_val, err_val, iters) in enumerate(scored_combos, start=1):
        d_dps = mean_val - baseline_dps
        d_pct = (d_dps / baseline_dps * 100.0) if baseline_dps > 0 else 0.0
        st = (
            baseline_stats
            if (combo.get("is_pure_baseline") or not combo.get("overrides"))
            else combo_stats_map.get(combo["id"])
        )
        rows.append({
            "rank": idx,
            "id": combo["id"],
            "name": combo["name"],
            "is_baseline": bool(combo.get("is_pure_baseline")),
            "gear_is_baseline": bool(combo.get("gear_is_baseline", True)),
            "gear_label": combo.get("gear_label", "保持当前装备"),
            "gear_diff_items": combo.get("gear_diff_items") or [],
            "enchant_label": combo.get("enchant_label") or "保持原附魔",
            "enchant_short": combo.get("enchant_short") or "原附魔",
            "enchant_overridden": bool(combo.get("enchant_overridden")),
            "gem_label": combo.get("gem_label") or "保持原宝石",
            "gem_short": combo.get("gem_short") or "原宝石",
            "gem_overridden": bool(combo.get("gem_overridden")),
            "omnium_name": combo["omnium_name"] or base_om_label,
            "omnium_overridden": combo["omnium_name"] is not None,
            "omnium_talents": combo["omnium_talents"] or base_om_raw,
            "omnium_summary": (
                combo["omnium_desc"]["summary_zh"]
                if combo.get("omnium_desc")
                else (base_om_desc["summary_zh"] if base_om_desc else "")
            ),
            "flask": combo["flask"] or base_fl_val,
            "flask_overridden": combo["flask"] is not None,
            "flask_label": combo["flask_label"] or base_fl_label,
            "flask_short": combo["flask_short"] or base_fl_short,
            "food": combo["food"] or base_fd_val,
            "food_overridden": combo["food"] is not None,
            "food_label": combo["food_label"] or base_fd_label,
            "food_short": combo["food_short"] or base_fd_short,
            "potion": combo["potion"] or (base_pot_val if has_potion_col else None),
            "potion_overridden": combo["potion"] is not None,
            "potion_label": combo["potion_label"] or (base_pot_label if has_potion_col else None),
            "potion_short": combo["potion_short"] or (base_pot_short if has_potion_col else None),
            "mean": round(mean_val, 1),
            "mean_error": round(err_val, 1),
            "delta_dps": round(d_dps, 1),
            "delta_pct": round(d_pct, 2),
            "iterations": iters,
            "stats": st,
        })

    best_dps = rows[0]["mean"] if rows else round(baseline_dps, 1)
    min_dps = rows[-1]["mean"] if rows else best_dps
    dps_span = max(best_dps - min_dps, 1.0)
    for row in rows:
        gap = row["mean"] - best_dps
        gap_pct = (gap / best_dps * 100.0) if best_dps > 0 else 0.0
        row["gap_to_best_dps"] = round(gap, 1)
        row["gap_to_best_pct"] = round(gap_pct, 2)

    matrix_2d: dict[str, Any] | None = None
    dim_flasks = dimensions.get("flasks") or []
    dim_foods = dimensions.get("foods") or []
    if len(dim_flasks) >= 2 and len(dim_foods) >= 2:
        cells: dict[str, dict[str, dict[str, Any]]] = {}
        for r in rows:
            fv = r["flask"]
            fdv = r["food"]
            if not fv or not fdv:
                continue
            row_map = cells.setdefault(fv, {})
            if fdv not in row_map:
                heat = max(0.0, min(1.0, (r["mean"] - min_dps) / dps_span)) if best_dps > min_dps else 1.0
                st = r.get("stats") or baseline_stats
                row_map[fdv] = {
                    "id": r["id"],
                    "dps": r["mean"],
                    "delta_dps": r["delta_dps"],
                    "delta_pct": r["delta_pct"],
                    "gap_to_best_dps": r["gap_to_best_dps"],
                    "gap_to_best_pct": r["gap_to_best_pct"],
                    "is_best": r["rank"] == 1,
                    "rank": r["rank"],
                    "heat": round(heat, 3),
                    "gear_label": r["gear_label"] if has_gear_swaps else None,
                    "omnium_name": r["omnium_name"] if dimensions.get("omnium") else None,
                    "potion_short": r["potion_short"] if has_potion_col else None,
                    "enchant_short": r["enchant_short"] if has_enchant_col else None,
                    "gem_short": r["gem_short"] if has_gem_col else None,
                    "ratings": st["ratings"],
                    "pcts": st["pcts"],
                    "main_primary": st["main_primary"],
                }
        matrix_2d = {
            "rows": dim_flasks,
            "cols": dim_foods,
            "cells": cells,
            "min_dps": min_dps,
            "max_dps": best_dps,
        }

    best_row = rows[0] if rows else None
    title_parts: list[str] = []
    if best_row:
        if kind == "top_gear":
            title_parts.append(f"配装：{best_row['gear_label']}")
        if best_row["enchant_overridden"]:
            title_parts.append(f"附魔：{best_row['enchant_short']}")
        if best_row["gem_overridden"]:
            title_parts.append(f"宝石：{best_row['gem_short']}")
        if best_row["omnium_overridden"] or kind == "quick_joint":
            title_parts.append(f"万奥：{best_row['omnium_name']}")
        if best_row["flask_overridden"] or kind == "quick_joint":
            title_parts.append(f"合剂：{best_row['flask_short']}")
        if best_row["food_overridden"] or kind == "quick_joint":
            title_parts.append(f"食物：{best_row['food_short']}")
        if best_row["potion_overridden"]:
            title_parts.append(f"药水：{best_row['potion_short']}")

    abilities: list[dict[str, Any]] = []
    for st_item in pl.get("stats", []):
        if st_item.get("type") != "damage":
            continue
        p_dps = float(st_item.get("portion_dps", 0.0))
        if p_dps <= 0:
            continue
        abilities.append({
            "name": st_item.get("spell_name") or st_item.get("name", "Unknown"),
            "dps": round(p_dps, 1),
            "portion_pct": round(float(st_item.get("portion_amount", 0.0)) * 100.0, 2),
            "num_executes": round(float(st_item.get("num_executes", {}).get("mean", 0.0)), 1),
        })
    abilities.sort(key=lambda x: x["dps"], reverse=True)
    abilities = abilities[:10]

    wall_total = round(time.time() - t0, 2)
    live_dbc = sim.get("options", {}).get("dbc", {}).get("Live", {})

    if use_three_stage:
        stage_note = (
            f"三阶段分片智能筛选：阶段 1 分 {stage1_batches} 批初筛 {stage1_evaluated} 组"
            f" → 阶段 2 中筛 Top {stage2_mid_count} → 阶段 3 Top {len(rows)} 精跑定榜"
        )
    elif use_two_stage:
        stage_note = (
            f"两阶段智能筛选：阶段 1 分 {stage1_batches} 批评估 {stage1_evaluated} 组"
            f" → 阶段 2 Top {len(rows)} 精跑定榜"
        )
    else:
        stage_note = f"单阶段全量精跑：{formula}"

    result: dict[str, Any] = {
        "baseline": {
            "dps": round(baseline_dps, 1),
            "min": round(baseline_min, 1),
            "max": round(baseline_max, 1),
            "std_dev": round(baseline_std, 1),
            "error": round(baseline_err, 1),
            "iterations": iterations_run,
            "fight_length": round(fight_len, 1),
            "wall_seconds": wall_total,
        },
        "best_dps": best_dps,
        "winner_summary": {
            "category": "top_gear_joint" if kind == "top_gear" else "quick_joint",
            "title": "  +  ".join(title_parts) if title_parts else (best_row["name"] if best_row else "当前配置"),
            "subtitle": f"{stage_note} · 耗时 {wall_total}s",
            "dps": best_dps,
            "delta_dps": best_row["delta_dps"] if best_row else 0.0,
            "delta_pct": best_row["delta_pct"] if best_row else 0.0,
            "is_baseline": bool(best_row["is_baseline"]) if best_row else True,
        },
        "rankings": [],
        "stat_weights": [],
        "pawn_string": "",
        "abilities": abilities,
        "engine_meta": {
            "simc_version": str(final_data.get("version", "")),
            "git_revision": final_data.get("git_revision", ""),
            "wow_version": live_dbc.get("wow_version", ""),
            "hotfix_date": live_dbc.get("hotfix_date", ""),
        },
        "joint_sim": {
            "kind": kind,
            "formula": formula,
            "has_gear_swaps": has_gear_swaps,
            "has_enchant_col": has_enchant_col,
            "has_gem_col": has_gem_col,
            "has_potion_col": has_potion_col,
            "has_omnium_multi": bool(dimensions.get("omnium")),
            "has_flask_multi": bool(dimensions.get("flasks")),
            "has_food_multi": bool(dimensions.get("foods")),
            "two_stage": use_two_stage,
            "three_stage": use_three_stage,
            "screening_stages": screening_stages,
            "stage1_batches": stage1_batches,
            "stage2_mid_count": stage2_mid_count,
            "stage_summary": stage_note,
            "total_evaluated": stage1_evaluated,
            "stage2_count": len(rows),
            "probed_stats_count": len(combos_to_probe),
            "dimensions": dimensions,
            "baseline_stats": baseline_stats,
            "best": best_row,
            "rows": rows,
            "matrix_2d": matrix_2d,
        },
    }

    log_path.write_text("\n".join(raw_log_lines), encoding="utf-8")
    job.result = result
    job.has_html_report = html_path.is_file()
    job.progress = 100.0
    job.status = "completed"
    job.stage = "全维度联合配装模拟完成" if kind == "top_gear" else "快速基线联合对比完成"
    job.finished_at = time.time()
    persist_cb(job)
    notify_cb(job.run_id, {"type": "done", "job": job.to_summary()})
