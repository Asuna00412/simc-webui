from __future__ import annotations

import asyncio
import itertools
import json
import math
import re
import tempfile
import time
from pathlib import Path
from typing import Any, Callable

from .config import (
    SIMC_PHASE_TIMEOUT_SECONDS,
    SMART_SCREEN_BATCH_SIZE,
    STAT_OPT_SCREEN_THRESHOLD,
    STAT_OPT_SCREEN_TOP_K,
    get_subprocess_kwargs,
)
from .engine import find_simc_binary

SECONDARY_STATS = ("crit", "haste", "mastery", "versatility")

STAT_META: dict[str, dict[str, str]] = {
    "crit": {
        "key": "crit",
        "zh": "暴击",
        "en": "Crit",
        "rating_key": "crit_rating",
        "pct_key": "crit_pct",
        "enchant_key": "enchant_crit_rating",
        "color": "#f59e0b",
    },
    "haste": {
        "key": "haste",
        "zh": "急速",
        "en": "Haste",
        "rating_key": "haste_rating",
        "pct_key": "haste_pct",
        "enchant_key": "enchant_haste_rating",
        "color": "#38bdf8",
    },
    "mastery": {
        "key": "mastery",
        "zh": "精通",
        "en": "Mastery",
        "rating_key": "mastery_rating",
        "pct_key": "mastery_pct",
        "enchant_key": "enchant_mastery_rating",
        "color": "#a855f7",
    },
    "versatility": {
        "key": "versatility",
        "zh": "全能",
        "en": "Versatility",
        "rating_key": "versatility_rating",
        "pct_key": "versatility_pct",
        "enchant_key": "enchant_versatility_rating",
        "color": "#34d399",
    },
}

OPTIMIZER_BUDGETS: dict[str, dict[str, Any]] = {
    "fast": {
        "label": "快速",
        "desc": "约 10–18 秒 · 快速探索最优方向",
        "stage1_max_candidates": 36,
        "stage1_iterations": 400,
        "stage1_target_error": 0.4,
        "stage2_basins": 3,
        "stage2_max_candidates": 22,
        "stage2_iterations": 2000,
        "stage2_target_error": 0.2,
        "reforge_points": 11,
    },
    "standard": {
        "label": "标准",
        "desc": "约 20–45 秒 · 平衡速度与收敛精度（推荐）",
        "stage1_max_candidates": 60,
        "stage1_iterations": 800,
        "stage1_target_error": 0.3,
        "stage2_basins": 4,
        "stage2_max_candidates": 34,
        "stage2_iterations": 5000,
        "stage2_target_error": 0.12,
        "reforge_points": 13,
    },
    "fine": {
        "label": "精细",
        "desc": "约 50–85 秒 · 密集网格 + 高精度精修",
        "stage1_max_candidates": 90,
        "stage1_iterations": 1200,
        "stage1_target_error": 0.25,
        "stage2_basins": 5,
        "stage2_max_candidates": 46,
        "stage2_iterations": 10000,
        "stage2_target_error": 0.08,
        "reforge_points": 15,
    },
}

PROGRESS_STAGE_RE = re.compile(r"^(.*?):\s*(\d+)/(\d+)\s*\[.*?\]\s*(\d+)/(\d+)")
PROGRESS_ERR_RE = re.compile(r"^(.*?):\s*(\d+)/(\d+)\s*\[.*?\]\s*([\d.]+)%")
PROGRESS_SIMPLE_RE = re.compile(r"^(Generating\s+[^:]+):\s*(\d+)/(\d+)")


def _extract_stats_from_json(json_data: dict[str, Any]) -> dict[str, Any]:
    players = json_data.get("sim", {}).get("players", [])
    if not players:
        raise ValueError("SimC 探测输出中未找到角色数据。")
    pl = players[0]
    bs = pl.get("collected_data", {}).get("buffed_stats", {})
    st = bs.get("stats", {})
    attr = bs.get("attribute", {})

    ratings: dict[str, int] = {}
    pcts: dict[str, float] = {}
    for s in SECONDARY_STATS:
        meta = STAT_META[s]
        ratings[s] = int(round(float(st.get(meta["rating_key"], 0.0) or 0.0)))
        pcts[s] = round(float(st.get(meta["pct_key"], 0.0) or 0.0) * 100.0, 2)

    return {
        "ratings": ratings,
        "pcts": pcts,
        "total_rating": sum(ratings.values()),
        "primary": {
            "intellect": int(round(float(attr.get("intellect", 0.0) or 0.0))),
            "agility": int(round(float(attr.get("agility", 0.0) or 0.0))),
            "strength": int(round(float(attr.get("strength", 0.0) or 0.0))),
            "stamina": int(round(float(attr.get("stamina", 0.0) or 0.0))),
        },
        "active_consumables": {
            "flask": pl.get("flask") or "",
            "potion": pl.get("potion") or "",
            "food": pl.get("food") or "",
            "augmentation": pl.get("augmentation") or "",
            "temporary_enchant": pl.get("temporary_enchant") or "",
        },
    }


async def _run_probe_sim(simc_bin: str, input_text: str, work_dir: Path, name: str) -> dict[str, Any]:
    in_path = work_dir / f"{name}.simc"
    json_path = work_dir / f"{name}.json"
    in_path.write_text(input_text, encoding="utf-8")
    proc = await asyncio.create_subprocess_exec(
        simc_bin,
        str(in_path),
        "iterations=1",
        "target_error=0",
        "threads=1",
        "max_time=10",
        f"json2={json_path}",
        cwd=str(work_dir),
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.STDOUT,
        **get_subprocess_kwargs(),
    )
    out_bytes, _ = await proc.communicate()
    if proc.returncode != 0 or not json_path.is_file():
        out_txt = out_bytes.decode("utf-8", errors="replace")
        err_lines = [l for l in out_txt.splitlines() if "Error" in l or "Unable" in l or "invalid" in l.lower()]
        msg = "\n".join(err_lines[-4:]) if err_lines else f"SimC 探测退出码 {proc.returncode}"
        raise RuntimeError(f"属性探测失败：{msg}")
    return json.loads(json_path.read_text(encoding="utf-8", errors="replace"))


async def inspect_character_secondary_stats(
    base_simc_input: str,
    simc_bin: str | None = None,
) -> dict[str, Any]:
    """
    Accurately probe BOTH pure gear secondary ratings (with consumables disabled)
    and full buffed secondary ratings & panel percentages (with user's consumables).
    """
    binary = simc_bin or find_simc_binary()
    with tempfile.TemporaryDirectory(prefix="simc_stat_inspect_") as td:
        td_path = Path(td)
        no_cons_input = (
            base_simc_input
            + "\nflask=disabled\nfood=disabled\naugmentation=disabled\npotion=disabled\ntemporary_enchant=disabled\n"
        )
        gear_json, buffed_json = await asyncio.gather(
            _run_probe_sim(binary, no_cons_input, td_path, "probe_gear"),
            _run_probe_sim(binary, base_simc_input, td_path, "probe_buffed"),
        )

    gear_info = _extract_stats_from_json(gear_json)
    buffed_info = _extract_stats_from_json(buffed_json)

    gear_ratings = gear_info["ratings"]
    buffed_ratings = buffed_info["ratings"]
    consumable_bonus = {
        s: buffed_ratings[s] - gear_ratings[s] for s in SECONDARY_STATS
    }

    total_gear = gear_info["total_rating"]
    gear_ratios = {
        s: round((gear_ratings[s] / total_gear * 100.0) if total_gear > 0 else 0.0, 1)
        for s in SECONDARY_STATS
    }

    return {
        "gear_ratings": gear_ratings,
        "gear_ratios": gear_ratios,
        "total_gear_rating": total_gear,
        "consumable_bonus": consumable_bonus,
        "buffed_ratings": buffed_ratings,
        "buffed_pcts": buffed_info["pcts"],
        "total_buffed_rating": buffed_info["total_rating"],
        "primary": buffed_info["primary"],
        "active_consumables": buffed_info["active_consumables"],
    }


def _parse_stat_constraints(
    gear_ratings: dict[str, int],
    active_stats: list[str] | None,
    stat_constraints: dict[str, Any] | None,
) -> dict[str, dict[str, Any]]:
    """
    Normalize per-stat constraints into:
      {stat: {"mode": "free"|"fixed"|"min", "value": int|None, "label": str}}
    If `stat_constraints` is provided and non-empty, use it; otherwise fall back to
    legacy `active_stats` (unchecked stats become `fixed` at current gear value).
    """
    normalized: dict[str, dict[str, Any]] = {}
    has_explicit = isinstance(stat_constraints, dict) and len(stat_constraints) > 0

    for s in SECONDARY_STATS:
        if has_explicit and s in stat_constraints and isinstance(stat_constraints[s], dict):
            raw_c = stat_constraints[s]
            mode = str(raw_c.get("mode", "free")).strip().lower()
            if mode not in ("free", "fixed", "min"):
                mode = "free"
            raw_val = raw_c.get("value")
            if mode in ("fixed", "min"):
                if raw_val is None or raw_val == "":
                    val = int(gear_ratings[s])
                else:
                    val = int(round(float(raw_val)))
                if val < 0:
                    raise ValueError(f"{STAT_META[s]['zh']}的约束数值 ({val}) 不能为负数。")
                label = f"固定 {val}" if mode == "fixed" else f"不低于 {val}"
                normalized[s] = {"mode": mode, "value": val, "label": label}
            else:
                normalized[s] = {"mode": "free", "value": None, "label": "自由分配"}
        elif not has_explicit and active_stats is not None and s not in active_stats:
            val = int(gear_ratings[s])
            normalized[s] = {"mode": "fixed", "value": val, "label": f"固定 {val}"}
        else:
            normalized[s] = {"mode": "free", "value": None, "label": "自由分配"}

    return normalized


def _compute_bounds(
    gear_ratings: dict[str, int],
    constraints: dict[str, dict[str, Any]],
    min_pcts: dict[str, float] | None,
    max_pcts: dict[str, float] | None,
) -> dict[str, Any]:
    """
    Validate constraints and compute:
      - fixed_values: {stat: exact_rating} for mode == "fixed"
      - free_stats: list of non-fixed stats
      - remaining_pool: S_gear_total - sum(fixed_values)
      - lo, hi: integer bounds for each stat in free_stats
    """
    total_gear = sum(gear_ratings.values())
    if total_gear <= 0:
        raise ValueError("角色当前装备副属性总绿字为 0，无法进行绿字配比优化。")

    fixed_values: dict[str, int] = {}
    free_stats: list[str] = []
    for s in SECONDARY_STATS:
        c = constraints[s]
        if c["mode"] == "fixed":
            val = int(c["value"])
            if val > total_gear:
                raise ValueError(
                    f"{STAT_META[s]['zh']}固定值 ({val}) 超过了当前装备总绿字 ({total_gear})。"
                )
            fixed_values[s] = val
        else:
            free_stats.append(s)

    sum_fixed = sum(fixed_values.values())
    if sum_fixed > total_gear:
        raise ValueError(
            f"已固定属性绿字之和 ({sum_fixed}) 超过了当前装备总绿字 ({total_gear})，请调低固定值。"
        )

    remaining_pool = total_gear - sum_fixed

    if len(free_stats) == 0:
        if sum_fixed != total_gear:
            raise ValueError(
                f"已固定全部 4 项副属性，但固定值之和 ({sum_fixed}) 不等于当前装备总绿字 ({total_gear})，请调整使之和严格等于 {total_gear}（或释放至少 1 项为自由分配）。"
            )
        return {
            "total_gear": total_gear,
            "fixed_values": fixed_values,
            "free_stats": [],
            "sum_fixed": sum_fixed,
            "remaining_pool": 0,
            "lo": {},
            "hi": {},
            "exact_alloc": (
                fixed_values["crit"],
                fixed_values["haste"],
                fixed_values["mastery"],
                fixed_values["versatility"],
            ),
        }

    lo: dict[str, int] = {}
    hi: dict[str, int] = {}
    for s in free_stats:
        mn_p = float((min_pcts or {}).get(s, 0.0) or 0.0)
        mx_p = float(
            (max_pcts or {}).get(s, 100.0)
            if (max_pcts and s in max_pcts and max_pcts[s] is not None)
            else 100.0
        )
        mn_p = max(0.0, min(100.0, mn_p))
        mx_p = max(0.0, min(100.0, mx_p))
        if mn_p > mx_p:
            raise ValueError(f"{STAT_META[s]['zh']}的最小比例 ({mn_p}%) 不能大于最大比例 ({mx_p}%)。")

        pct_lo = int(math.floor(total_gear * mn_p / 100.0))
        pct_hi = int(math.ceil(total_gear * mx_p / 100.0))

        floor_val = int(constraints[s]["value"]) if constraints[s]["mode"] == "min" else 0
        eff_lo = max(0, pct_lo, floor_val)
        eff_hi = min(remaining_pool, pct_hi)

        if eff_lo > remaining_pool:
            raise ValueError(
                f"{STAT_META[s]['zh']}的下限 ({eff_lo}) 超过了剩余可分配绿字 ({remaining_pool})，请降低下限或固定值。"
            )
        if eff_lo > eff_hi:
            raise ValueError(
                f"{STAT_META[s]['zh']}的下限 ({eff_lo}) 大于上限 ({eff_hi})，请放宽约束条件。"
            )

        lo[s] = eff_lo
        hi[s] = eff_hi

    sum_lo = sum(lo.values())
    sum_hi = sum(hi.values())
    if sum_lo > remaining_pool:
        raise ValueError(
            f"自由属性下限之和 ({sum_lo}) 超过了剩余可分配绿字 ({remaining_pool})，请放宽下限或固定值约束。"
        )
    if sum_hi < remaining_pool:
        raise ValueError(
            f"自由属性上限之和 ({sum_hi}) 小于剩余可分配绿字 ({remaining_pool})，请放宽最大比例约束。"
        )

    exact_alloc: tuple[int, int, int, int] | None = None
    if len(free_stats) == 1:
        only_stat = free_stats[0]
        merged = dict(fixed_values)
        merged[only_stat] = remaining_pool
        exact_alloc = (merged["crit"], merged["haste"], merged["mastery"], merged["versatility"])

    return {
        "total_gear": total_gear,
        "fixed_values": fixed_values,
        "free_stats": free_stats,
        "sum_fixed": sum_fixed,
        "remaining_pool": remaining_pool,
        "lo": lo,
        "hi": hi,
        "exact_alloc": exact_alloc,
    }


