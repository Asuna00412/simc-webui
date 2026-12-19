from __future__ import annotations

import hashlib
import re
from typing import Any

from .engine import probe_engine_info
from .gamedata import parse_omnium_talents

WOW_CLASSES = {
    "warrior": {"zh": "战士", "color": "#C69B6D", "pawn_class": "Warrior"},
    "paladin": {"zh": "圣骑士", "color": "#F48CBA", "pawn_class": "Paladin"},
    "hunter": {"zh": "猎人", "color": "#AAD372", "pawn_class": "Hunter"},
    "rogue": {"zh": "潜行者", "color": "#FFF468", "pawn_class": "Rogue"},
    "priest": {"zh": "牧师", "color": "#FFFFFF", "pawn_class": "Priest"},
    "deathknight": {"zh": "死亡骑士", "color": "#C41E3A", "pawn_class": "DeathKnight"},
    "shaman": {"zh": "萨满祭司", "color": "#0070DD", "pawn_class": "Shaman"},
    "mage": {"zh": "法师", "color": "#3FC7EB", "pawn_class": "Mage"},
    "warlock": {"zh": "术士", "color": "#8788EE", "pawn_class": "Warlock"},
    "monk": {"zh": "武僧", "color": "#00FF98", "pawn_class": "Monk"},
    "druid": {"zh": "德鲁伊", "color": "#FF7C0A", "pawn_class": "Druid"},
    "demonhunter": {"zh": "恶魔猎手", "color": "#A330C9", "pawn_class": "DemonHunter"},
    "evoker": {"zh": "唤魔师", "color": "#33937F", "pawn_class": "Evoker"},
}

SPEC_ZH: dict[str, str] = {
    "shadow": "暗影", "holy": "神圣", "discipline": "戒律",
    "arms": "武器", "fury": "狂怒", "protection": "防护",
    "retribution": "惩戒",
    "beast_mastery": "野兽控制", "marksmanship": "射击", "survival": "生存",
    "assassination": "奇袭", "outlaw": "狂徒", "subtlety": "敏锐",
    "blood": "鲜血", "frost": "冰霜", "unholy": "邪恶",
    "elemental": "元素", "enhancement": "增强", "restoration": "恢复",
    "arcane": "奥术", "fire": "火焰",
    "affliction": "痛苦", "demonology": "恶魔学识", "destruction": "毁灭",
    "brewmaster": "酒仙", "mistweaver": "织雾", "windwalker": "踏风",
    "balance": "平衡", "feral": "野性", "guardian": "守护",
    "havoc": "浩劫", "vengeance": "复仇", "devourer": "吞噬",
    "devastation": "湮灭", "preservation": "恩护", "augmentation": "增辉",
}

SLOT_LABELS: dict[str, str] = {
    "head": "头部",
    "neck": "颈部",
    "shoulder": "肩部",
    "back": "披风",
    "chest": "胸部",
    "wrist": "手腕",
    "hands": "手部",
    "waist": "腰部",
    "legs": "腿部",
    "feet": "脚部",
    "finger1": "戒指 1",
    "finger2": "戒指 2",
    "trinket1": "饰品 1",
    "trinket2": "饰品 2",
    "main_hand": "主手",
    "off_hand": "副手",
}

SLOT_GROUP_LABELS: dict[str, str] = {
    "trinket": "饰品",
    "finger": "戒指",
    "main_hand": "主手武器",
    "off_hand": "副手",
    "head": "头部",
    "neck": "颈部",
    "shoulder": "肩部",
    "back": "披风",
    "chest": "胸部",
    "wrist": "手腕",
    "hands": "手部",
    "waist": "腰部",
    "legs": "腿部",
    "feet": "脚部",
}

SLOT_ORDER = [
    "trinket", "finger", "main_hand", "off_hand",
    "head", "neck", "shoulder", "back", "chest", "wrist",
    "hands", "waist", "legs", "feet",
]

EQUIP_SLOTS = set(SLOT_LABELS.keys())

ITEM_LINE_RE = re.compile(
    r"^(head|neck|shoulder|back|chest|wrist|hands|waist|legs|feet|finger1|finger2|trinket1|trinket2|main_hand|off_hand)\s*=\s*(.+)$"
)
COMMENT_NAME_ILVL_RE = re.compile(r"^#\s*(.+?)\s*\((\d+)\)\s*$")
WOW_VER_RE = re.compile(r"#\s*WoW\s+([\d.]+)(?:,\s*TOC\s+(\d+))?", re.IGNORECASE)
ADDON_VER_RE = re.compile(r"#\s*SimC\s+Addon\s+([^\s]+)", re.IGNORECASE)
SAVED_LOADOUT_RE = re.compile(r"^#\s*Saved\s+Loadout:\s*(.+)$", re.IGNORECASE)
COMMENTED_TALENTS_RE = re.compile(r"^#\s*talents\s*=\s*([A-Za-z0-9+/=_-]+)\s*$")


def slot_to_group(slot: str) -> str:
    if slot in ("trinket1", "trinket2"):
        return "trinket"
    if slot in ("finger1", "finger2"):
        return "finger"
    return slot


