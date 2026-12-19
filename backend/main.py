from __future__ import annotations

from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse, HTMLResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from .builder import (
    ACCURACY_PRESETS,
    ALLOWED_FIGHT_STYLES,
    build_simc_job_input,
    compute_top_gear_combinations,
)
from .config import (
    DEFAULT_THREADS,
    FRONTEND_DIR,
    MAX_COMBINATIONS_LIMIT,
    MAX_COMPARE_PROFILESETS,
    MAX_JOINT_COMBINATIONS,
    MAX_PROFILE_BYTES,
    MAX_STAT_OPT_JOINT_COMBOS,
    RUNS_DIR,
    SIMC_SIMS_DIR,
    SMART_SCREEN_BATCH_SIZE,
    SMART_SCREEN_MID_THRESHOLD,
    SMART_SCREEN_MID_TOP_K,
    SMART_SCREEN_THRESHOLD,
    SMART_SCREEN_TOP_K,
    STAT_OPT_SCREEN_THRESHOLD,
    STAT_OPT_SCREEN_TOP_K,
    WARN_TOP_GEAR_COMBINATIONS,
    get_sims_search_dirs,
)
from .consumable_matrix import compute_consumable_matrix_combinations
from .engine import check_nightly_update, probe_engine_info, upgrade_to_latest_nightly
from .gamedata import get_gamedata_catalog
from .joint_runner import (
    compute_unified_joint_combinations,
    count_profile_sockets,
    normalize_joint_dimensions,
)
from .parser import parse_simc_profile
from .queue_manager import queue_manager
from .stat_optimizer import OPTIMIZER_BUDGETS, STAT_META, inspect_character_secondary_stats


@asynccontextmanager
async def lifespan(_app: FastAPI):
    probe_engine_info(force=True)
    queue_manager.start()
    yield
    await queue_manager.stop()


app = FastAPI(title="SimC Forge — WoW 12.1.7 Local Raidbots WebUI", lifespan=lifespan)


class ParseRequest(BaseModel):
    profile: str = Field(..., max_length=MAX_PROFILE_BYTES)


class OmniumPresetItem(BaseModel):
    name: str
    omnium_talents: str


class GemCompareConfigModel(BaseModel):
    keep_current: bool = False
    unique_gems: list[int] = Field(default_factory=list)
    fill_gems: list[int] = Field(default_factory=list)


class JointDimensionsModel(BaseModel):
    flasks: list[str] = Field(default_factory=list)
    foods: list[str] = Field(default_factory=list)
    potions: list[str] = Field(default_factory=list)
    omnium_sets: list[OmniumPresetItem] = Field(default_factory=list)
    gems: GemCompareConfigModel = Field(default_factory=GemCompareConfigModel)
    enchants: dict[str, list[int]] = Field(default_factory=dict)


class PreviewCombosRequest(BaseModel):
    profile: str = Field(..., max_length=MAX_PROFILE_BYTES)
    selected_uids: list[str] = Field(default_factory=list)
    include_empty_offhand: bool = False
    compare_flasks: list[str] = Field(default_factory=list)
    compare_foods: list[str] = Field(default_factory=list)
    compare_potions: list[str] = Field(default_factory=list)
    compare_omnium: list[OmniumPresetItem] = Field(default_factory=list)
    joint_dimensions: JointDimensionsModel | None = None
    accuracy: str = "fast"


class CompareSetItem(BaseModel):
    name: str
    snippet: str


class StatConstraintItem(BaseModel):
    mode: str = Field(default="free", pattern="^(free|fixed|min)$")
    value: int | None = Field(default=None, ge=0)