def _alloc_satisfies_bounds(
    alloc: tuple[int, int, int, int],
    fixed_values: dict[str, int],
    lo: dict[str, int],
    hi: dict[str, int],
    total_gear: int,
) -> bool:
    ad = _alloc_to_dict(alloc)
    if sum(ad.values()) != total_gear:
        return False
    for s, fval in fixed_values.items():
        if ad[s] != fval:
            return False
    for s in lo:
        if ad[s] < lo[s] or ad[s] > hi[s]:
            return False
    return True


def _project_to_bounded_simplex(
    target: dict[str, float],
    active_stats: list[str],
    lo: dict[str, int],
    hi: dict[str, int],
    pool: int,
) -> dict[str, int]:
    """
    Project continuous target values for `active_stats` onto the bounded integer simplex:
      sum(x[s]) == pool  and  lo[s] <= x[s] <= hi[s]  for all s in active_stats.
    """
    # Step 1: Water-filling / bisection for continuous projection onto [lo, hi] with sum == pool
    low_t = min(lo[s] - target[s] for s in active_stats) - 1.0
    high_t = max(hi[s] - target[s] for s in active_stats) + 1.0
    for _ in range(48):
        mid = 0.5 * (low_t + high_t)
        s_val = sum(max(lo[s], min(hi[s], target[s] + mid)) for s in active_stats)
        if s_val < pool:
            low_t = mid
        else:
            high_t = mid

    shift = 0.5 * (low_t + high_t)
    cont = {s: max(float(lo[s]), min(float(hi[s]), target[s] + shift)) for s in active_stats}

    # Step 2: Integer rounding with exact sum conservation
    floored = {s: max(lo[s], min(hi[s], int(math.floor(cont[s])))) for s in active_stats}
    rem = pool - sum(floored.values())

    if rem > 0:
        # Give +1 to stats with largest fractional parts that have headroom below hi[s]
        order = sorted(active_stats, key=lambda s: cont[s] - floored[s], reverse=True)
        idx = 0
        while rem > 0 and idx < len(order) * 4:
            s = order[idx % len(order)]
            if floored[s] < hi[s]:
                floored[s] += 1
                rem -= 1
            idx += 1
    elif rem < 0:
        order = sorted(active_stats, key=lambda s: cont[s] - floored[s])
        idx = 0
        while rem < 0 and idx < len(order) * 4:
            s = order[idx % len(order)]
            if floored[s] > lo[s]:
                floored[s] -= 1
                rem += 1
            idx += 1

    return floored


def _full_alloc(fixed_values: dict[str, int], active_alloc: dict[str, int]) -> tuple[int, int, int, int]:
    merged = dict(fixed_values)
    merged.update(active_alloc)
    return (merged["crit"], merged["haste"], merged["mastery"], merged["versatility"])


def _alloc_to_dict(t: tuple[int, int, int, int]) -> dict[str, int]:
    return {"crit": t[0], "haste": t[1], "mastery": t[2], "versatility": t[3]}


def _farthest_point_select(
    points: list[tuple[int, int, int, int]],
    k: int,
    anchor: tuple[int, int, int, int],
) -> list[tuple[int, int, int, int]]:
    if len(points) <= k:
        return points
    selected: list[tuple[int, int, int, int]] = []
    remaining = list(points)

    def dist2(a: tuple[int, int, int, int], b: tuple[int, int, int, int]) -> int:
        return sum((a[i] - b[i]) ** 2 for i in range(4))

    # Start with point farthest from baseline anchor to cover boundaries
    first = max(remaining, key=lambda p: dist2(p, anchor))
    selected.append(first)
    remaining.remove(first)

    while len(selected) < k and remaining:
        best_p = max(remaining, key=lambda p: min(dist2(p, s) for s in selected))
        selected.append(best_p)
        remaining.remove(best_p)

    return selected


def generate_stage1_candidates(
    base_gear: dict[str, int],
    fixed_values: dict[str, int],
    active_stats: list[str],
    lo: dict[str, int],
    hi: dict[str, int],
    pool: int,
    max_candidates: int,
) -> list[tuple[int, int, int, int]]:
    """
    Generate Stage 1 global exploration candidates on the bounded simplex.
    Every candidate strictly preserves fixed_values, sum == total_gear, and bounds [lo, hi].
    """
    base_tuple = (base_gear["crit"], base_gear["haste"], base_gear["mastery"], base_gear["versatility"])
    candidates: set[tuple[int, int, int, int]] = set()
    d = len(active_stats)
    if d == 0:
        return []
    if d == 1:
        t = _full_alloc(fixed_values, {active_stats[0]: pool})
        return [t] if t != base_tuple else []

    # Project current baseline onto the feasible constrained region so we always probe near baseline
    proj_base = _project_to_bounded_simplex(
        {s: float(base_gear[s]) for s in active_stats},
        active_stats,
        lo,
        hi,
        pool,
    )
    proj_base_tuple = _full_alloc(fixed_values, proj_base)
    if proj_base_tuple != base_tuple:
        candidates.add(proj_base_tuple)

    # 1. Special high-density 1D line segment scan when 2 stats are fixed (d == 2)
    if d == 2:
        sa, sb = active_stats[0], active_stats[1]
        a_min = max(lo[sa], pool - hi[sb])
        a_max = min(hi[sa], pool - lo[sb])
        if a_max <= a_min:
            t = _full_alloc(fixed_values, {sa: a_min, sb: pool - a_min})
            if t != base_tuple:
                candidates.add(t)
        else:
            steps = min(max(18, max_candidates - 2), 36)
            for i in range(steps + 1):
                a_val = int(round(a_min + (a_max - a_min) * i / steps))
                a_val = max(a_min, min(a_max, a_val))
                b_val = pool - a_val
                t = _full_alloc(fixed_values, {sa: a_val, sb: b_val})
                if t != base_tuple:
                    candidates.add(t)
        cand_list = sorted(candidates)
        if len(cand_list) > max_candidates:
            cand_list = _farthest_point_select(cand_list, max_candidates, proj_base_tuple)
        return cand_list

    # 2. Simplex lattice over free_pool = pool - sum(lo) for d == 3 or d == 4
    free_pool = pool - sum(lo.values())
    if d == 3:
        divisions = 8 if max_candidates >= 50 else 6
    else:
        divisions = 6 if max_candidates >= 80 else (5 if max_candidates >= 50 else 4)

    def _gen_compositions(n_dims: int, total_steps: int):
        if n_dims == 1:
            yield (total_steps,)
            return
        for v in range(total_steps + 1):
            for rest in _gen_compositions(n_dims - 1, total_steps - v):
                yield (v,) + rest

    if free_pool > 0:
        for comp in _gen_compositions(d, divisions):
            raw = {
                active_stats[i]: lo[active_stats[i]] + (comp[i] / divisions) * free_pool
                for i in range(d)
            }
            proj = _project_to_bounded_simplex(raw, active_stats, lo, hi, pool)
            t = _full_alloc(fixed_values, proj)
            if t != base_tuple:
                candidates.add(t)

    # 3. Extreme corners prioritizing each active stat
    for s in active_stats:
        raw = {k: float(lo[k]) for k in active_stats}
        raw[s] = float(hi[s])
        proj = _project_to_bounded_simplex(raw, active_stats, lo, hi, pool)
        t = _full_alloc(fixed_values, proj)
        if t != base_tuple:
            candidates.add(t)

    # 4. Pairwise projected-baseline neighborhood probes (±12%, ±25% of pool)
    for sa, sb in itertools.combinations(active_stats, 2):
        for frac in (-0.25, -0.12, 0.12, 0.25):
            delta = pool * frac
            raw = {k: float(proj_base[k]) for k in active_stats}
            raw[sa] += delta
            raw[sb] -= delta
            proj = _project_to_bounded_simplex(raw, active_stats, lo, hi, pool)
            t = _full_alloc(fixed_values, proj)
            if t != base_tuple:
                candidates.add(t)

    cand_list = sorted(candidates)
    if len(cand_list) > max_candidates:
        cand_list = _farthest_point_select(cand_list, max_candidates, proj_base_tuple)
    return cand_list


def generate_stage2_candidates(
    stage1_ranked: list[dict[str, Any]],
    base_gear: dict[str, int],
    fixed_values: dict[str, int],
    active_stats: list[str],
    lo: dict[str, int],
    hi: dict[str, int],
    pool: int,
    n_basins: int,
    max_candidates: int,
) -> list[tuple[int, int, int, int]]:
    """
    Generate Stage 2 local refinement candidates around the top distinct feasible Stage 1 winners.
    """
    base_tuple = (base_gear["crit"], base_gear["haste"], base_gear["mastery"], base_gear["versatility"])
    total_gear = sum(base_gear.values())
    feasible_ranked = [
        row for row in stage1_ranked
        if _alloc_satisfies_bounds(tuple(row["alloc_tuple"]), fixed_values, lo, hi, total_gear)
    ]

    min_sep = max(50, int(pool * (0.04 if len(active_stats) == 2 else 0.06)))
    basins: list[tuple[int, int, int, int]] = []
    for row in feasible_ranked:
        t = tuple(row["alloc_tuple"])
        if not basins:
            basins.append(t)
        elif all(sum(abs(t[i] - b[i]) for i in range(4)) >= min_sep for b in basins):
            basins.append(t)
        if len(basins) >= n_basins:
            break

    candidates: list[tuple[int, int, int, int]] = []
    seen: set[tuple[int, int, int, int]] = {base_tuple}

    def add_pt(t: tuple[int, int, int, int]) -> None:
        if t not in seen:
            seen.add(t)
            candidates.append(t)

    for b in basins:
        add_pt(b)

    # Centroids between top basins
    for b1, b2 in itertools.combinations(basins[:3], 2):
        raw = {
            s: 0.5 * (b1[SECONDARY_STATS.index(s)] + b2[SECONDARY_STATS.index(s)])
            for s in active_stats
        }
        proj = _project_to_bounded_simplex(raw, active_stats, lo, hi, pool)
        add_pt(_full_alloc(fixed_values, proj))

    # Fine pairwise perturbations around top basins (extra-fine for 1D line segment)
    if len(active_stats) == 2:
        step_tiny = max(15, int(round(pool * 0.012)))
        step_small = max(35, int(round(pool * 0.028)))
        step_med = max(70, int(round(pool * 0.055)))
        primary_steps: tuple[int, ...] = (step_tiny, step_small, step_med)
        secondary_steps: tuple[int, ...] = (step_tiny, step_small)
    else:
        step_small = max(25, int(round(pool * 0.025)))
        step_med = max(55, int(round(pool * 0.055)))
        primary_steps = (step_small, step_med)
        secondary_steps = (step_small,)

    for idx_b, b in enumerate(basins):
        b_dict = _alloc_to_dict(b)
        steps = primary_steps if idx_b == 0 else secondary_steps
        for step in steps:
            for sa, sb in itertools.combinations(active_stats, 2):
                for sign in (1, -1):
                    raw = {k: float(b_dict[k]) for k in active_stats}
                    raw[sa] += sign * step
                    raw[sb] -= sign * step
                    proj = _project_to_bounded_simplex(raw, active_stats, lo, hi, pool)
                    add_pt(_full_alloc(fixed_values, proj))
                    if len(candidates) >= max_candidates:
                        return candidates

    return candidates[:max_candidates]