def _parse_item_payload(slot: str, payload: str, display_name: str | None, ilvl: int | None, is_bag: bool, index: int) -> dict[str, Any]:
    parts = [p.strip() for p in payload.split(",") if p.strip()]
    slug = ""
    item_id: int | None = None
    enchant_id: str | None = None
    gem_ids: list[str] = []
    bonus_ids: list[str] = []
    crafted_stats: str | None = None
    crafting_quality: str | None = None
    has_redirected_base_stats = False

    if payload.startswith(","):
        slug = ""
    elif parts and "=" not in parts[0]:
        slug = parts[0]

    for part in parts:
        if "=" not in part:
            continue
        k, v = part.split("=", 1)
        k = k.strip().lower()
        v = v.strip()
        if k == "id" and v.isdigit():
            item_id = int(v)
        elif k == "enchant_id":
            enchant_id = v
        elif k == "gem_id":
            gem_ids = [g for g in v.split("/") if g]
        elif k == "bonus_id":
            bonus_ids = [b for b in v.split("/") if b]
        elif k == "crafted_stats":
            crafted_stats = v
        elif k == "crafting_quality":
            crafting_quality = v
        elif k == "redirected_base_stats":
            has_redirected_base_stats = True

    clean_name = display_name or (slug.replace("_", " ").title() if slug else f"Item #{item_id or index}")
    uid_src = f"{'bag' if is_bag else 'eq'}:{slot}:{index}:{payload}"
    uid = hashlib.md5(uid_src.encode("utf-8")).hexdigest()[:10]

    return {
        "uid": uid,
        "slot": slot,
        "slot_label": SLOT_LABELS.get(slot, slot),
        "group": slot_to_group(slot),
        "group_label": SLOT_GROUP_LABELS.get(slot_to_group(slot), slot),
        "name": clean_name,
        "ilvl": ilvl,
        "item_id": item_id,
        "enchant_id": enchant_id,
        "gem_ids": gem_ids,
        "bonus_ids": bonus_ids,
        "crafted_stats": crafted_stats,
        "crafting_quality": crafting_quality,
        "has_redirected_base_stats": has_redirected_base_stats,
        "is_bag": is_bag,
        "simc_line": f"{slot}={payload}",
        "payload": payload,
    }