class StatOptimizeConfigModel(BaseModel):
    budget: str = Field(default="standard", pattern="^(fast|standard|fine)$")
    active_stats: list[str] = Field(default_factory=lambda: ["crit", "haste", "mastery", "versatility"])
    stat_constraints: dict[str, StatConstraintItem] = Field(default_factory=dict)
    min_pcts: dict[str, float] = Field(default_factory=dict)
    max_pcts: dict[str, float] = Field(default_factory=dict)
    enable_reforge: bool = True
    reforge_stat_a: str = "crit"
    reforge_stat_b: str = "haste"
    joint_dimensions: JointDimensionsModel = Field(default_factory=JointDimensionsModel)


class ConsumableMatrixConfigModel(BaseModel):
    flasks: list[str] = Field(default_factory=list)
    foods: list[str] = Field(default_factory=list)
    potions: list[str] = Field(default_factory=list)
    omnium_sets: list[OmniumPresetItem] = Field(default_factory=list)
    stat_deltas: dict[str, int] = Field(default_factory=dict)


class ConsumableMatrixPreviewRequest(BaseModel):
    flasks: list[str] = Field(default_factory=list)
    foods: list[str] = Field(default_factory=list)
    potions: list[str] = Field(default_factory=list)
    omnium_sets: list[OmniumPresetItem] = Field(default_factory=list)
    gems: GemCompareConfigModel = Field(default_factory=GemCompareConfigModel)
    enchants: dict[str, list[int]] = Field(default_factory=dict)
    accuracy: str = "fast"
    scope: str = "quick"


class SimOptionsModel(BaseModel):
    fight_style: str = "Patchwerk"
    desired_targets: int = Field(default=1, ge=1, le=10)
    max_time: int = Field(default=300, ge=20, le=1200)
    threads: int = Field(default=DEFAULT_THREADS, ge=1, le=128)
    accuracy: str = "fast"
    custom_iterations: int | None = None
    target_error: float | None = None
    optimal_raid: bool = True
    bloodlust: bool = True
    use_consumables: bool = True
    flask: str = "auto"
    potion: str = "auto"
    food: str = "auto"
    augmentation: str = "auto"
    temporary_enchant: str = "auto"
    scale_stats: list[str] | None = None


class StatInspectRequest(BaseModel):
    profile: str = Field(..., max_length=MAX_PROFILE_BYTES)
    options: SimOptionsModel = Field(default_factory=SimOptionsModel)
    override_talents: str | None = None
    override_omnium_talents: str | None = None
    strip_experimental: bool = False


class CreateSimRequest(BaseModel):
    profile: str = Field(..., max_length=MAX_PROFILE_BYTES)
    mode: str = Field(
        default="quick",
        pattern="^(quick|top_gear|stat_weights|compare|stat_optimize|consumable_matrix)$",
    )
    options: SimOptionsModel = Field(default_factory=SimOptionsModel)
    top_gear_selected_uids: list[str] = Field(default_factory=list)
    top_gear_empty_offhand: bool = False
    top_gear_compare_flasks: list[str] = Field(default_factory=list)
    top_gear_compare_foods: list[str] = Field(default_factory=list)
    top_gear_compare_potions: list[str] = Field(default_factory=list)
    top_gear_compare_omnium: list[OmniumPresetItem] = Field(default_factory=list)
    joint_dimensions: JointDimensionsModel = Field(default_factory=JointDimensionsModel)
    compare_sets: list[CompareSetItem] = Field(default_factory=list)
    override_talents: str | None = None
    override_omnium_talents: str | None = None
    strip_experimental: bool = False
    stat_optimize_config: StatOptimizeConfigModel = Field(default_factory=StatOptimizeConfigModel)
    consumable_matrix_config: ConsumableMatrixConfigModel = Field(default_factory=ConsumableMatrixConfigModel)


@app.get("/api/health")
async def api_health() -> dict[str, Any]:
    return {"ok": True, "engine": probe_engine_info(), "queue": queue_manager.get_queue_snapshot()}


@app.get("/api/engine/status")
async def api_engine_status(refresh: bool = False) -> dict[str, Any]:
    return {
        "engine": probe_engine_info(force=refresh),
        "queue": queue_manager.get_queue_snapshot(),
        "fight_styles": sorted(ALLOWED_FIGHT_STYLES),
        "accuracy_presets": ACCURACY_PRESETS,
    }