def generate_reforge_plot_points(
    anchor_gear: dict[str, int],
    stat_a: str,
    stat_b: str,
    num_points: int,
) -> list[dict[str, Any]]:
    """
    Generate evenly spaced Stat A <-> Stat B swap points anchored at `anchor_gear`
    (delta = change applied to stat_a; -delta applied to stat_b), strictly conserving sum.
    Always includes delta = 0 (anchor point).
    """
    if stat_a not in SECONDARY_STATS or stat_b not in SECONDARY_STATS or stat_a == stat_b:
        return []

    val_a = anchor_gear[stat_a]
    val_b = anchor_gear[stat_b]
    if val_a + val_b <= 0:
        return []

    # Sweep across the entire feasible swap range [-val_a, +val_b]
    min_d = -val_a
    max_d = val_b
    span = max_d - min_d
    if span <= 0:
        return []

    n = max(5, min(21, num_points))
    raw_deltas: set[int] = {0}
    for i in range(n):
        d_val = int(round(min_d + span * i / (n - 1)))
        d_val = max(min_d, min(max_d, d_val))
        raw_deltas.add(d_val)

    points: list[dict[str, Any]] = []
    for d_val in sorted(raw_deltas):
        alloc = dict(anchor_gear)
        alloc[stat_a] = val_a + d_val
        alloc[stat_b] = val_b - d_val
        points.append({
            "delta": d_val,
            "alloc": alloc,
            "alloc_tuple": (alloc["crit"], alloc["haste"], alloc["mastery"], alloc["versatility"]),
            "is_anchor": d_val == 0,
        })
    return points


def _build_profileset_lines(
    name: str,
    alloc: tuple[int, int, int, int],
    base_gear: dict[str, int],
) -> list[str]:
    deltas = {
        "crit": alloc[0] - base_gear["crit"],
        "haste": alloc[1] - base_gear["haste"],
        "mastery": alloc[2] - base_gear["mastery"],
        "versatility": alloc[3] - base_gear["versatility"],
    }
    assert sum(deltas.values()) == 0, f"Stat conservation violated: {deltas}"
    lines: list[str] = []
    for s in SECONDARY_STATS:
        d = deltas[s]
        if d != 0:
            ek = STAT_META[s]["enchant_key"]
            lines.append(f'profileset."{name}"+={ek}={d}')
    if not lines:
        lines.append(f'profileset."{name}"+=enchant_crit_rating=0')
    return lines


def _format_alloc_label(alloc: tuple[int, int, int, int]) -> str:
    return f"暴击 {alloc[0]} / 急速 {alloc[1]} / 精通 {alloc[2]} / 全能 {alloc[3]}"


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