def parse_simc_profile(text: str) -> dict[str, Any]:
    lines = text.splitlines()
    character: dict[str, Any] = {
        "name": "",
        "class": "",
        "class_zh": "",
        "class_color": "#D4A656",
        "spec": "",
        "spec_zh": "",
        "level": None,
        "race": "",
        "region": "",
        "server": "",
        "role": "",
        "professions": "",
        "talents": "",
        "omnium_talents": "",
        "addon_version": "",
        "profile_wow_version": "",
        "profile_toc": "",
        "avg_ilvl": None,
    }

    equipped: list[dict[str, Any]] = []
    bag_items: list[dict[str, Any]] = []
    saved_loadouts: list[dict[str, str]] = []
    experimental_fields: list[str] = []
    profile_consumables: dict[str, str] = {}

    in_bags = False
    in_additional = False
    pending_comment_name: str | None = None
    pending_comment_ilvl: int | None = None
    pending_loadout_name: str | None = None

    for idx, raw_line in enumerate(lines):
        stripped = raw_line.strip()

        if stripped.startswith("### Gear from Bags"):
            in_bags = True
            in_additional = False
            pending_comment_name = None
            pending_comment_ilvl = None
            continue
        if stripped.startswith("### Additional Character Info") or stripped.startswith("### Weekly Reward"):
            in_additional = True
            in_bags = False
            pending_comment_name = None
            pending_comment_ilvl = None
            continue

        if not stripped:
            pending_comment_name = None
            pending_comment_ilvl = None
            continue

        # Header metadata comments
        if stripped.startswith("#"):
            m_wow = WOW_VER_RE.match(stripped)
            if m_wow:
                character["profile_wow_version"] = m_wow.group(1)
                if m_wow.group(2):
                    character["profile_toc"] = m_wow.group(2)
                continue
            m_addon = ADDON_VER_RE.match(stripped)
            if m_addon:
                character["addon_version"] = m_addon.group(1)
                continue

            m_lo = SAVED_LOADOUT_RE.match(stripped)
            if m_lo:
                pending_loadout_name = m_lo.group(1).strip()
                continue
            if pending_loadout_name:
                m_ct = COMMENTED_TALENTS_RE.match(stripped)
                if m_ct:
                    saved_loadouts.append({
                        "name": pending_loadout_name,
                        "talents": m_ct.group(1).strip(),
                    })
                    pending_loadout_name = None
                    continue

            # Bag gear item line: `# trinket1=,id=...`
            if in_bags and not in_additional:
                uncommented = stripped.lstrip("#").strip()
                m_bag = ITEM_LINE_RE.match(uncommented)
                if m_bag:
                    slot, payload = m_bag.group(1), m_bag.group(2).strip()
                    bag_items.append(
                        _parse_item_payload(slot, payload, pending_comment_name, pending_comment_ilvl, True, idx)
                    )
                    pending_comment_name = None
                    pending_comment_ilvl = None
                    continue

            # Item display comment: `# 宇宙忏悔者的真视头饰 (334)`
            m_item_comment = COMMENT_NAME_ILVL_RE.match(stripped)
            if m_item_comment:
                pending_comment_name = m_item_comment.group(1).strip()
                pending_comment_ilvl = int(m_item_comment.group(2))
                continue

            continue

        # Non-comment active lines
        if "=" not in stripped:
            continue

        key, val = stripped.split("=", 1)
        key_l = key.strip().lower()
        val_s = val.strip()

        if key_l in WOW_CLASSES:
            character["class"] = key_l
            character["class_zh"] = WOW_CLASSES[key_l]["zh"]
            character["class_color"] = WOW_CLASSES[key_l]["color"]
            character["name"] = val_s.strip('"').strip("'")
            continue
        if key_l == "level" and val_s.isdigit():
            character["level"] = int(val_s)
            continue
        if key_l == "spec":
            character["spec"] = val_s.lower()
            character["spec_zh"] = SPEC_ZH.get(val_s.lower(), val_s)
            continue
        if key_l in ("race", "region", "server", "role", "professions", "talents"):
            character[key_l] = val_s
            continue
        if key_l == "omnium_talents":
            character["omnium_talents"] = val_s
            experimental_fields.append("omnium_talents")
            continue
        if key_l in ("flask", "potion", "food", "augmentation", "temporary_enchant"):
            profile_consumables[key_l] = val_s
            continue

        m_eq = ITEM_LINE_RE.match(stripped)
        if m_eq:
            slot, payload = m_eq.group(1), m_eq.group(2).strip()
            equipped.append(
                _parse_item_payload(slot, payload, pending_comment_name, pending_comment_ilvl, False, idx)
            )
            pending_comment_name = None
            pending_comment_ilvl = None

    # Compute average equipped ilvl
    ilvls = [item["ilvl"] for item in equipped if isinstance(item.get("ilvl"), int) and item["ilvl"] > 0]
    if ilvls:
        character["avg_ilvl"] = round(sum(ilvls) / len(ilvls), 1)

    # Group bag items by slot group in deterministic order
    grouped_map: dict[str, list[dict[str, Any]]] = {}
    for item in bag_items:
        grouped_map.setdefault(item["group"], []).append(item)

    bag_groups: list[dict[str, Any]] = []
    for grp in SLOT_ORDER:
        items = grouped_map.get(grp)
        if items:
            # Sort descending by ilvl
            items_sorted = sorted(items, key=lambda x: (x.get("ilvl") or 0), reverse=True)
            bag_groups.append({
                "group": grp,
                "label": SLOT_GROUP_LABELS.get(grp, grp),
                "items": items_sorted,
            })

    # Compatibility assessment against current local SimC engine
    engine = probe_engine_info()
    compat_notes: list[dict[str, str]] = []
    compat_status = "native"  # native | warning

    if experimental_fields:
        if engine.get("supports_12_1_7"):
            compat_notes.append({
                "level": "info",
                "message": f"检测到 12.1.7 新字段 ({', '.join(experimental_fields)})，当前引擎 WoW {engine.get('wow_version')} 原生支持，默认原样保留。",
            })
        else:
            compat_status = "warning"
            compat_notes.append({
                "level": "warning",
                "message": f"检测到 12.1.7 新字段 ({', '.join(experimental_fields)})，但当前引擎版本为 {engine.get('wow_version')}，建议升级引擎或勾选下方「兼容清洗」。",
            })

    if character["profile_wow_version"] and engine.get("wow_version"):
        if character["profile_wow_version"].startswith("12.1.7") and engine.get("supports_12_1_7"):
            compat_notes.append({
                "level": "ok",
                "message": f"档案版本 WoW {character['profile_wow_version']} 与本地引擎 {engine.get('wow_version')} 完全匹配。",
            })
        elif not engine.get("supports_12_1_7"):
            compat_status = "warning"
            compat_notes.append({
                "level": "warning",
                "message": f"档案来自 WoW {character['profile_wow_version']}，高于本地引擎 {engine.get('wow_version')}。",
            })

    omnium_parsed = parse_omnium_talents(character.get("omnium_talents", ""))

    return {
        "valid": bool(character["class"] and character["name"]),
        "character": character,
        "omnium": omnium_parsed,
        "profile_consumables": profile_consumables,
        "equipped": equipped,
        "bag_items": bag_items,
        "bag_groups": bag_groups,
        "saved_loadouts": saved_loadouts,
        "experimental_fields": experimental_fields,
        "compatibility": {
            "status": compat_status,
            "notes": compat_notes,
            "engine_wow_version": engine.get("wow_version"),
            "engine_simc_version": engine.get("simc_version"),
            "engine_supports_12_1_7": engine.get("supports_12_1_7"),
        },
    }