@app.post("/api/engine/check-update")
async def api_engine_check_update() -> dict[str, Any]:
    try:
        return await check_nightly_update()
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"检查 SimulationCraft Nightly 失败: {exc}") from exc


@app.post("/api/engine/upgrade")
async def api_engine_upgrade() -> dict[str, Any]:
    if queue_manager.has_active_job():
        raise HTTPException(status_code=409, detail="当前有正在运行或排队的模拟任务，请待完成后再升级引擎。")
    try:
        return await upgrade_to_latest_nightly()
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"升级 SimC 引擎失败: {exc}") from exc


@app.get("/api/local-profiles")
async def api_list_local_profiles() -> dict[str, Any]:
    search_dirs = get_sims_search_dirs()
    by_name: dict[str, dict[str, Any]] = {}
    scanned_dirs: list[str] = []
    for sdir in search_dirs:
        if not sdir.is_dir():
            continue
        scanned_dirs.append(str(sdir))
        try:
            for p in sdir.glob("*.simc"):
                if not p.is_file():
                    continue
                st = p.stat()
                prev = by_name.get(p.name)
                if prev is None or st.st_mtime > prev["mtime"]:
                    by_name[p.name] = {
                        "filename": p.name,
                        "size": st.st_size,
                        "mtime": st.st_mtime,
                        "directory": str(sdir),
                    }
        except OSError:
            continue
    profiles = sorted(by_name.values(), key=lambda x: x["mtime"], reverse=True)
    primary_dir = scanned_dirs[0] if scanned_dirs else str(search_dirs[0] if search_dirs else SIMC_SIMS_DIR)
    return {"directory": primary_dir, "directories": scanned_dirs, "profiles": profiles}


@app.get("/api/local-profiles/{filename}")
async def api_load_local_profile(filename: str) -> dict[str, Any]:
    # Strictly prevent path traversal across POSIX and Windows separators
    if "/" in filename or "\\" in filename or ".." in filename:
        raise HTTPException(status_code=400, detail="非法档案文件名。")
    safe_name = Path(filename).name
    if safe_name != filename or not safe_name.endswith(".simc"):
        raise HTTPException(status_code=400, detail="非法档案文件名。")

    target: Path | None = None
    for sdir in get_sims_search_dirs():
        if not sdir.is_dir():
            continue
        base_resolved = sdir.resolve()
        cand = (sdir / safe_name).resolve()
        try:
            if cand.is_relative_to(base_resolved) and cand.is_file():
                target = cand
                break
        except OSError:
            continue

    if target is None:
        raise HTTPException(status_code=404, detail="未找到指定本地档案。")
    content = target.read_text(encoding="utf-8", errors="replace")
    parsed = parse_simc_profile(content)
    parsed["sockets"] = count_profile_sockets(parsed)
    return {
        "filename": safe_name,
        "content": content,
        "parsed": parsed,
    }


@app.get("/api/gamedata")
async def api_gamedata() -> dict[str, Any]:
    return {
        **get_gamedata_catalog(),
        "optimizer_budgets": OPTIMIZER_BUDGETS,
        "secondary_stats": STAT_META,
        "limits": {
            "max_combinations": MAX_COMBINATIONS_LIMIT,
            "max_compare_profilesets": MAX_COMPARE_PROFILESETS,
            "smart_screen_threshold": SMART_SCREEN_THRESHOLD,
            "smart_screen_mid_threshold": SMART_SCREEN_MID_THRESHOLD,
            "smart_screen_mid_top_k": SMART_SCREEN_MID_TOP_K,
            "smart_screen_top_k": SMART_SCREEN_TOP_K,
            "smart_screen_batch_size": SMART_SCREEN_BATCH_SIZE,
            "stat_opt_screen_threshold": STAT_OPT_SCREEN_THRESHOLD,
            "stat_opt_screen_top_k": STAT_OPT_SCREEN_TOP_K,
        },
    }