async def _run_simc_stage(
    *,
    job: Any,
    simc_bin: str,
    simc_path: Path,
    json_path: Path,
    html_path: Path | None,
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

    args = [
        simc_bin,
        str(simc_path),
        f"json2={json_path}",
    ]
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
                if now - last_emit >= 0.15 or not is_prog:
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


def _override_iter_options(base_simc: str, iterations: int, target_error: float) -> str:
    lines = []
    for line in base_simc.splitlines():
        s = line.strip().lower()
        if s.startswith("iterations=") or s.startswith("target_error="):
            continue
        lines.append(line)
    header = [f"iterations={iterations}", f"target_error={target_error}", "profileset_metric=dps"]
    return "\n".join(header) + "\n" + "\n".join(lines) + "\n"


async def run_stat_optimization_job(
    *,
    job: Any,
    simc_bin: str,
    run_dir: Path,
    notify_cb: Callable[[str, dict[str, Any]], None],
    persist_cb: Callable[[Any], None],
) -> None:
    """
    Execute the 2-stage Secondary Stat Optimizer + Reforge Plot inside the standard JobQueueManager.
    """
    t0 = time.time()
    log_path = run_dir / "run.log"
    html_path = run_dir / "report.html"
    raw_log_lines: list[str] = []

    cfg = job.options.get("stat_optimize") or {}
    budget_key = cfg.get("budget", "standard")
    budget = OPTIMIZER_BUDGETS.get(budget_key, OPTIMIZER_BUDGETS["standard"])
    raw_active_stats = cfg.get("active_stats")
    raw_constraints = cfg.get("stat_constraints")
    min_pcts = cfg.get("min_pcts") or {}
    max_pcts = cfg.get("max_pcts") or {}
    enable_reforge = bool(cfg.get("enable_reforge", True))
    reforge_a = cfg.get("reforge_stat_a", "crit")
    reforge_b = cfg.get("reforge_stat_b", "haste")
    if reforge_a not in SECONDARY_STATS:
        reforge_a = "crit"
    if reforge_b not in SECONDARY_STATS or reforge_b == reforge_a:
        reforge_b = "haste" if reforge_a != "haste" else "mastery"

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

    # ---- Stage 0: Probe exact baseline gear & buffed stats ----
    joint_dims_cfg = cfg.get("joint_dimensions") or {}
    from .joint_runner import apply_enchants_and_gems_to_slots, normalize_joint_dimensions

    j_norm = normalize_joint_dimensions(
        flasks=joint_dims_cfg.get("flasks") or [],
        foods=joint_dims_cfg.get("foods") or [],
        potions=joint_dims_cfg.get("potions") or [],
        omnium_sets=joint_dims_cfg.get("omnium_sets") or [],
        gems=joint_dims_cfg.get("gems"),
        enchants=joint_dims_cfg.get("enchants"),
    )
    if j_norm["has_any"] and j_norm["total"] >= 2:
        await _run_joint_stat_optimization(
            job=job,
            simc_bin=simc_bin,
            run_dir=run_dir,
            notify_cb=notify_cb,
            persist_cb=persist_cb,
            budget_key=budget_key,
            budget=budget,
            raw_active_stats=raw_active_stats,
            raw_constraints=raw_constraints,
            min_pcts=min_pcts,
            max_pcts=max_pcts,
            enable_reforge=enable_reforge,
            reforge_a=reforge_a,
            reforge_b=reforge_b,
            j_norm=j_norm,
            emit=emit,
            raw_log_lines=raw_log_lines,
            t0=t0,
        )
        return

    # If user explicitly picked exactly 1 joint combo, apply its overrides to base input
    if j_norm["has_any"] and j_norm["total"] == 1:
        extra_ov: list[str] = []
        eq_payloads = {it["slot"]: it["payload"] for it in (job.parsed_profile or {}).get("equipped", [])}
        ench_list = [ax["choices"][0] for ax in j_norm["enchant_axes"]] if j_norm["enchant_axes"] else []
        gp = j_norm["gem_plans"][0] if j_norm["gem_plans"] else None
        for slot, pl_str in apply_enchants_and_gems_to_slots(
            equipped_payloads=eq_payloads,
            gear_overrides=[],
            enchant_choices=ench_list,
            gem_plan=gp,
        ):
            extra_ov.append(f"{slot}={pl_str}")
        if j_norm["omnium"]:
            extra_ov.append(f"omnium_talents={j_norm['omnium'][0]['omnium_talents']}")
        if j_norm["flasks"]:
            extra_ov.append(f"flask={j_norm['flasks'][0]}")
        if j_norm["foods"]:
            extra_ov.append(f"food={j_norm['foods'][0]}")
        if j_norm["potions"]:
            extra_ov.append(f"potion={j_norm['potions'][0]}")
        if extra_ov:
            job.simc_input = job.simc_input.rstrip() + "\n" + "\n".join(extra_ov) + "\n"

    emit(3.0, "阶段 0/3 · 读取当前装等真实四绿字与面板百分比...", "[StatOptimizer] 正在探测当前装备基础绿字与满 Buff 面板属性...")
    inspect = await inspect_character_secondary_stats(job.simc_input, simc_bin=simc_bin)
    if job._cancel_requested:
        return

    base_gear = inspect["gear_ratings"]
    total_gear = inspect["total_gear_rating"]
    consumable_bonus = inspect["consumable_bonus"]
    base_tuple = (base_gear["crit"], base_gear["haste"], base_gear["mastery"], base_gear["versatility"])

    constraints = _parse_stat_constraints(base_gear, raw_active_stats, raw_constraints)
    bounds = _compute_bounds(base_gear, constraints, min_pcts, max_pcts)
    fixed_values: dict[str, int] = bounds["fixed_values"]
    active_stats: list[str] = bounds["free_stats"]
    pool: int = bounds["remaining_pool"]
    sum_fixed: int = bounds["sum_fixed"]
    lo: dict[str, int] = bounds["lo"]
    hi: dict[str, int] = bounds["hi"]
    exact_alloc: tuple[int, int, int, int] | None = bounds["exact_alloc"]
    baseline_satisfies = _alloc_satisfies_bounds(base_tuple, fixed_values, lo, hi, total_gear)

    fixed_summary_txt = "、".join(
        f"{STAT_META[s]['zh']}={v}" for s, v in fixed_values.items()
    ) if fixed_values else "无固定项"
    emit(
        7.0,
        f"阶段 0/3 完成 · 总绿字 {total_gear}（已固定 {sum_fixed} / 剩余可分配 {pool}）",
        f"[StatOptimizer] 装备总绿字 S_gear={total_gear}，固定约束=({fixed_summary_txt})，剩余可分配={pool}，自由属性={active_stats}",
    )

    stage1_cands: list[tuple[int, int, int, int]] = []
    stage2_cands: list[tuple[int, int, int, int]] = []

    if exact_alloc is not None:
        # 0 or 1 free stat: exact unique allocation, skip Stage 1 grid search and evaluate at high precision!
        if exact_alloc != base_tuple:
            stage2_cands = [exact_alloc]
        emit(
            48.0,
            f"确定配比模式 · 唯一目标配比已锁定（{_format_alloc_label(exact_alloc)}），直接进入高精度测算...",
            f"[StatOptimizer] 剩余自由属性 {len(active_stats)} 项，唯一目标配比={_format_alloc_label(exact_alloc)}，跳过阶段 1 网格探索直接高精度测算",
        )
    else:
        # ---- Stage 1: Global Simplex / 1D Segment Exploration ----
        stage1_cands = generate_stage1_candidates(
            base_gear=base_gear,
            fixed_values=fixed_values,
            active_stats=active_stats,
            lo=lo,
            hi=hi,
            pool=pool,
            max_candidates=budget["stage1_max_candidates"],
        )
        stage1_map: dict[str, tuple[int, int, int, int]] = {}
        ps_lines_1: list[str] = []
        for idx, alloc in enumerate(stage1_cands, start=1):
            ps_name = f"S1_{idx:03d}"
            stage1_map[ps_name] = alloc
            ps_lines_1.extend(_build_profileset_lines(ps_name, alloc, base_gear))

        stage1_simc = _override_iter_options(
            job.simc_input,
            iterations=budget["stage1_iterations"],
            target_error=budget["stage1_target_error"],
        ) + "\n" + "\n".join(ps_lines_1) + "\n"
        stage1_in = run_dir / "stage1.simc"
        stage1_json = run_dir / "stage1.json"
        stage1_in.write_text(stage1_simc, encoding="utf-8")

        dim_desc = "一维线段高密度扫描" if len(active_stats) == 2 else f"{len(active_stats)} 维绿字全局探索"
        emit(
            9.0,
            f"阶段 1/2 · {dim_desc}（{len(stage1_cands)} 组候选）...",
            f"[StatOptimizer] 启动阶段 1 {dim_desc}：{len(stage1_cands)} 组候选配比，目标误差 {budget['stage1_target_error']}% / 上限 {budget['stage1_iterations']} 迭代",
        )

        s1_data = await _run_simc_stage(
            job=job,
            simc_bin=simc_bin,
            simc_path=stage1_in,
            json_path=stage1_json,
            html_path=None,
            run_dir=run_dir,
            stage_label=f"阶段 1/2 {dim_desc} ({len(stage1_cands)} 组)",
            pct_start=10.0,
            pct_end=48.0,
            notify_cb=notify_cb,
            raw_log_lines=raw_log_lines,
        )
        if job._cancel_requested:
            return

        s1_base_dps = float(s1_data["sim"]["players"][0]["collected_data"]["dps"]["mean"])
        s1_ranked: list[dict[str, Any]] = []
        if baseline_satisfies:
            s1_ranked.append({"name": "BASELINE", "alloc_tuple": base_tuple, "mean": s1_base_dps, "is_baseline": True})
        for ps in s1_data.get("sim", {}).get("profilesets", {}).get("results", []):
            nm = ps.get("name", "")
            if nm in stage1_map:
                s1_ranked.append({
                    "name": nm,
                    "alloc_tuple": stage1_map[nm],
                    "mean": float(ps.get("mean", 0.0)),
                    "is_baseline": False,
                })
        s1_ranked.sort(key=lambda x: x["mean"], reverse=True)
        s1_best = s1_ranked[0] if s1_ranked else {"mean": s1_base_dps, "alloc_tuple": base_tuple}
        emit(
            49.0,
            f"阶段 1 完成 · 暂定最优 {s1_best['mean']:.0f} DPS（{_format_alloc_label(s1_best['alloc_tuple'])}）",
            f"[StatOptimizer] 阶段 1 完成：基线 {s1_base_dps:.1f} DPS，约束内 Top1 {s1_best['mean']:.1f} DPS ({_format_alloc_label(s1_best['alloc_tuple'])})",
        )

        stage2_cands = generate_stage2_candidates(
            stage1_ranked=s1_ranked,
            base_gear=base_gear,
            fixed_values=fixed_values,
            active_stats=active_stats,
            lo=lo,
            hi=hi,
            pool=pool,
            n_basins=budget["stage2_basins"],
            max_candidates=budget["stage2_max_candidates"],
        )

    # ---- Stage 2: Local Refinement / Exact Evaluation + Reforge Plot ----
    reforge_pts = (
        generate_reforge_plot_points(base_gear, reforge_a, reforge_b, budget["reforge_points"])
        if enable_reforge
        else []
    )

    stage2_map: dict[str, tuple[int, int, int, int]] = {}
    reforge_map: dict[str, dict[str, Any]] = {}
    ps_lines_2: list[str] = []

    for idx, alloc in enumerate(stage2_cands, start=1):
        ps_name = f"S2_{idx:03d}"
        stage2_map[ps_name] = alloc
        ps_lines_2.extend(_build_profileset_lines(ps_name, alloc, base_gear))

    for idx, pt in enumerate(reforge_pts, start=1):
        if pt["is_anchor"]:
            continue
        ps_name = f"RF_{idx:03d}"
        reforge_map[ps_name] = pt
        ps_lines_2.extend(_build_profileset_lines(ps_name, pt["alloc_tuple"], base_gear))

    total_s2_sets = len(stage2_map) + len(reforge_map)
    stage2_simc = _override_iter_options(
        job.simc_input,
        iterations=budget["stage2_iterations"],
        target_error=budget["stage2_target_error"],
    ) + "\n" + "\n".join(ps_lines_2) + "\n"
    stage2_in = run_dir / "stage2.simc"
    stage2_json = run_dir / "stage2.json"
    stage2_in.write_text(stage2_simc, encoding="utf-8")

    s2_desc = (
        f"精确配比高精度测算 ({len(stage2_map)} 组)"
        if exact_alloc is not None
        else f"局部精细寻优 ({len(stage2_map)} 组)"
    )
    emit(
        51.0,
        f"阶段 2/2 · {s2_desc} + 互换曲线 ({len(reforge_map)} 点)...",
        f"[StatOptimizer] 启动阶段 2：共 {total_s2_sets} 组高精度 profileset，目标误差 {budget['stage2_target_error']}% / 上限 {budget['stage2_iterations']} 迭代",
    )

    s2_data = await _run_simc_stage(
        job=job,
        simc_bin=simc_bin,
        simc_path=stage2_in,
        json_path=stage2_json,
        html_path=html_path,
        run_dir=run_dir,
        stage_label=f"阶段 2/2 {s2_desc} ({total_s2_sets} 组)",
        pct_start=52.0,
        pct_end=94.0,
        notify_cb=notify_cb,
        raw_log_lines=raw_log_lines,
    )
    if job._cancel_requested:
        return

    pl = s2_data["sim"]["players"][0]
    cd = pl["collected_data"]
    dps_data = cd["dps"]
    baseline_dps = float(dps_data.get("mean", 0.0))
    baseline_min = float(dps_data.get("min", 0.0))
    baseline_max = float(dps_data.get("max", 0.0))
    baseline_std = float(dps_data.get("std_dev", 0.0))
    baseline_err = float(dps_data.get("mean_std_dev", 0.0)) * 1.96
    iterations_run = int(dps_data.get("count", 0))
    fight_len = float(cd.get("fight_length", {}).get("mean", 0.0))

    # Build top allocations ranking (Baseline + Stage 2 feasible candidates)
    opt_rows: list[dict[str, Any]] = []
    seen_allocs: set[tuple[int, int, int, int]] = set()

    def make_row(
        alloc: tuple[int, int, int, int],
        mean_val: float,
        err_val: float,
        iters: int,
        is_baseline: bool,
    ) -> dict[str, Any]:
        ad = _alloc_to_dict(alloc)
        delta_dps = mean_val - baseline_dps
        delta_pct = (delta_dps / baseline_dps * 100.0) if baseline_dps > 0 else 0.0
        deltas = {s: ad[s] - base_gear[s] for s in SECONDARY_STATS}
        ratios = {s: round((ad[s] / total_gear * 100.0) if total_gear > 0 else 0.0, 1) for s in SECONDARY_STATS}
        satisfies = _alloc_satisfies_bounds(alloc, fixed_values, lo, hi, total_gear)
        base_name = (
            "当前装备配比 (基线 Baseline)"
            if satisfies
            else "当前装备配比 (基线 · 不含本次固定约束)"
        )
        return {
            "name": base_name if is_baseline else _format_alloc_label(alloc),
            "is_baseline": is_baseline,
            "satisfies_constraints": satisfies,
            "alloc": ad,
            "deltas": deltas,
            "ratios": ratios,
            "total_gear_rating": sum(ad.values()),
            "mean": round(mean_val, 1),
            "mean_error": round(err_val, 1),
            "delta_dps": round(delta_dps, 1),
            "delta_pct": round(delta_pct, 2),
            "iterations": iters,
        }

    opt_rows.append(make_row(base_tuple, baseline_dps, baseline_err, iterations_run, True))
    seen_allocs.add(base_tuple)

    reforge_results: list[dict[str, Any]] = []
    if reforge_pts:
        reforge_results.append({
            "delta": 0,
            "is_anchor": True,
            "stat_a_rating": base_gear[reforge_a],
            "stat_b_rating": base_gear[reforge_b],
            "dps": round(baseline_dps, 1),
            "delta_dps": 0.0,
            "delta_pct": 0.0,
            "mean_error": round(baseline_err, 1),
        })

    for ps in s2_data.get("sim", {}).get("profilesets", {}).get("results", []):
        nm = ps.get("name", "")
        mean_val = float(ps.get("mean", 0.0))
        err_val = float(ps.get("mean_error", 0.0))
        iters = int(ps.get("iterations", 0))

        if nm in stage2_map:
            alloc = stage2_map[nm]
            if alloc not in seen_allocs:
                seen_allocs.add(alloc)
                opt_rows.append(make_row(alloc, mean_val, err_val, iters, False))
        elif nm in reforge_map:
            pt = reforge_map[nm]
            d_dps = mean_val - baseline_dps
            d_pct = (d_dps / baseline_dps * 100.0) if baseline_dps > 0 else 0.0
            reforge_results.append({
                "delta": pt["delta"],
                "is_anchor": False,
                "stat_a_rating": pt["alloc"][reforge_a],
                "stat_b_rating": pt["alloc"][reforge_b],
                "dps": round(mean_val, 1),
                "delta_dps": round(d_dps, 1),
                "delta_pct": round(d_pct, 2),
                "mean_error": round(err_val, 1),
            })

    # Strictly select best_row from feasible candidates satisfying all user constraints
    feasible_rows = [r for r in opt_rows if r["satisfies_constraints"]]
    feasible_rows.sort(key=lambda r: r["mean"], reverse=True)
    infeasible_rows = [r for r in opt_rows if not r["satisfies_constraints"]]
    infeasible_rows.sort(key=lambda r: r["mean"], reverse=True)

    ordered_rows = feasible_rows + infeasible_rows
    for rank_i, row in enumerate(ordered_rows, start=1):
        row["rank"] = rank_i
    reforge_results.sort(key=lambda p: p["delta"])

    best_row = feasible_rows[0] if feasible_rows else ordered_rows[0]
    best_alloc = best_row["alloc"]
    best_deltas = best_row["deltas"]

    # ---- Stage 3: Probe exact in-game buffed panel % of the winning allocation ----
    emit(95.0, "阶段 3/3 · 校验最优配比真实满 Buff 面板百分比（含递减 DR）...")
    opt_probe_extra = "\n".join(
        f"{STAT_META[s]['enchant_key']}={best_deltas[s]}"
        for s in SECONDARY_STATS
        if best_deltas[s] != 0
    )
    opt_probe_json = await _run_probe_sim(
        simc_bin,
        job.simc_input + "\n" + opt_probe_extra + "\n",
        run_dir,
        "probe_optimal",
    )
    opt_buffed = _extract_stats_from_json(opt_probe_json)

    # Verify strict conservation!
    gear_conservation_delta = sum(best_alloc.values()) - total_gear
    buffed_conservation_delta = opt_buffed["total_rating"] - inspect["total_buffed_rating"]

    # Build side-by-side stat comparison cards
    stat_comparison: list[dict[str, Any]] = []
    for s in SECONDARY_STATS:
        meta = STAT_META[s]
        c = constraints[s]
        cur_g = base_gear[s]
        opt_g = best_alloc[s]
        stat_comparison.append({
            "key": s,
            "zh": meta["zh"],
            "en": meta["en"],
            "color": meta["color"],
            "locked": c["mode"] == "fixed",
            "constraint_mode": c["mode"],
            "constraint_value": c["value"],
            "constraint_label": c["label"],
            "current_gear": cur_g,
            "optimal_gear": opt_g,
            "delta_gear": opt_g - cur_g,
            "current_ratio": round((cur_g / total_gear * 100.0) if total_gear > 0 else 0.0, 1),
            "optimal_ratio": round((opt_g / total_gear * 100.0) if total_gear > 0 else 0.0, 1),
            "consumable_bonus": consumable_bonus[s],
            "current_buffed": inspect["buffed_ratings"][s],
            "optimal_buffed": opt_buffed["ratings"][s],
            "current_pct": inspect["buffed_pcts"][s],
            "optimal_pct": opt_buffed["pcts"][s],
            "delta_pct_panel": round(opt_buffed["pcts"][s] - inspect["buffed_pcts"][s], 2),
        })

    # Ability breakdown from Stage 2 baseline
    abilities: list[dict[str, Any]] = []
    for st in pl.get("stats", []):
        if st.get("type") != "damage":
            continue
        p_dps = float(st.get("portion_dps", 0.0))
        if p_dps <= 0:
            continue
        abilities.append({
            "name": st.get("spell_name") or st.get("name", "Unknown"),
            "dps": round(p_dps, 1),
            "portion_pct": round(float(st.get("portion_amount", 0.0)) * 100.0, 2),
            "num_executes": round(float(st.get("num_executes", {}).get("mean", 0.0)), 1),
        })
    abilities.sort(key=lambda x: x["dps"], reverse=True)
    abilities = abilities[:10]

    wall_total = round(time.time() - t0, 2)
    live_dbc = s2_data.get("sim", {}).get("options", {}).get("dbc", {}).get("Live", {})

    winner_alloc_str = (
        f"暴击 {best_alloc['crit']} / 急速 {best_alloc['haste']} / "
        f"精通 {best_alloc['mastery']} / 全能 {best_alloc['versatility']}"
    )
    constraint_tags = [
        f"{STAT_META[s]['zh']}：{constraints[s]['label']}"
        for s in SECONDARY_STATS
        if constraints[s]["mode"] != "free"
    ]
    winner_sub = (
        f"约束条件：{' · '.join(constraint_tags)} | 装备总绿字严格守恒 {total_gear} (Δ={gear_conservation_delta})"
        if constraint_tags
        else f"四项自由分配 | 装备总绿字严格守恒 {total_gear} (Δ={gear_conservation_delta})"
    )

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
        "best_dps": best_row["mean"],
        "winner_summary": {
            "category": "stat_optimize",
            "title": winner_alloc_str,
            "subtitle": winner_sub,
            "dps": best_row["mean"],
            "delta_dps": best_row["delta_dps"],
            "delta_pct": best_row["delta_pct"],
            "is_baseline": bool(best_row["is_baseline"]),
        },
        "rankings": [],
        "stat_weights": [],
        "pawn_string": "",
        "abilities": abilities,
        "engine_meta": {
            "simc_version": s2_data.get("version", ""),
            "git_revision": s2_data.get("git_revision", ""),
            "wow_version": live_dbc.get("wow_version", ""),
            "hotfix_date": live_dbc.get("hotfix_date", ""),
        },
        "stat_optimizer": {
            "budget": budget_key,
            "budget_label": budget["label"],
            "active_stats": active_stats,
            "free_stats": active_stats,
            "constraints": constraints,
            "fixed_values": fixed_values,
            "fixed_total_rating": sum_fixed,
            "remaining_pool_rating": pool,
            "exact_mode": exact_alloc is not None,
            "baseline_satisfies_constraints": baseline_satisfies,
            "total_gear_rating": total_gear,
            "total_buffed_rating": inspect["total_buffed_rating"],
            "optimal_total_gear_rating": sum(best_alloc.values()),
            "optimal_total_buffed_rating": opt_buffed["total_rating"],
            "conservation_verified": (gear_conservation_delta == 0 and buffed_conservation_delta == 0),
            "gear_conservation_delta": gear_conservation_delta,
            "buffed_conservation_delta": buffed_conservation_delta,
            "stage1_evaluated": len(stage1_cands),
            "stage2_evaluated": len(stage2_map),
            "best": {
                "dps": best_row["mean"],
                "delta_dps": best_row["delta_dps"],
                "delta_pct": best_row["delta_pct"],
                "mean_error": best_row["mean_error"],
                "alloc": best_alloc,
                "deltas": best_deltas,
                "is_current_optimal": bool(best_row["is_baseline"]),
            },
            "comparison": stat_comparison,
            "top_allocations": ordered_rows[:12],
            "reforge_plot": {
                "enabled": bool(reforge_results),
                "stat_a": reforge_a,
                "stat_b": reforge_b,
                "stat_a_zh": STAT_META[reforge_a]["zh"],
                "stat_b_zh": STAT_META[reforge_b]["zh"],
                "points": reforge_results,
            },
            "active_consumables": inspect["active_consumables"],
        },
    }

    log_path.write_text("\n".join(raw_log_lines), encoding="utf-8")
    job.result = result
    job.has_html_report = html_path.is_file()
    job.progress = 100.0
    job.status = "completed"
    job.stage = "最优属性分配完成"
    job.finished_at = time.time()
    persist_cb(job)
    notify_cb(job.run_id, {"type": "done", "job": job.to_summary()})


