from __future__ import annotations

import asyncio
import itertools
import json
import re
import time
from pathlib import Path
from typing import Any, Callable

from .config import (
    MAX_TOP_GEAR_COMBINATIONS,
    WARN_TOP_GEAR_COMBINATIONS,
    get_subprocess_kwargs,
)
from .gamedata import (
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


def compute_consumable_matrix_combinations(
    *,
    flasks: list[str] | None = None,
    foods: list[str] | None = None,
    potions: list[str] | None = None,
    omnium_sets: list[dict[str, str]] | None = None,
) -> dict[str, Any]:
    """
    Validate and build the Cartesian product of selected 12.1.7 Flasks, Foods,
    and optional Potions / Omnium Tome presets.
    Note: `disabled` IS allowed as an explicit choice ("无合剂" / "无食物").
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
            nm = (om.get("name") or "").strip()
            if not nm and desc.get("stat_rune"):
                nm = f"万奥·{desc['stat_rune']['name_zh']}"
            valid_omnium.append({
                "name": nm or "自定义万奥",
                "omnium_talents": canon,
                "desc": desc,
            })

    if not valid_flasks and not valid_foods and not valid_potions and not valid_omnium:
        return {
            "total_combinations": 0,
            "exceeds_limit": False,
            "warn_limit": WARN_TOP_GEAR_COMBINATIONS,
            "max_limit": MAX_TOP_GEAR_COMBINATIONS,
            "formula": "未勾选任何组合",
            "dimensions": {
                "flasks": [],
                "foods": [],
                "potions": [],
                "omnium": [],
            },
            "combinations": [],
        }

    # Build formula string
    f_parts = []
    if valid_flasks:
        f_parts.append(f"{len(valid_flasks)} 合剂")
    if valid_foods:
        f_parts.append(f"{len(valid_foods)} 食物")
    if valid_potions:
        f_parts.append(f"{len(valid_potions)} 药水")
    if valid_omnium:
        f_parts.append(f"{len(valid_omnium)} 万奥")

    ax_flasks = valid_flasks if valid_flasks else [None]
    ax_foods = valid_foods if valid_foods else [None]
    ax_potions = valid_potions if valid_potions else [None]
    ax_omnium = valid_omnium if valid_omnium else [None]

    total = len(ax_flasks) * len(ax_foods) * len(ax_potions) * len(ax_omnium)
    formula = f"{' × '.join(f_parts)} = {total} 组"
    exceeds = total > MAX_TOP_GEAR_COMBINATIONS

    combos: list[dict[str, Any]] = []
    if not exceeds:
        for idx, (fl, fd, pot, om) in enumerate(
            itertools.product(ax_flasks, ax_foods, ax_potions, ax_omnium),
            start=1,
        ):
            cid = f"CM_{idx:04d}"
            overrides: list[tuple[str, str]] = []
            label_parts: list[str] = []

            if fl is not None:
                overrides.append(("flask", fl))
                label_parts.append(get_consumable_short_label("flask", fl))
            if fd is not None:
                overrides.append(("food", fd))
                label_parts.append(get_consumable_short_label("food", fd))
            if pot is not None:
                overrides.append(("potion", pot))
                label_parts.append(get_consumable_short_label("potion", pot))
            if om is not None:
                overrides.append(("omnium_talents", om["omnium_talents"]))
                label_parts.append(om["name"])

            combos.append({
                "id": cid,
                "name": " + ".join(label_parts),
                "flask": fl,
                "flask_label": get_consumable_label("flask", fl) if fl is not None else "沿用当前",
                "flask_short": get_consumable_short_label("flask", fl) if fl is not None else "沿用当前",
                "food": fd,
                "food_label": get_consumable_label("food", fd) if fd is not None else "沿用当前",
                "food_short": get_consumable_short_label("food", fd) if fd is not None else "沿用当前",
                "potion": pot,
                "potion_label": get_consumable_label("potion", pot) if pot is not None else None,
                "potion_short": get_consumable_short_label("potion", pot) if pot is not None else None,
                "omnium_name": om["name"] if om is not None else None,
                "omnium_talents": om["omnium_talents"] if om is not None else None,
                "omnium_desc": om["desc"] if om is not None else None,
                "overrides": overrides,
            })

    return {
        "total_combinations": total,
        "exceeds_limit": exceeds,
        "warn_limit": WARN_TOP_GEAR_COMBINATIONS,
        "max_limit": MAX_TOP_GEAR_COMBINATIONS,
        "formula": formula,
        "dimensions": {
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
            "omnium": [
                {
                    "name": o["name"],
                    "omnium_talents": o["omnium_talents"],
                    "summary_zh": o["desc"]["summary_zh"],
                }
                for o in valid_omnium
            ],
        },
        "combinations": combos,
    }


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


def _strip_profileset_lines(simc_text: str) -> str:
    out = []
    for line in simc_text.splitlines():
        s = line.strip().lower()
        if s.startswith("profileset.") or s.startswith("profileset_metric="):
            continue
        if s.startswith("iterations=") or s.startswith("target_error=") or s.startswith("threads=") or s.startswith("max_time="):
            continue
        out.append(line)
    return "\n".join(out)


async def probe_matrix_secondary_stats(
    *,
    simc_bin: str,
    base_simc_input: str,
    player_name: str,
    combinations: list[dict[str, Any]],
    run_dir: Path,
) -> tuple[dict[str, Any], dict[str, dict[str, Any]]]:
    """
    Run a single ultra-fast `iterations=1` multi-copy SimC simulation to extract
    100% accurate in-game buffed secondary ratings, panel percentages (with DR),
    and primary stats for the baseline AND every combination in `combinations`.
    """
    clean_base = _strip_profileset_lines(base_simc_input)
    safe_src_name = player_name.replace('"', "")

    probe_lines = [
        "iterations=1",
        "target_error=0",
        "threads=1",
        "max_time=10",
        clean_base,
    ]
    for combo in combinations:
        probe_lines.append(f'copy={combo["id"]},"{safe_src_name}"')
        for k, v in combo["overrides"]:
            probe_lines.append(f"{k}={v}")

    probe_in = run_dir / "probe_matrix_stats.simc"
    probe_json = run_dir / "probe_matrix_stats.json"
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
        raise RuntimeError(f"消耗品组合次属性探测失败：{msg}")

    data = json.loads(probe_json.read_text(encoding="utf-8", errors="replace"))
    players = data.get("sim", {}).get("players", [])
    if not players:
        raise RuntimeError("消耗品组合次属性探测未返回角色数据。")

    baseline_stats = _extract_player_buffed_stats(players[0])
    combo_stats: dict[str, dict[str, Any]] = {}
    for pl in players[1:]:
        pname = pl.get("name", "")
        if pname:
            combo_stats[pname] = _extract_player_buffed_stats(pl)

    return baseline_stats, combo_stats


async def run_consumable_matrix_job(
    *,
    job: Any,
    simc_bin: str,
    run_dir: Path,
    notify_cb: Callable[[str, dict[str, Any]], None],
    persist_cb: Callable[[Any], None],
) -> None:
    """
    Execute a Consumables Matrix (Flask × Food × optional Potion / Omnium) job:
    1) Probe exact buffed secondary ratings & panel percentages for every combination in one fast SimC pass.
    2) Run full multi-threaded profileset DPS simulation with live SSE progress.
    3) Assemble Champion Conclusion, 2D Heatmap Matrix, and full ranked breakdown table.
    """
    t0 = time.time()
    input_path = run_dir / "input.simc"
    json_path = run_dir / "output.json"
    html_path = run_dir / "report.html"
    log_path = run_dir / "run.log"
    raw_log_lines: list[str] = []

    matrix_meta = job.options.get("consumable_matrix_meta") or {}
    combinations: list[dict[str, Any]] = matrix_meta.get("combinations") or []
    dimensions: dict[str, Any] = matrix_meta.get("dimensions") or {}
    formula: str = matrix_meta.get("formula") or f"{len(combinations)} 组"
    stat_deltas: dict[str, int] = matrix_meta.get("stat_deltas") or {}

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

    # ---- Step 1: Probe exact buffed secondary stats for all combinations ----
    emit(
        4.0,
        f"步骤 1/2 · 精确探测全部 {len(combinations)} 组组合的满 Buff 四次属性与百分比...",
        f"[ConsumableMatrix] 开始精确探测 {formula} 的真实四次属性与满 Buff 面板百分比...",
    )
    player_name = job.character.get("name") or "Player"
    baseline_stats, combo_stats_map = await probe_matrix_secondary_stats(
        simc_bin=simc_bin,
        base_simc_input=job.simc_input,
        player_name=player_name,
        combinations=combinations,
        run_dir=run_dir,
    )
    if job._cancel_requested:
        return

    emit(
        10.0,
        f"步骤 1/2 完成 · 开始 {len(combinations)} 组合剂×食物 DPS 模拟...",
        f"[ConsumableMatrix] 四次属性探测完成（成功校验 {len(combo_stats_map)}/{len(combinations)} 组），启动多核 DPS 模拟...",
    )

    # ---- Step 2: Run full profileset DPS simulation ----
    text_report_path = run_dir / "text_report.txt"
    args = [
        simc_bin,
        str(input_path),
        f"output={text_report_path}",
        f"json2={json_path}",
        f"html={html_path}",
    ]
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

    assert proc.stdout is not None
    while True:
        chunk = await proc.stdout.read(512)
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
                mapped = 10.0 + 88.0 * max(0.0, min(1.0, sub_frac))
                job.progress = max(job.progress, min(98.0, mapped))
                job.stage = f"步骤 2/2 · 组合 DPS 模拟 ({len(combinations)} 组) · {int(round(sub_frac * 100))}%"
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

    if buf.strip():
        raw_log_lines.append(buf.strip())
        job.logs.append(buf.strip())

    rc = await proc.wait()
    job._proc = None
    log_path.write_text("\n".join(raw_log_lines), encoding="utf-8")

    if job._cancel_requested:
        return

    if rc != 0 or not json_path.is_file():
        err_lines = [l for l in raw_log_lines if "Error" in l or "Unable" in l or "invalid" in l.lower()]
        err_msg = "\n".join(err_lines[-6:]) if err_lines else f"SimC 退出码 {rc}，未生成结果文件。"
        raise RuntimeError(err_msg)

    # ---- Step 3: Parse DPS results & merge with exact secondary stats ----
    json2_data = json.loads(json_path.read_text(encoding="utf-8", errors="replace"))
    sim = json2_data.get("sim", {})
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

    combo_by_id = {c["id"]: c for c in combinations}
    rows: list[dict[str, Any]] = []

    for ps in sim.get("profilesets", {}).get("results", []):
        cid = ps.get("name", "")
        combo = combo_by_id.get(cid)
        if not combo:
            continue
        mean_val = float(ps.get("mean", 0.0))
        err_val = float(ps.get("mean_error", 0.0))
        iters = int(ps.get("iterations", 0))
        d_dps = mean_val - baseline_dps
        d_pct = (d_dps / baseline_dps * 100.0) if baseline_dps > 0 else 0.0
        st = combo_stats_map.get(cid, baseline_stats)
        rows.append({
            "id": cid,
            "name": combo["name"],
            "flask": combo["flask"],
            "flask_label": combo["flask_label"],
            "flask_short": combo["flask_short"],
            "food": combo["food"],
            "food_label": combo["food_label"],
            "food_short": combo["food_short"],
            "potion": combo["potion"],
            "potion_label": combo["potion_label"],
            "potion_short": combo["potion_short"],
            "omnium_name": combo["omnium_name"],
            "omnium_talents": combo["omnium_talents"],
            "omnium_summary": combo["omnium_desc"]["summary_zh"] if combo.get("omnium_desc") else None,
            "mean": round(mean_val, 1),
            "mean_error": round(err_val, 1),
            "delta_dps": round(d_dps, 1),
            "delta_pct": round(d_pct, 2),
            "iterations": iters,
            "stats": st,
        })

    rows.sort(key=lambda r: r["mean"], reverse=True)
    best_dps = rows[0]["mean"] if rows else round(baseline_dps, 1)
    min_dps = rows[-1]["mean"] if rows else best_dps
    dps_span = max(best_dps - min_dps, 1.0)

    for idx, row in enumerate(rows, start=1):
        row["rank"] = idx
        gap = row["mean"] - best_dps
        gap_pct = (gap / best_dps * 100.0) if best_dps > 0 else 0.0
        row["gap_to_best_dps"] = round(gap, 1)
        row["gap_to_best_pct"] = round(gap_pct, 2)

    # Build 2D Flask × Food heatmap matrix when both axes have >= 2 choices
    matrix_2d: dict[str, Any] | None = None
    dim_flasks = dimensions.get("flasks") or []
    dim_foods = dimensions.get("foods") or []
    if len(dim_flasks) >= 2 and len(dim_foods) >= 2:
        cells: dict[str, dict[str, dict[str, Any]]] = {}
        for r in rows:
            fv = r["flask"]
            fdv = r["food"]
            if fv is None or fdv is None:
                continue
            row_map = cells.setdefault(fv, {})
            # Because `rows` is sorted descending by DPS, first seen is the best sub-combo for this (flask, food)
            if fdv not in row_map:
                heat = max(0.0, min(1.0, (r["mean"] - min_dps) / dps_span)) if best_dps > min_dps else 1.0
                ratings = r["stats"]["ratings"]
                pcts = r["stats"]["pcts"]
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
                    "potion_short": r["potion_short"],
                    "omnium_name": r["omnium_name"],
                    "ratings": ratings,
                    "pcts": pcts,
                    "main_primary": r["stats"]["main_primary"],
                }
        matrix_2d = {
            "rows": dim_flasks,
            "cols": dim_foods,
            "cells": cells,
            "min_dps": min_dps,
            "max_dps": best_dps,
        }

    best_row = rows[0] if rows else None
    winner_title = best_row["name"] if best_row else "当前配置"
    winner_sub_parts = []
    if best_row:
        br = best_row["stats"]["ratings"]
        bp = best_row["stats"]["pcts"]
        winner_sub_parts.append(
            f"暴击 {br['crit']} ({bp['crit']:.2f}%) · 急速 {br['haste']} ({bp['haste']:.2f}%) · "
            f"精通 {br['mastery']} ({bp['mastery']:.2f}%) · 全能 {br['versatility']} ({bp['versatility']:.2f}%)"
        )
    if stat_deltas and any(v != 0 for v in stat_deltas.values()):
        winner_sub_parts.append("基于自定义最优绿字配比")

    # Ability breakdown from baseline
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
    live_dbc = sim.get("options", {}).get("dbc", {}).get("Live", {})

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
            "category": "consumable_matrix",
            "title": winner_title,
            "subtitle": " | ".join(winner_sub_parts),
            "dps": best_dps,
            "delta_dps": best_row["delta_dps"] if best_row else 0.0,
            "delta_pct": best_row["delta_pct"] if best_row else 0.0,
            "is_baseline": False,
        },
        "rankings": [],
        "stat_weights": [],
        "pawn_string": "",
        "abilities": abilities,
        "engine_meta": {
            "simc_version": json2_data.get("version", ""),
            "git_revision": json2_data.get("git_revision", ""),
            "wow_version": live_dbc.get("wow_version", ""),
            "hotfix_date": live_dbc.get("hotfix_date", ""),
        },
        "consumable_matrix": {
            "formula": formula,
            "total_combinations": len(combinations),
            "dimensions": dimensions,
            "stat_deltas": stat_deltas,
            "baseline_stats": baseline_stats,
            "best": best_row,
            "rows": rows,
            "matrix_2d": matrix_2d,
        },
    }

    job.result = result
    job.has_html_report = html_path.is_file()
    job.progress = 100.0
    job.status = "completed"
    job.stage = "合剂×食物组合对比完成"
    job.finished_at = time.time()
    persist_cb(job)
    notify_cb(job.run_id, {"type": "done", "job": job.to_summary()})