@app.post("/api/stat-optimizer/inspect")
async def api_stat_optimizer_inspect(req: StatInspectRequest) -> dict[str, Any]:
    try:
        built = build_simc_job_input(
            raw_profile=req.profile,
            mode="stat_optimize",
            options=req.options.model_dump(),
            override_talents=req.override_talents,
            override_omnium_talents=req.override_omnium_talents,
            strip_experimental=req.strip_experimental,
        )
        stats = await inspect_character_secondary_stats(built["simc_input"])
        return {
            "character": built["parsed_profile"]["character"],
            **stats,
        }
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc


@app.post("/api/parse")
async def api_parse_profile(req: ParseRequest) -> dict[str, Any]:
    parsed = parse_simc_profile(req.profile)
    parsed["sockets"] = count_profile_sockets(parsed)
    return parsed


@app.post("/api/top-gear/preview")
async def api_top_gear_preview(req: PreviewCombosRequest) -> dict[str, Any]:
    parsed = parse_simc_profile(req.profile)
    jd = req.joint_dimensions.model_dump() if req.joint_dimensions else {}
    flasks = list(dict.fromkeys([*(jd.get("flasks") or []), *req.compare_flasks]))
    foods = list(dict.fromkeys([*(jd.get("foods") or []), *req.compare_foods]))
    potions = list(dict.fromkeys([*(jd.get("potions") or []), *req.compare_potions]))
    omnium_sets = [*(jd.get("omnium_sets") or []), *[o.model_dump() for o in req.compare_omnium]]

    combos = compute_unified_joint_combinations(
        parsed=parsed,
        selected_uids=req.selected_uids,
        include_empty_offhand=req.include_empty_offhand,
        flasks=flasks,
        foods=foods,
        potions=potions,
        omnium_sets=omnium_sets,
        gems=jd.get("gems"),
        enchants=jd.get("enchants"),
        include_gear_in_formula=True,
    )
    preset = ACCURACY_PRESETS.get(req.accuracy, ACCURACY_PRESETS["fast"])
    if combos["will_three_stage"]:
        est_seconds = round(
            combos["total_combinations"] * 0.045
            + SMART_SCREEN_MID_TOP_K * 0.14
            + SMART_SCREEN_TOP_K * preset["est_sec_per_set"],
            1,
        )
    elif combos["will_two_stage"]:
        est_seconds = round(
            combos["total_combinations"] * 0.08 + SMART_SCREEN_TOP_K * preset["est_sec_per_set"], 1
        )
    else:
        est_seconds = round(combos["total_combinations"] * preset["est_sec_per_set"], 1)
    return {
        "gear_count": combos["gear_count"],
        "enchant_count": combos["enchant_count"],
        "gem_count": combos["gem_count"],
        "omnium_count": combos["omnium_count"],
        "flask_count": combos["flask_count"],
        "food_count": combos["food_count"],
        "potion_count": combos["potion_count"],
        "total_combinations": combos["total_combinations"],
        "profilesets_count": combos["profilesets_count"],
        "formula": combos["formula"],
        "will_two_stage": combos["will_two_stage"],
        "will_three_stage": combos["will_three_stage"],
        "screening_stages": combos["screening_stages"],
        "smart_threshold": combos["smart_threshold"],
        "smart_mid_threshold": combos["smart_mid_threshold"],
        "smart_mid_top_k": combos["smart_mid_top_k"],
        "smart_top_k": combos["smart_top_k"],
        "batch_size": combos["batch_size"],
        "exceeds_limit": combos["exceeds_limit"],
        "warn_limit": WARN_TOP_GEAR_COMBINATIONS,
        "max_limit": combos["max_limit"],
        "estimated_seconds": est_seconds,
        "sample_names": [c["name"] for c in combos["combinations"][:8]],
    }