JOINT_OPTIMIZER_BUDGETS: dict[str, dict[str, Any]] = {
    "fast": {
        "screen_top_k": 12,
        "stage1_total_cap": 96,
        "stage1_iterations": 400,
        "stage1_target_error": 0.55,
        "top_combos": 4,
        "stage2_per_combo": 8,
        "stage2_iterations": 1500,
        "stage2_target_error": 0.25,
        "reforge_points": 9,
    },
    "standard": {
        "screen_top_k": 14,
        "stage1_total_cap": 144,
        "stage1_iterations": 600,
        "stage1_target_error": 0.45,
        "top_combos": 5,
        "stage2_per_combo": 10,
        "stage2_iterations": 3000,
        "stage2_target_error": 0.16,
        "reforge_points": 11,
    },
    "fine": {
        "screen_top_k": STAT_OPT_SCREEN_TOP_K,
        "stage1_total_cap": 200,
        "stage1_iterations": 900,
        "stage1_target_error": 0.35,
        "top_combos": 6,
        "stage2_per_combo": 14,
        "stage2_iterations": 6000,
        "stage2_target_error": 0.12,
        "reforge_points": 13,
    },
}


def _build_joint_profileset_lines(
    name: str,
    overrides: list[tuple[str, str]],
    alloc: tuple[int, int, int, int],
    base_gear: dict[str, int],
) -> list[str]:
    deltas = {
        "crit": alloc[0] - base_gear["crit"],
        "haste": alloc[1] - base_gear["haste"],
        "mastery": alloc[2] - base_gear["mastery"],
        "versatility": alloc[3] - base_gear["versatility"],
    }
    assert sum(deltas.values()) == 0, f"Stat conservation violated: {deltas}"
    lines: list[str] = []
    for k, v in overrides:
        lines.append(f'profileset."{name}"+={k}={v}')
    for s in SECONDARY_STATS:
        d = deltas[s]
        if d != 0:
            ek = STAT_META[s]["enchant_key"]
            lines.append(f'profileset."{name}"+={ek}={d}')
    if not lines:
        lines.append(f'profileset."{name}"+=enchant_crit_rating=0')
    return lines


def _generate_combo_aware_stage1_candidates(
    *,
    base_gear: dict[str, int],
    fixed_values: dict[str, int],
    active_stats: list[str],
    lo: dict[str, int],
    hi: dict[str, int],
    pool: int,
    max_candidates: int,
    combo_stat_bias: dict[str, int],
) -> list[tuple[int, int, int, int]]:
    """
    Generate representative constrained gear stat allocations for one
    (Omnium, Flask, Food, Potion) combination, ALWAYS including the projected
    baseline and DR-compensated shift points tailored to that combo's stat bias.
    """
    d = len(active_stats)
    if d == 0:
        return [
            (
                fixed_values["crit"],
                fixed_values["haste"],
                fixed_values["mastery"],
                fixed_values["versatility"],
            )
        ]
    if d == 1:
        return [_full_alloc(fixed_values, {active_stats[0]: pool})]

    proj_base = _project_to_bounded_simplex(
        {s: float(base_gear[s]) for s in active_stats},
        active_stats,
        lo,
        hi,
        pool,
    )
    proj_base_tuple = _full_alloc(fixed_values, proj_base)

    # Start with standard lattice / segment candidates
    raw_cands = set(
        generate_stage1_candidates(
            base_gear=base_gear,
            fixed_values=fixed_values,
            active_stats=active_stats,
            lo=lo,
            hi=hi,
            pool=pool,
            max_candidates=max(max_candidates + 6, 16),
        )
    )
    raw_cands.add(proj_base_tuple)

    # Add uniform balanced allocation across free stats
    avg_val = pool / d
    uni_proj = _project_to_bounded_simplex(
        {s: avg_val for s in active_stats}, active_stats, lo, hi, pool
    )
    raw_cands.add(_full_alloc(fixed_values, uni_proj))

    # Inject DR-compensated shifts for stats boosted by this combo's flask/food/omnium
    biased_free = [s for s in active_stats if combo_stat_bias.get(s, 0) > 0]
    if biased_free and d >= 2:
        for bs in biased_free:
            shift_amt = float(combo_stat_bias[bs])
            other_free = [s for s in active_stats if s != bs]
            # Compensate from projected baseline: reduce boosted stat, distribute to others
            raw = {s: float(proj_base[s]) for s in active_stats}
            raw[bs] -= shift_amt
            for os_key in other_free:
                raw[os_key] += shift_amt / len(other_free)
            p1 = _project_to_bounded_simplex(raw, active_stats, lo, hi, pool)
            raw_cands.add(_full_alloc(fixed_values, p1))

            # Also compensate from balanced allocation
            raw2 = {s: avg_val for s in active_stats}
            raw2[bs] -= shift_amt * 0.85
            for os_key in other_free:
                raw2[os_key] += (shift_amt * 0.85) / len(other_free)
            p2 = _project_to_bounded_simplex(raw2, active_stats, lo, hi, pool)
            raw_cands.add(_full_alloc(fixed_values, p2))

    # Pin proj_base_tuple and select remaining via farthest-point diversity
    others = sorted(raw_cands - {proj_base_tuple})
    if len(others) > max(0, max_candidates - 1):
        others = _farthest_point_select(others, max(1, max_candidates - 1), proj_base_tuple)
    return [proj_base_tuple] + others