@app.post("/api/joint/preview")
@app.post("/api/consumable-matrix/preview")
async def api_consumable_matrix_preview(req: ConsumableMatrixPreviewRequest) -> dict[str, Any]:
    norm = normalize_joint_dimensions(
        flasks=req.flasks,
        foods=req.foods,
        potions=req.potions,
        omnium_sets=[o.model_dump() for o in req.omnium_sets],
        gems=req.gems.model_dump(),
        enchants=req.enchants,
    )
    total = norm["total"]
    is_stat_opt = req.scope == "stat_optimize"
    max_limit = MAX_STAT_OPT_JOINT_COMBOS if is_stat_opt else MAX_JOINT_COMBINATIONS
    exceeds = total > max_limit
    if is_stat_opt:
        will_two_stage = (not exceeds) and (total > STAT_OPT_SCREEN_THRESHOLD)
        will_three_stage = will_two_stage
        screening_stages = 3 if will_three_stage else 2
    else:
        will_two_stage = (not exceeds) and (total > SMART_SCREEN_THRESHOLD)
        will_three_stage = (not exceeds) and (total > SMART_SCREEN_MID_THRESHOLD)
        screening_stages = 3 if will_three_stage else (2 if will_two_stage else 1)

    preset = ACCURACY_PRESETS.get(req.accuracy, ACCURACY_PRESETS["fast"])
    if is_stat_opt:
        if total > STAT_OPT_SCREEN_THRESHOLD:
            est_seconds = round(total * 0.045 + 28.0, 1)
        else:
            est_seconds = round(12.0 + min(total, 24) * 1.1, 1) if total >= 2 else 25.0
    elif will_three_stage:
        est_seconds = round(
            total * 0.045 + SMART_SCREEN_MID_TOP_K * 0.14 + SMART_SCREEN_TOP_K * preset["est_sec_per_set"],
            1,
        )
    elif will_two_stage:
        est_seconds = round(total * 0.08 + SMART_SCREEN_TOP_K * preset["est_sec_per_set"], 1)
    else:
        est_seconds = round(max(0, total) * preset["est_sec_per_set"], 1)
    return {
        "total_combinations": total,
        "formula": norm["formula"],
        "will_two_stage": will_two_stage,
        "will_three_stage": will_three_stage,
        "screening_stages": screening_stages,
        "smart_threshold": STAT_OPT_SCREEN_THRESHOLD if is_stat_opt else SMART_SCREEN_THRESHOLD,
        "smart_mid_threshold": SMART_SCREEN_MID_THRESHOLD,
        "smart_mid_top_k": SMART_SCREEN_MID_TOP_K,
        "smart_top_k": STAT_OPT_SCREEN_TOP_K if is_stat_opt else SMART_SCREEN_TOP_K,
        "batch_size": SMART_SCREEN_BATCH_SIZE,
        "exceeds_limit": exceeds,
        "warn_limit": WARN_TOP_GEAR_COMBINATIONS,
        "max_limit": max_limit,
        "estimated_seconds": est_seconds,
    }


@app.post("/api/sims")
async def api_create_sim(req: CreateSimRequest) -> dict[str, Any]:
    try:
        job = queue_manager.enqueue(
            raw_profile=req.profile,
            mode=req.mode,
            options=req.options.model_dump(),
            top_gear_selected_uids=req.top_gear_selected_uids,
            top_gear_empty_offhand=req.top_gear_empty_offhand,
            top_gear_compare_flasks=req.top_gear_compare_flasks,
            top_gear_compare_foods=req.top_gear_compare_foods,
            top_gear_compare_potions=req.top_gear_compare_potions,
            top_gear_compare_omnium=[o.model_dump() for o in req.top_gear_compare_omnium],
            joint_dimensions=req.joint_dimensions.model_dump(),
            compare_sets=[c.model_dump() for c in req.compare_sets],
            override_talents=req.override_talents,
            override_omnium_talents=req.override_omnium_talents,
            strip_experimental=req.strip_experimental,
            stat_optimize_config=req.stat_optimize_config.model_dump(),
            consumable_matrix_config=req.consumable_matrix_config.model_dump(),
        )
        return {"run_id": job.run_id, "job": job.to_summary()}
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.get("/api/queue")
async def api_queue_status() -> dict[str, Any]:
    return queue_manager.get_queue_snapshot()