async def _run_joint_stat_optimization(
    *,
    job: Any,
    simc_bin: str,
    run_dir: Path,
    notify_cb: Callable[[str, dict[str, Any]], None],
    persist_cb: Callable[[Any], None],
    budget_key: str,
    budget: dict[str, Any],
    raw_active_stats: list[str] | None,
    raw_constraints: dict[str, Any] | None,
    min_pcts: dict[str, float],
    max_pcts: dict[str, float],
    enable_reforge: bool,
    reforge_a: str,
    reforge_b: str,
    j_norm: dict[str, Any],
    emit: Callable[[float, str, str | None], None],
    raw_log_lines: list[str],
    t0: float,
) -> None:
    """
    Joint Multi-Combo Secondary Stat Optimization:
      Stage 0: Probe pure gear ratings & validate 3-mode per-stat constraints.
      Stage 1: Batched multi-combo global exploration (all K combos × M constrained
               representative gear allocations in ONE SimC profileset run).
      Stage 2: Local refinement on Top N winning combos + anchored precision evaluation
               for all K combos + Reforge Plot on Champion combo (with report.html).
      Stage 3: Ultra-fast multi-copy probe for 100% accurate full-buff panel stats & DR
               across all K combos' winning gear allocations.
    """
    from .gamedata import (
        describe_omnium_talents,
        get_consumable_item,
        get_consumable_label,
        get_consumable_short_label,
    )
    from .joint_runner import apply_enchants_and_gems_to_slots, probe_joint_buffed_stats

    log_path = run_dir / "run.log"
    html_path = run_dir / "report.html"
    j_budget = JOINT_OPTIMIZER_BUDGETS.get(budget_key, JOINT_OPTIMIZER_BUDGETS["standard"])

    equipped_payloads: dict[str, str] = {
        it["slot"]: it["payload"] for it in (job.parsed_profile or {}).get("equipped", [])
    }

    # Build Cartesian list of K (enchants, gems, omnium, flask, food, potion) combos
    ax_ench_tuples = (
        list(itertools.product(*[ax["choices"] for ax in j_norm["enchant_axes"]]))
        if j_norm["enchant_axes"]
        else [()]
    )
    ax_gem = j_norm["gem_plans"] if j_norm["gem_plans"] else [None]
    ax_om = j_norm["omnium"] if j_norm["omnium"] else [None]
    ax_fl = j_norm["flasks"] if j_norm["flasks"] else [None]
    ax_fd = j_norm["foods"] if j_norm["foods"] else [None]
    ax_pot = j_norm["potions"] if j_norm["potions"] else [None]

    combos: list[dict[str, Any]] = []
    for idx, (ench_t, gp, om, fl, fd, pot) in enumerate(
        itertools.product(ax_ench_tuples, ax_gem, ax_om, ax_fl, ax_fd, ax_pot),
        start=1,
    ):
        ench_list = list(ench_t)
        slot_ov = apply_enchants_and_gems_to_slots(
            equipped_payloads=equipped_payloads,
            gear_overrides=[],
            enchant_choices=ench_list,
            gem_plan=gp,
        )
        overrides: list[tuple[str, str]] = list(slot_ov)
        name_parts: list[str] = []
        stat_bias: dict[str, int] = {s: 0 for s in SECONDARY_STATS}

        enchant_label = None
        enchant_short = None
        if ench_list:
            enchant_label = " / ".join(e["label_zh"] for e in ench_list)
            enchant_short = " / ".join(e["short_zh"] for e in ench_list)
            name_parts.append(enchant_short)
            for e in ench_list:
                if e.get("stat") in stat_bias and e.get("amount"):
                    stat_bias[e["stat"]] += int(e["amount"]) * len(e.get("target_slots") or [1])

        gem_label = None
        gem_short = None
        if gp is not None:
            gem_label = gp["label"]
            gem_short = gp["short"]
            name_parts.append(gem_short)
            for sk, sv in (gp.get("stat_bias") or {}).items():
                if sk in stat_bias:
                    stat_bias[sk] += int(sv)

        if om is not None:
            overrides.append(("omnium_talents", om["omnium_talents"]))
            name_parts.append(om["name"])
            sr = om["desc"].get("stat_rune")
            if sr and sr.get("stat") in stat_bias:
                stat_bias[sr["stat"]] += 120
        if fl is not None:
            overrides.append(("flask", fl))
            name_parts.append(get_consumable_short_label("flask", fl))
            fl_item = get_consumable_item("flask", fl)
            if fl_item and fl_item.get("stat") in stat_bias:
                stat_bias[fl_item["stat"]] += 165
        if fd is not None:
            overrides.append(("food", fd))
            name_parts.append(get_consumable_short_label("food", fd))
            fd_item = get_consumable_item("food", fd)
            if fd_item and fd_item.get("stat") in stat_bias:
                stat_bias[fd_item["stat"]] += 58
        if pot is not None:
            overrides.append(("potion", pot))
            name_parts.append(get_consumable_short_label("potion", pot))

        combos.append({
            "idx": idx - 1,
            "id": f"JC_{idx:04d}",
            "name": " + ".join(name_parts) if name_parts else f"搭配 #{idx}",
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
            "stat_bias": stat_bias,
        })

    K = len(combos)
    joint_formula = j_norm["formula"]

    # ---- Stage 0: Probe exact baseline pure gear & buffed stats ----
    emit(
        3.0,
        f"阶段 0/3 · 读取装备基准四绿字（联合寻优 {joint_formula}）...",
        f"[JointStatOpt] 启动联合绿字寻优：{joint_formula}，探测基准装备绿字...",
    )
    inspect = await inspect_character_secondary_stats(job.simc_input, simc_bin=simc_bin)
    if job._cancel_requested:
        return

    base_gear = inspect["gear_ratings"]
    total_gear = inspect["total_gear_rating"]
    base_tuple = (base_gear["crit"], base_gear["haste"], base_gear["mastery"], base_gear["versatility"])

    constraints = _parse_stat_constraints(base_gear, raw_active_stats, raw_constraints)
    bounds = _compute_bounds(base_gear, constraints, min_pcts, max_pcts)
    fixed_values: dict[str, int] = bounds["fixed_values"]
    active_stats: list[str] = bounds["free_stats"]
    pool: int = bounds["remaining_pool"]
    sum_fixed: int = bounds["sum_fixed"]
    lo: dict[str, int] = bounds["lo"]
    hi: dict[str, int] = bounds["hi"]
    exact_alloc: tuple[int, int, int, int] | None = bounds["exact_alloc"]
    baseline_satisfies = _alloc_satisfies_bounds(base_tuple, fixed_values, lo, hi, total_gear)

    use_combo_screening = K > STAT_OPT_SCREEN_THRESHOLD
    stage0_screen_evaluated = 0
    stage0_batches = 0

    fixed_summary_txt = "、".join(
        f"{STAT_META[s]['zh']}={v}" for s, v in fixed_values.items()
    ) if fixed_values else "无固定项"
    emit(
        7.0,
        f"阶段 0/3 完成 · 总绿字 {total_gear}（固定 {sum_fixed} / 可分配 {pool}）· {K} 组搭配{'三阶段智能联合寻优' if use_combo_screening else '联合探索'}",
        f"[JointStatOpt] S_gear={total_gear}，约束=({fixed_summary_txt})，剩余可分配={pool}，搭配数 K={K}，启用海选={use_combo_screening}",
    )

    # Compute constrained projected baseline (strictly satisfying fixed_values, [lo, hi], sum == total_gear)
    if exact_alloc is not None:
        proj_base_tuple = exact_alloc
    else:
        proj_base = _project_to_bounded_simplex(
            {s: float(base_gear[s]) for s in active_stats},
            active_stats,
            lo,
            hi,
            pool,
        )
        proj_base_tuple = _full_alloc(fixed_values, proj_base)

    # ---- Optional Stage 1/3 (for K > 24, up to 2000): Sharded Rapid Combo Screening ----
    screened_cis: list[int] = list(range(K))
    s0_best_by_combo: dict[int, dict[str, Any]] = {}

    if use_combo_screening:
        s0_entries: list[tuple[str, int, tuple[int, int, int, int], list[tuple[str, str]]]] = []
        pts_per_combo = 1 if (exact_alloc is not None or K > 80 or len(active_stats) < 2) else 2
        avg_val = pool / max(1, len(active_stats)) if active_stats else 0.0

        for ci, combo in enumerate(combos):
            alloc_list = [proj_base_tuple]
            if pts_per_combo == 2:
                # Add a second DR-compensated / balanced feasible point tailored to this combo
                biased_free = [s for s in active_stats if combo["stat_bias"].get(s, 0) > 0]
                if biased_free:
                    bs = max(biased_free, key=lambda s: combo["stat_bias"].get(s, 0))
                    shift_amt = float(combo["stat_bias"][bs])
                    other_free = [s for s in active_stats if s != bs]
                    raw = {s: float(proj_base_tuple[SECONDARY_STATS.index(s)]) for s in active_stats}
                    raw[bs] -= shift_amt
                    for os_key in other_free:
                        raw[os_key] += shift_amt / len(other_free)
                    p_alt = _full_alloc(fixed_values, _project_to_bounded_simplex(raw, active_stats, lo, hi, pool))
                else:
                    p_alt = _full_alloc(
                        fixed_values,
                        _project_to_bounded_simplex({s: avg_val for s in active_stats}, active_stats, lo, hi, pool),
                    )
                if p_alt != proj_base_tuple:
                    alloc_list.append(p_alt)

            for ai, alloc in enumerate(alloc_list, start=1):
                ps_name = f"J0_{ci:04d}_{ai:02d}"
                s0_entries.append((ps_name, ci, alloc, combo["overrides"]))

        stage0_screen_evaluated = len(s0_entries)
        batch_size = SMART_SCREEN_BATCH_SIZE
        s0_batches = [s0_entries[i : i + batch_size] for i in range(0, stage0_screen_evaluated, batch_size)]
        stage0_batches = len(s0_batches)

        if stage0_screen_evaluated > 800:
            s0_iters, s0_te = 220, 0.85
        elif stage0_screen_evaluated > 300:
            s0_iters, s0_te = 280, 0.75
        else:
            s0_iters, s0_te = 360, 0.65

        emit(
            8.0,
            f"阶段 1/3 搭配海选 · 共 {K} 组搭配 ({stage0_screen_evaluated} 候选)，分 {stage0_batches} 批极速初筛...",
            f"[JointStatOpt] 搭配数 {K} > {STAT_OPT_SCREEN_THRESHOLD}，自动启用三阶段联合优化：阶段 1 分 {stage0_batches} 批极速海选全部 {K} 组搭配（{stage0_screen_evaluated} 候选，iterations={s0_iters}, target_error={s0_te}%）",
        )

        s0_scores: dict[int, tuple[float, tuple[int, int, int, int]]] = {}
        done_s0 = 0
        s0_pct_span = 28.0  # 8% -> 36%

        for b_idx, batch in enumerate(s0_batches, start=1):
            if job._cancel_requested:
                return
            b_pct_start = 8.0 + s0_pct_span * ((b_idx - 1) / stage0_batches)
            b_pct_end = 8.0 + s0_pct_span * (b_idx / stage0_batches)
            ps_lines_0: list[str] = []
            b_map: dict[str, tuple[int, tuple[int, int, int, int]]] = {}
            for ps_name, ci, alloc, ov in batch:
                b_map[ps_name] = (ci, alloc)
                ps_lines_0.extend(_build_joint_profileset_lines(ps_name, ov, alloc, base_gear))

            b_simc = _override_iter_options(
                job.simc_input,
                iterations=s0_iters,
                target_error=s0_te,
            ) + "\n" + "\n".join(ps_lines_0) + "\n"
            b_in = run_dir / f"stage0_screen_batch_{b_idx:02d}.simc"
            b_json = run_dir / f"stage0_screen_batch_{b_idx:02d}.json"
            b_in.write_text(b_simc, encoding="utf-8")

            next_done = done_s0 + len(batch)
            b_label = f"阶段 1/3 搭配海选：第 {b_idx}/{stage0_batches} 批 ({next_done}/{stage0_screen_evaluated} 候选 · 共 {K} 搭配)"
            emit(b_pct_start, f"{b_label}...", f"[JointStatOpt] {b_label}")
            b_data = await _run_simc_stage(
                job=job,
                simc_bin=simc_bin,
                simc_path=b_in,
                json_path=b_json,
                html_path=None,
                run_dir=run_dir,
                stage_label=b_label,
                pct_start=b_pct_start,
                pct_end=b_pct_end,
                notify_cb=notify_cb,
                raw_log_lines=raw_log_lines,
            )
            if job._cancel_requested:
                return

            for ps in b_data.get("sim", {}).get("profilesets", {}).get("results", []):
                nm = ps.get("name", "")
                if nm in b_map:
                    ci, alloc = b_map[nm]
                    mval = float(ps.get("mean", 0.0))
                    prev = s0_scores.get(ci)
                    if prev is None or mval > prev[0]:
                        s0_scores[ci] = (mval, alloc)
            done_s0 = next_done

        s0_ranked_cis = sorted(
            range(K),
            key=lambda ci: s0_scores[ci][0] if ci in s0_scores else -1.0,
            reverse=True,
        )
        screen_top_k = min(K, int(j_budget.get("screen_top_k", STAT_OPT_SCREEN_TOP_K)))
        screened_cis = s0_ranked_cis[:screen_top_k]
        for ci in screened_cis:
            if ci in s0_scores:
                s0_best_by_combo[ci] = {
                    "name": f"J0_{ci:04d}",
                    "alloc_tuple": s0_scores[ci][1],
                    "mean": s0_scores[ci][0],
                    "is_baseline": False,
                }
        top1_s0_ci = screened_cis[0]
        top1_s0_dps = s0_scores[top1_s0_ci][0] if top1_s0_ci in s0_scores else 0.0
        emit(
            37.0,
            f"阶段 1/3 海选完成 · 从 {K} 组淘选 Top {len(screened_cis)} 优胜搭配（暂定 Top1「{combos[top1_s0_ci]['name']}」{top1_s0_dps:.0f} DPS）",
            f"[JointStatOpt] 阶段 1 海选完成：Top1={combos[top1_s0_ci]['name']} ({top1_s0_dps:.1f} DPS)，入围 Top {len(screened_cis)} 组进入绿字全局探索",
        )

    # ---- Stage 2 (or Stage 1 when K <= 24): Global Simplex Grid Exploration on active/screened combos ----
    K_active = len(screened_cis)
    s1_by_combo: dict[int, list[dict[str, Any]]] = {ci: [] for ci in screened_cis}
    stage1_total = 0

    if use_combo_screening and exact_alloc is not None:
        # Exact allocation already evaluated for all combos in Stage 1 screen; jump directly to Stage 3 precision!
        for ci in screened_cis:
            if ci in s0_best_by_combo:
                s1_by_combo[ci] = [s0_best_by_combo[ci]]
            else:
                s1_by_combo[ci] = [{"name": f"EX_{ci:04d}", "alloc_tuple": exact_alloc, "mean": 0.0, "is_baseline": False}]
    else:
        s1_entries: list[tuple[str, int, tuple[int, int, int, int], list[tuple[str, str]]]] = []
        if exact_alloc is not None:
            m_per_combo = 1
        else:
            m_per_combo = max(6, min(20, j_budget["stage1_total_cap"] // max(1, K_active)))

        for ci in screened_cis:
            combo = combos[ci]
            if exact_alloc is not None:
                cands = [exact_alloc]
            else:
                cands = _generate_combo_aware_stage1_candidates(
                    base_gear=base_gear,
                    fixed_values=fixed_values,
                    active_stats=active_stats,
                    lo=lo,
                    hi=hi,
                    pool=pool,
                    max_candidates=m_per_combo,
                    combo_stat_bias=combo["stat_bias"],
                )
            for ai, alloc in enumerate(cands, start=1):
                ps_name = f"J1_{ci:04d}_{ai:02d}"
                s1_entries.append((ps_name, ci, alloc, combo["overrides"]))

        stage1_total = len(s1_entries)
        s1_batches = [
            s1_entries[i : i + SMART_SCREEN_BATCH_SIZE]
            for i in range(0, stage1_total, SMART_SCREEN_BATCH_SIZE)
        ]
        n_s1_batches = len(s1_batches)
        grid_pct_start = 38.0 if use_combo_screening else 10.0
        grid_pct_end = 64.0 if use_combo_screening else 48.0
        grid_stage_tag = "阶段 2/3 绿字全局探索" if use_combo_screening else "阶段 1/3 联合探索"

        emit(
            grid_pct_start - 1.0,
            f"{grid_stage_tag} · {K_active} 组{'入围' if use_combo_screening else ''}搭配 × ~{m_per_combo} 配比 = {stage1_total} 候选...",
            f"[JointStatOpt] {grid_stage_tag}启动：{stage1_total} 个联合候选（{K_active} 搭配 × {m_per_combo} 配比，分 {n_s1_batches} 批），target_error={j_budget['stage1_target_error']}%",
        )

        done_s1 = 0
        for b_idx, batch in enumerate(s1_batches, start=1):
            if job._cancel_requested:
                return
            b_p0 = grid_pct_start + (grid_pct_end - grid_pct_start) * ((b_idx - 1) / n_s1_batches)
            b_p1 = grid_pct_start + (grid_pct_end - grid_pct_start) * (b_idx / n_s1_batches)
            ps_lines_1: list[str] = []
            b_map_1: dict[str, tuple[int, tuple[int, int, int, int]]] = {}
            for ps_name, ci, alloc, ov in batch:
                b_map_1[ps_name] = (ci, alloc)
                ps_lines_1.extend(_build_joint_profileset_lines(ps_name, ov, alloc, base_gear))

            s1_simc = _override_iter_options(
                job.simc_input,
                iterations=j_budget["stage1_iterations"],
                target_error=j_budget["stage1_target_error"],
            ) + "\n" + "\n".join(ps_lines_1) + "\n"
            s1_in = run_dir / (f"stage1_joint_b{b_idx:02d}.simc" if n_s1_batches > 1 else "stage1_joint.simc")
            s1_json = run_dir / (f"stage1_joint_b{b_idx:02d}.json" if n_s1_batches > 1 else "stage1_joint.json")
            s1_in.write_text(s1_simc, encoding="utf-8")

            next_done = done_s1 + len(batch)
            b_label = (
                f"{grid_stage_tag}：第 {b_idx}/{n_s1_batches} 批 ({next_done}/{stage1_total} 候选)"
                if n_s1_batches > 1
                else f"{grid_stage_tag} ({K_active} 搭配 · {stage1_total} 候选)"
            )
            s1_data = await _run_simc_stage(
                job=job,
                simc_bin=simc_bin,
                simc_path=s1_in,
                json_path=s1_json,
                html_path=None,
                run_dir=run_dir,
                stage_label=b_label,
                pct_start=b_p0,
                pct_end=b_p1,
                notify_cb=notify_cb,
                raw_log_lines=raw_log_lines,
            )
            if job._cancel_requested:
                return

            for ps in s1_data.get("sim", {}).get("profilesets", {}).get("results", []):
                nm = ps.get("name", "")
                if nm in b_map_1:
                    ci, alloc = b_map_1[nm]
                    s1_by_combo[ci].append({
                        "name": nm,
                        "alloc_tuple": alloc,
                        "mean": float(ps.get("mean", 0.0)),
                        "is_baseline": False,
                    })
            done_s1 = next_done

    for ci in screened_cis:
        s1_by_combo[ci].sort(key=lambda x: x["mean"], reverse=True)

    ranked_cis = sorted(
        screened_cis,
        key=lambda ci: s1_by_combo[ci][0]["mean"] if s1_by_combo[ci] else -1.0,
        reverse=True,
    )
    top_n = min(len(ranked_cis), j_budget["top_combos"])
    top_cis = ranked_cis[:top_n]
    top_ci_set = set(top_cis)
    champ_ci_s1 = ranked_cis[0]
    champ_s1_best = s1_by_combo[champ_ci_s1][0]

    refine_pct_start = 66.0 if use_combo_screening else 53.0
    refine_stage_tag = "阶段 3/3 优胜精修" if use_combo_screening else "阶段 2/3 优胜精修"
    emit(
        refine_pct_start - 1.0,
        f"{'绿字全局探索' if use_combo_screening else '阶段 1'}完成 · 暂定最优「{combos[champ_ci_s1]['name']}」{champ_s1_best['mean']:.0f} DPS · 启动 Top {top_n} 局部精修...",
        f"[JointStatOpt] 绿字探索完成，Top1={combos[champ_ci_s1]['name']} ({champ_s1_best['mean']:.1f} DPS)，进入精修阶段对 Top {top_n} 局部寻优",
    )

    # ---- Final Precision Stage: Local Refinement on Top N + Precision Anchor for All Screened + Reforge ----
    s2_map: dict[str, tuple[int, tuple[int, int, int, int]]] = {}
    reforge_map: dict[str, dict[str, Any]] = {}
    ps_lines_2: list[str] = []

    for ci in ranked_cis:
        combo = combos[ci]
        s1_list = s1_by_combo[ci]
        if not s1_list:
            continue
        best_s1_alloc = tuple(s1_list[0]["alloc_tuple"])

        if exact_alloc is not None:
            s2_allocs = [exact_alloc]
        elif ci in top_ci_set:
            refined = generate_stage2_candidates(
                stage1_ranked=s1_list,
                base_gear=base_gear,
                fixed_values=fixed_values,
                active_stats=active_stats,
                lo=lo,
                hi=hi,
                pool=pool,
                n_basins=2,
                max_candidates=j_budget["stage2_per_combo"],
            )
            # Ensure best prior alloc is ALWAYS included (even if equal to base_tuple)
            s2_allocs = [best_s1_alloc]
            for a in refined:
                if a != best_s1_alloc:
                    s2_allocs.append(a)
            s2_allocs = s2_allocs[: j_budget["stage2_per_combo"]]
        else:
            # Precision re-eval of winner so every ranked combo is on apples-to-apples precision scale
            s2_allocs = [best_s1_alloc]

        for ai, alloc in enumerate(s2_allocs, start=1):
            ps_name = f"J2_{ci:04d}_{ai:02d}"
            s2_map[ps_name] = (ci, alloc)
            ps_lines_2.extend(_build_joint_profileset_lines(ps_name, combo["overrides"], alloc, base_gear))

    # Reforge Plot on Champion combo anchored at its winning allocation
    champ_anchor_dict = _alloc_to_dict(tuple(champ_s1_best["alloc_tuple"]))
    reforge_pts = (
        generate_reforge_plot_points(champ_anchor_dict, reforge_a, reforge_b, j_budget["reforge_points"])
        if enable_reforge
        else []
    )
    champ_overrides = combos[champ_ci_s1]["overrides"]
    for idx, pt in enumerate(reforge_pts, start=1):
        ps_name = f"RF_{idx:03d}"
        reforge_map[ps_name] = pt
        ps_lines_2.extend(_build_joint_profileset_lines(ps_name, champ_overrides, pt["alloc_tuple"], base_gear))

    total_s2_sets = len(s2_map) + len(reforge_map)
    s2_simc = _override_iter_options(
        job.simc_input,
        iterations=j_budget["stage2_iterations"],
        target_error=j_budget["stage2_target_error"],
    ) + "\n" + "\n".join(ps_lines_2) + "\n"
    s2_in = run_dir / "stage2_joint.simc"
    s2_json = run_dir / "stage2_joint.json"
    s2_in.write_text(s2_simc, encoding="utf-8")

    emit(
        refine_pct_start,
        f"{refine_stage_tag} · Top {top_n} 搭配局部精修 + 入围 {len(ranked_cis)} 组定榜 + 冠军互换曲线 ({total_s2_sets} 组)...",
        f"[JointStatOpt] 精修阶段启动：{len(s2_map)} 组精修/定榜 + {len(reforge_map)} 组冠军互换曲线，target_error={j_budget['stage2_target_error']}%",
    )
    s2_data = await _run_simc_stage(
        job=job,
        simc_bin=simc_bin,
        simc_path=s2_in,
        json_path=s2_json,
        html_path=html_path,
        run_dir=run_dir,
        stage_label=f"{refine_stage_tag} ({total_s2_sets} 组)",
        pct_start=refine_pct_start + 1.0,
        pct_end=91.0,
        notify_cb=notify_cb,
        raw_log_lines=raw_log_lines,
    )
    if job._cancel_requested:
        return

    pl = s2_data["sim"]["players"][0]
    cd = pl["collected_data"]
    dps_data = cd["dps"]
    baseline_dps = float(dps_data.get("mean", 0.0))
    baseline_min = float(dps_data.get("min", 0.0))
    baseline_max = float(dps_data.get("max", 0.0))
    baseline_std = float(dps_data.get("std_dev", 0.0))
    baseline_err = float(dps_data.get("mean_std_dev", 0.0)) * 1.96
    iterations_run = int(dps_data.get("count", 0))
    fight_len = float(cd.get("fight_length", {}).get("mean", 0.0))

    # Group final precision results by combo
    s2_by_combo: dict[int, list[dict[str, Any]]] = {ci: [] for ci in ranked_cis}
    reforge_results: list[dict[str, Any]] = []

    for ps in s2_data.get("sim", {}).get("profilesets", {}).get("results", []):
        nm = ps.get("name", "")
        mean_val = float(ps.get("mean", 0.0))
        err_val = float(ps.get("mean_error", 0.0))
        iters = int(ps.get("iterations", 0))

        if nm in s2_map:
            ci, alloc = s2_map[nm]
            if _alloc_satisfies_bounds(alloc, fixed_values, lo, hi, total_gear):
                s2_by_combo[ci].append({
                    "alloc_tuple": alloc,
                    "mean": mean_val,
                    "mean_error": err_val,
                    "iterations": iters,
                })
        elif nm in reforge_map:
            pt = reforge_map[nm]
            d_dps = mean_val - baseline_dps
            d_pct = (d_dps / baseline_dps * 100.0) if baseline_dps > 0 else 0.0
            reforge_results.append({
                "delta": pt["delta"],
                "is_anchor": pt["is_anchor"],
                "stat_a_rating": pt["alloc"][reforge_a],
                "stat_b_rating": pt["alloc"][reforge_b],
                "dps": round(mean_val, 1),
                "delta_dps": round(d_dps, 1),
                "delta_pct": round(d_pct, 2),
                "mean_error": round(err_val, 1),
            })

    reforge_results.sort(key=lambda p: p["delta"])

    # Determine each active combo's best final precision allocation
    combo_best_map: dict[int, dict[str, Any]] = {}
    for ci in ranked_cis:
        rows_ci = s2_by_combo[ci]
        rows_ci.sort(key=lambda x: x["mean"], reverse=True)
        if rows_ci:
            combo_best_map[ci] = rows_ci[0]

    # ---- Probe exact full-buff panel stats for all ranked_cis at their optimal alloc ----
    emit(
        93.0,
        f"满 Buff 面板探测 · 精确探测入围 {len(combo_best_map)} 组最优配比的真实面板（含 DR 递减）...",
        f"[JointStatOpt] 一次性探测 {len(combo_best_map)} 组最优配比叠加符文/合剂/食物后的满 Buff 真实面板...",
    )
    probe_combos: list[dict[str, Any]] = []
    for ci in ranked_cis:
        combo = combos[ci]
        best_c = combo_best_map.get(ci)
        if not best_c:
            continue
        alloc_dict = _alloc_to_dict(best_c["alloc_tuple"])
        ov = list(combo["overrides"])
        for s in SECONDARY_STATS:
            d = alloc_dict[s] - base_gear[s]
            if d != 0:
                ov.append((STAT_META[s]["enchant_key"], str(d)))
        probe_combos.append({
            "id": f"JOPT_{ci:04d}",
            "is_pure_baseline": False,
            "overrides": ov,
        })

    player_name = job.character.get("name") or pl.get("name") or "Player"
    baseline_buffed_probe, combo_buffed_map = await probe_joint_buffed_stats(
        simc_bin=simc_bin,
        base_simc_input=job.simc_input,
        player_name=player_name,
        combinations=probe_combos,
        run_dir=run_dir,
        probe_tag="probe_joint_optimal",
    )
    if job._cancel_requested:
        return

    # Baseline fallback labels for un-overridden axes
    base_om_raw = job.options.get("omnium_talents") or job.character.get("omnium_talents") or ""
    base_om_desc = describe_omnium_talents(base_om_raw) if base_om_raw else None
    base_om_label = (
        base_om_desc["stat_rune"]["name_zh"]
        if base_om_desc and base_om_desc.get("stat_rune")
        else ("当前万奥" if base_om_raw else "默认万奥")
    )
    ac = baseline_buffed_probe.get("active_consumables") or {}
    base_fl_val = ac.get("flask") or job.options.get("flask") or "auto"
    base_fd_val = ac.get("food") or job.options.get("food") or "auto"
    base_pot_val = ac.get("potion") or job.options.get("potion") or "auto"

    base_fl_short = get_consumable_short_label("flask", base_fl_val) if base_fl_val and base_fl_val != "auto" else "当前合剂"
    base_fl_label = get_consumable_label("flask", base_fl_val) if base_fl_val and base_fl_val != "auto" else "沿用当前合剂"
    base_fd_short = get_consumable_short_label("food", base_fd_val) if base_fd_val and base_fd_val != "auto" else "当前食物"
    base_fd_label = get_consumable_label("food", base_fd_val) if base_fd_val and base_fd_val != "auto" else "沿用当前食物"
    base_pot_short = get_consumable_short_label("potion", base_pot_val) if base_pot_val and base_pot_val != "auto" else "当前药水"
    base_pot_label = get_consumable_label("potion", base_pot_val) if base_pot_val and base_pot_val != "auto" else "沿用当前药水"

    combo_rankings: list[dict[str, Any]] = []
    for ci in ranked_cis:
        combo = combos[ci]
        best_c = combo_best_map.get(ci)
        if not best_c:
            continue
        alloc_t = best_c["alloc_tuple"]
        ad = _alloc_to_dict(alloc_t)
        deltas = {s: ad[s] - base_gear[s] for s in SECONDARY_STATS}
        ratios = {s: round((ad[s] / total_gear * 100.0) if total_gear > 0 else 0.0, 1) for s in SECONDARY_STATS}
        mean_val = best_c["mean"]
        d_dps = mean_val - baseline_dps
        d_pct = (d_dps / baseline_dps * 100.0) if baseline_dps > 0 else 0.0
        b_stats = combo_buffed_map.get(f"JOPT_{ci:04d}", baseline_buffed_probe)

        combo_rankings.append({
            "ci": ci,
            "combo_id": combo["id"],
            "name": combo["name"],
            "refined": ci in top_ci_set,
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
            "potion": combo["potion"] or (base_pot_val if j_norm["potions"] else None),
            "potion_overridden": combo["potion"] is not None,
            "potion_label": combo["potion_label"] or (base_pot_label if j_norm["potions"] else None),
            "potion_short": combo["potion_short"] or (base_pot_short if j_norm["potions"] else None),
            "alloc": ad,
            "deltas": deltas,
            "ratios": ratios,
            "total_gear_rating": sum(ad.values()),
            "conservation_delta": sum(ad.values()) - total_gear,
            "buffed_stats": b_stats,
            "mean": round(mean_val, 1),
            "mean_error": round(best_c["mean_error"], 1),
            "delta_dps": round(d_dps, 1),
            "delta_pct": round(d_pct, 2),
            "iterations": best_c["iterations"],
        })

    combo_rankings.sort(key=lambda r: r["mean"], reverse=True)
    champ_dps = combo_rankings[0]["mean"] if combo_rankings else round(baseline_dps, 1)
    for rk, row in enumerate(combo_rankings, start=1):
        row["rank"] = rk
        gap = row["mean"] - champ_dps
        gap_pct = (gap / champ_dps * 100.0) if champ_dps > 0 else 0.0
        row["gap_to_best_dps"] = round(gap, 1)
        row["gap_to_best_pct"] = round(gap_pct, 2)

    winner_combo = combo_rankings[0]
    champ_ci = winner_combo["ci"]
    best_alloc = winner_combo["alloc"]
    best_deltas = winner_combo["deltas"]
    opt_buffed = winner_combo["buffed_stats"]
    gear_conservation_delta = sum(best_alloc.values()) - total_gear
    # Note: In joint mode, consumable total rating can differ from baseline's consumables;
    # conservation is strictly verified on pure equipment secondary total (Δ=0) + fixed constraints.
    all_fixed_exact = all(best_alloc[s] == fv for s, fv in fixed_values.items())
    conservation_verified = (gear_conservation_delta == 0) and all_fixed_exact

    # Build side-by-side stat comparison cards (Current Gear vs Ultimate Champion Optimal)
    stat_comparison: list[dict[str, Any]] = []
    for s in SECONDARY_STATS:
        meta = STAT_META[s]
        c = constraints[s]
        cur_g = base_gear[s]
        opt_g = best_alloc[s]
        opt_b = opt_buffed["ratings"][s]
        opt_cons_bonus = opt_b - opt_g
        stat_comparison.append({
            "key": s,
            "zh": meta["zh"],
            "en": meta["en"],
            "color": meta["color"],
            "locked": c["mode"] == "fixed",
            "constraint_mode": c["mode"],
            "constraint_value": c["value"],
            "constraint_label": c["label"],
            "current_gear": cur_g,
            "optimal_gear": opt_g,
            "delta_gear": opt_g - cur_g,
            "current_ratio": round((cur_g / total_gear * 100.0) if total_gear > 0 else 0.0, 1),
            "optimal_ratio": round((opt_g / total_gear * 100.0) if total_gear > 0 else 0.0, 1),
            "consumable_bonus": opt_cons_bonus,
            "current_buffed": inspect["buffed_ratings"][s],
            "optimal_buffed": opt_b,
            "current_pct": inspect["buffed_pcts"][s],
            "optimal_pct": opt_buffed["pcts"][s],
            "delta_pct_panel": round(opt_buffed["pcts"][s] - inspect["buffed_pcts"][s], 2),
        })

    # Top local allocations for the Champion combo (+ baseline reference)
    champ_local_rows: list[dict[str, Any]] = []
    seen_local: set[tuple[int, int, int, int]] = set()
    for item in s2_by_combo.get(champ_ci, []):
        at = item["alloc_tuple"]
        if at in seen_local:
            continue
        seen_local.add(at)
        ad = _alloc_to_dict(at)
        d_dps = item["mean"] - baseline_dps
        d_pct = (d_dps / baseline_dps * 100.0) if baseline_dps > 0 else 0.0
        champ_local_rows.append({
            "name": _format_alloc_label(at),
            "is_baseline": False,
            "satisfies_constraints": True,
            "alloc": ad,
            "deltas": {s: ad[s] - base_gear[s] for s in SECONDARY_STATS},
            "ratios": {s: round((ad[s] / total_gear * 100.0) if total_gear > 0 else 0.0, 1) for s in SECONDARY_STATS},
            "total_gear_rating": sum(ad.values()),
            "mean": round(item["mean"], 1),
            "mean_error": round(item["mean_error"], 1),
            "delta_dps": round(d_dps, 1),
            "delta_pct": round(d_pct, 2),
            "iterations": item["iterations"],
        })
    champ_local_rows.sort(key=lambda r: r["mean"], reverse=True)
    for rk, row in enumerate(champ_local_rows, start=1):
        row["rank"] = rk

    # Ability breakdown from Stage 2 baseline
    abilities: list[dict[str, Any]] = []
    for st in pl.get("stats", []):
        if st.get("type") != "damage":
            continue
        p_dps = float(st.get("portion_dps", 0.0))
        if p_dps <= 0:
            continue
        abilities.append({
            "name": st.get("spell_name") or st.get("name", "Unknown"),
            "dps": round(p_dps, 1),
            "portion_pct": round(float(st.get("portion_amount", 0.0)) * 100.0, 2),
            "num_executes": round(float(st.get("num_executes", {}).get("mean", 0.0)), 1),
        })
    abilities.sort(key=lambda x: x["dps"], reverse=True)
    abilities = abilities[:10]

    wall_total = round(time.time() - t0, 2)
    live_dbc = s2_data.get("sim", {}).get("options", {}).get("dbc", {}).get("Live", {})

    combo_title_parts = []
    if winner_combo.get("enchant_overridden"):
        combo_title_parts.append(f"附魔：{winner_combo['enchant_short']}")
    if winner_combo.get("gem_overridden"):
        combo_title_parts.append(f"宝石：{winner_combo['gem_short']}")
    if winner_combo["omnium_overridden"]:
        combo_title_parts.append(f"万奥：{winner_combo['omnium_name']}")
    if winner_combo["flask_overridden"]:
        combo_title_parts.append(f"合剂：{winner_combo['flask_short']}")
    if winner_combo["food_overridden"]:
        combo_title_parts.append(f"食物：{winner_combo['food_short']}")
    if winner_combo["potion_overridden"]:
        combo_title_parts.append(f"药水：{winner_combo['potion_short']}")
    winner_alloc_str = (
        f"暴击 {best_alloc['crit']} / 急速 {best_alloc['haste']} / "
        f"精通 {best_alloc['mastery']} / 全能 {best_alloc['versatility']}"
    )
    constraint_tags = [
        f"{STAT_META[s]['zh']}：{constraints[s]['label']}"
        for s in SECONDARY_STATS
        if constraints[s]["mode"] != "free"
    ]
    winner_sub = (
        f"最优装备绿字：{winner_alloc_str} | "
        + (f"约束：{' · '.join(constraint_tags)} | " if constraint_tags else "")
        + f"总绿字严格守恒 {total_gear} (Δ={gear_conservation_delta})"
    )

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
        "best_dps": winner_combo["mean"],
        "winner_summary": {
            "category": "stat_optimize_joint",
            "title": "  +  ".join(combo_title_parts) if combo_title_parts else winner_combo["name"],
            "subtitle": winner_sub,
            "dps": winner_combo["mean"],
            "delta_dps": winner_combo["delta_dps"],
            "delta_pct": winner_combo["delta_pct"],
            "is_baseline": False,
        },
        "rankings": [],
        "stat_weights": [],
        "pawn_string": "",
        "abilities": abilities,
        "engine_meta": {
            "simc_version": s2_data.get("version", ""),
            "git_revision": s2_data.get("git_revision", ""),
            "wow_version": live_dbc.get("wow_version", ""),
            "hotfix_date": live_dbc.get("hotfix_date", ""),
        },
        "stat_optimizer": {
            "joint_mode": True,
            "joint_screened_mode": use_combo_screening,
            "joint_formula": joint_formula,
            "joint_total_combos": K,
            "joint_screened_combos": len(ranked_cis),
            "joint_refined_combos": top_n,
            "stage0_screen_evaluated": stage0_screen_evaluated,
            "stage0_batches": stage0_batches,
            "joint_has_enchant": bool(j_norm["enchant_axes"]),
            "joint_has_gem": bool(j_norm["gem_plans"]),
            "joint_has_potion": bool(j_norm["potions"]),
            "joint_dimensions": j_norm["dimensions_meta"],
            "winner_combo": winner_combo,
            "combo_rankings": combo_rankings,
            "budget": budget_key,
            "budget_label": budget["label"],
            "active_stats": active_stats,
            "free_stats": active_stats,
            "constraints": constraints,
            "fixed_values": fixed_values,
            "fixed_total_rating": sum_fixed,
            "remaining_pool_rating": pool,
            "exact_mode": exact_alloc is not None,
            "baseline_satisfies_constraints": baseline_satisfies,
            "total_gear_rating": total_gear,
            "total_buffed_rating": inspect["total_buffed_rating"],
            "optimal_total_gear_rating": sum(best_alloc.values()),
            "optimal_total_buffed_rating": opt_buffed["total_secondary_rating"],
            "conservation_verified": conservation_verified,
            "gear_conservation_delta": gear_conservation_delta,
            "buffed_conservation_delta": opt_buffed["total_secondary_rating"] - inspect["total_buffed_rating"],
            "stage1_evaluated": stage1_total,
            "stage2_evaluated": len(s2_map),
            "best": {
                "dps": winner_combo["mean"],
                "delta_dps": winner_combo["delta_dps"],
                "delta_pct": winner_combo["delta_pct"],
                "mean_error": winner_combo["mean_error"],
                "alloc": best_alloc,
                "deltas": best_deltas,
                "is_current_optimal": False,
            },
            "comparison": stat_comparison,
            "top_allocations": champ_local_rows[:10],
            "reforge_plot": {
                "enabled": bool(reforge_results),
                "combo_name": combos[champ_ci_s1]["name"],
                "stat_a": reforge_a,
                "stat_b": reforge_b,
                "stat_a_zh": STAT_META[reforge_a]["zh"],
                "stat_b_zh": STAT_META[reforge_b]["zh"],
                "points": reforge_results,
            },
            "active_consumables": opt_buffed.get("active_consumables", inspect["active_consumables"]),
        },
    }

    log_path.write_text("\n".join(raw_log_lines), encoding="utf-8")
    job.result = result
    job.has_html_report = html_path.is_file()
    job.progress = 100.0
    job.status = "completed"
    job.stage = "全维度联合属性分配完成"
    job.finished_at = time.time()
    persist_cb(job)
    notify_cb(job.run_id, {"type": "done", "job": job.to_summary()})