@app.get("/api/runs")
async def api_list_runs(limit: int = 50) -> dict[str, Any]:
    return {"runs": queue_manager.list_history(limit=min(200, max(1, limit)))}


@app.get("/api/runs/{run_id}")
async def api_get_run(run_id: str) -> dict[str, Any]:
    safe_id = Path(run_id).name
    if safe_id != run_id:
        raise HTTPException(status_code=400, detail="非法任务 ID")
    data = queue_manager.get_run(run_id)
    if not data:
        raise HTTPException(status_code=404, detail="未找到该模拟记录")
    return data


@app.get("/api/runs/{run_id}/stream")
async def api_stream_run(run_id: str):
    safe_id = Path(run_id).name
    if safe_id != run_id:
        raise HTTPException(status_code=400, detail="非法任务 ID")
    return StreamingResponse(
        queue_manager.subscribe_run(run_id),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )


@app.post("/api/runs/{run_id}/cancel")
async def api_cancel_run(run_id: str) -> dict[str, Any]:
    try:
        summary = await queue_manager.cancel_run(run_id)
        return {"job": summary}
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@app.delete("/api/runs/{run_id}")
async def api_delete_run(run_id: str) -> dict[str, Any]:
    safe_id = Path(run_id).name
    if safe_id != run_id:
        raise HTTPException(status_code=400, detail="非法任务 ID")
    try:
        deleted = queue_manager.delete_run(run_id)
    except RuntimeError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    if not deleted:
        raise HTTPException(status_code=404, detail="未找到该模拟记录")
    return {"deleted": True, "run_id": run_id}


@app.get("/api/runs/{run_id}/report")
async def api_get_html_report(run_id: str):
    if "/" in run_id or "\\" in run_id or ".." in run_id:
        raise HTTPException(status_code=400, detail="非法任务 ID")
    safe_id = Path(run_id).name
    if safe_id != run_id:
        raise HTTPException(status_code=400, detail="非法任务 ID")
    report_path = (RUNS_DIR / safe_id / "report.html").resolve()
    if not report_path.is_relative_to(RUNS_DIR.resolve()) or not report_path.is_file():
        raise HTTPException(status_code=404, detail="该任务的原生 HTML 报告不存在。")
    return FileResponse(report_path, media_type="text/html; charset=utf-8")


@app.get("/api/runs/{run_id}/input")
async def api_get_simc_input(run_id: str):
    if "/" in run_id or "\\" in run_id or ".." in run_id:
        raise HTTPException(status_code=400, detail="非法任务 ID")
    safe_id = Path(run_id).name
    if safe_id != run_id:
        raise HTTPException(status_code=400, detail="非法任务 ID")
    input_path = (RUNS_DIR / safe_id / "input.simc").resolve()
    if not input_path.is_relative_to(RUNS_DIR.resolve()) or not input_path.is_file():
        raise HTTPException(status_code=404, detail="未找到输入配置文件。")
    return FileResponse(input_path, media_type="text/plain; charset=utf-8")


# Serve static frontend assets locally (zero external CDN dependency)
if FRONTEND_DIR.is_dir():
    app.mount("/static", StaticFiles(directory=str(FRONTEND_DIR)), name="static")


@app.get("/", response_class=HTMLResponse)
async def serve_index():
    index_file = FRONTEND_DIR / "index.html"
    if not index_file.is_file():
        return HTMLResponse("<h1>SimC Forge WebUI 未找到前端文件</h1>", status_code=500)
    return FileResponse(index_file, media_type="text/html; charset=utf-8")
