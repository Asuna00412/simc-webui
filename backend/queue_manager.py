from __future__ import annotations

import asyncio
import json
import re
import shutil
import time
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, AsyncIterator

from .builder import build_simc_job_input, extract_results_from_json2
from .config import (
    RUNS_DIR,
    SIMC_PHASE_TIMEOUT_SECONDS,
    SMART_SCREEN_BATCH_SIZE,
    get_subprocess_kwargs,
)
from .consumable_matrix import run_consumable_matrix_job
from .engine import find_simc_binary
from .joint_runner import (
    _extract_user_iter_header,
    _run_simc_phase,
    _strip_sim_control_lines,
    _terminate_proc,
    run_joint_sim_job,
)
from .stat_optimizer import run_stat_optimization_job

PROGRESS_STAGE_RE = re.compile(
    r"^(.*?):\s*(\d+)/(\d+)\s*\[.*?\]\s*(\d+)/(\d+)"
)
PROGRESS_ERR_RE = re.compile(
    r"^(.*?):\s*(\d+)/(\d+)\s*\[.*?\]\s*([\d.]+)%"
)
PROGRESS_SIMPLE_RE = re.compile(
    r"^(Generating\s+[^:]+):\s*(\d+)/(\d+)"
)


@dataclass
class SimJob:
    run_id: str
    mode: str
    status: str  # queued | running | completed | failed | cancelled
    created_at: float
    character: dict[str, Any]
    options: dict[str, Any]
    simc_input: str
    parsed_profile: dict[str, Any]
    profileset_meta: dict[str, dict[str, Any]]
    blocked_lines: list[str] = field(default_factory=list)
    experimental_lines: list[str] = field(default_factory=list)
    strip_experimental: bool = False
    started_at: float | None = None
    finished_at: float | None = None
    progress: float = 0.0
    stage: str = "排队等待中"
    error: str | None = None
    result: dict[str, Any] | None = None
    has_html_report: bool = False
    logs: list[str] = field(default_factory=list)
    _cancel_requested: bool = False
    _proc: asyncio.subprocess.Process | None = None

    def to_summary(self) -> dict[str, Any]:
        return {
            "run_id": self.run_id,
            "mode": self.mode,
            "status": self.status,
            "created_at": self.created_at,
            "started_at": self.started_at,
            "finished_at": self.finished_at,
            "progress": round(self.progress, 1),
            "stage": self.stage,
            "character": self.character,
            "options": self.options,
            "blocked_lines": self.blocked_lines,
            "experimental_lines": self.experimental_lines,
            "strip_experimental": self.strip_experimental,
            "error": self.error,
            "result": self.result,
            "has_html_report": self.has_html_report,
            "report_url": f"/api/runs/{self.run_id}/report" if self.has_html_report else None,
        }


class JobQueueManager:
    def __init__(self) -> None:
        self._queue: asyncio.Queue[str] = asyncio.Queue()
        self._jobs: dict[str, SimJob] = {}
        self._subscribers: dict[str, list[asyncio.Queue[dict[str, Any]]]] = {}
        self._global_subscribers: list[asyncio.Queue[dict[str, Any]]] = []
        self._worker_task: asyncio.Task[None] | None = None
        self._current_run_id: str | None = None

    def start(self) -> None:
        if self._worker_task is None or self._worker_task.done():
            self._worker_task = asyncio.create_task(self._worker_loop())

    async def stop(self) -> None:
        if self._worker_task and not self._worker_task.done():
            self._worker_task.cancel()
            try:
                await self._worker_task
            except asyncio.CancelledError:
                pass

    def has_active_job(self) -> bool:
        return self._current_run_id is not None or not self._queue.empty()

    def get_queue_snapshot(self) -> dict[str, Any]:
        active = []
        for job in self._jobs.values():
            if job.status in ("queued", "running"):
                active.append(job.to_summary())
        active.sort(key=lambda x: x["created_at"])
        return {
            "running_id": self._current_run_id,
            "queued_count": sum(1 for j in active if j["status"] == "queued"),
            "active_jobs": active,
        }

    def enqueue(
        self,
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
    ) -> SimJob:
        built = build_simc_job_input(
            raw_profile=raw_profile,
            mode=mode,
            options=options,
            top_gear_selected_uids=top_gear_selected_uids,
            top_gear_empty_offhand=top_gear_empty_offhand,
            top_gear_compare_flasks=top_gear_compare_flasks,
            top_gear_compare_foods=top_gear_compare_foods,
            top_gear_compare_potions=top_gear_compare_potions,
            top_gear_compare_omnium=top_gear_compare_omnium,
            joint_dimensions=joint_dimensions,
            compare_sets=compare_sets,
            override_talents=override_talents,
            override_omnium_talents=override_omnium_talents,
            strip_experimental=strip_experimental,
            stat_optimize_config=stat_optimize_config,
            consumable_matrix_config=consumable_matrix_config,
        )

        run_id = time.strftime("%Y%m%d_%H%M%S") + "_" + uuid.uuid4().hex[:6]
        job = SimJob(
            run_id=run_id,
            mode=mode,
            status="queued",
            created_at=time.time(),
            character=built["parsed_profile"]["character"],
            options=built["normalized_options"],
            simc_input=built["simc_input"],
            parsed_profile=built["parsed_profile"],
            profileset_meta=built["profileset_meta"],
            blocked_lines=built["blocked_lines"],
            experimental_lines=built["experimental_lines"],
            strip_experimental=built["strip_experimental"],
        )

        run_dir = RUNS_DIR / run_id
        run_dir.mkdir(parents=True, exist_ok=True)
        (run_dir / "input.simc").write_text(job.simc_input, encoding="utf-8")
        self._persist_summary(job)

        self._jobs[run_id] = job
        self._queue.put_nowait(run_id)
        self._notify(run_id, {"type": "status", "job": job.to_summary()})
        return job

    def get_run(self, run_id: str) -> dict[str, Any] | None:
        if run_id in self._jobs:
            summary = self._jobs[run_id].to_summary()
            summary["logs"] = self._jobs[run_id].logs[-200:]
            return summary
        summary_path = RUNS_DIR / run_id / "summary.json"
        if summary_path.is_file():
            try:
                data = json.loads(summary_path.read_text(encoding="utf-8"))
                log_path = RUNS_DIR / run_id / "run.log"
                if log_path.is_file():
                    data["logs"] = log_path.read_text(encoding="utf-8", errors="replace").splitlines()[-200:]
                else:
                    data["logs"] = []
                return data
            except Exception:
                return None
        return None

    def list_history(self, limit: int = 50) -> list[dict[str, Any]]:
        items: list[dict[str, Any]] = []
        seen: set[str] = set()

        for run_id, job in self._jobs.items():
            seen.add(run_id)
            items.append(job.to_summary())

        if RUNS_DIR.is_dir():
            for child in RUNS_DIR.iterdir():
                if not child.is_dir() or child.name in seen:
                    continue
                summary_path = child / "summary.json"
                if not summary_path.is_file():
                    continue
                try:
                    data = json.loads(summary_path.read_text(encoding="utf-8"))
                    items.append(data)
                except Exception:
                    continue

        items.sort(key=lambda x: x.get("created_at", 0), reverse=True)
        return items[:limit]

    def delete_run(self, run_id: str) -> bool:
        if run_id == self._current_run_id:
            raise RuntimeError("正在运行中的任务无法直接删除，请先取消任务。")
        if run_id in self._jobs:
            if self._jobs[run_id].status == "queued":
                self._jobs[run_id]._cancel_requested = True
                self._jobs[run_id].status = "cancelled"
            del self._jobs[run_id]
        run_dir = RUNS_DIR / run_id
        if run_dir.is_dir():
            shutil.rmtree(run_dir, ignore_errors=True)
            return True
        return False

    async def cancel_run(self, run_id: str) -> dict[str, Any]:
        job = self._jobs.get(run_id)
        if not job:
            raise KeyError("任务不存在或已归档。")
        if job.status in ("completed", "failed", "cancelled"):
            return job.to_summary()

        job._cancel_requested = True
        job.stage = "正在取消任务..."
        if job._proc and job._proc.returncode is None:
            try:
                job._proc.terminate()
            except (ProcessLookupError, PermissionError, OSError):
                pass
        if job.status == "queued":
            job.status = "cancelled"
            job.finished_at = time.time()
            job.stage = "已取消"
            self._persist_summary(job)
        self._notify(run_id, {"type": "status", "job": job.to_summary()})
        return job.to_summary()

    async def subscribe_run(self, run_id: str) -> AsyncIterator[str]:
        q: asyncio.Queue[dict[str, Any]] = asyncio.Queue(maxsize=512)
        self._subscribers.setdefault(run_id, []).append(q)
        try:
            initial = self.get_run(run_id)
            if initial:
                yield f"data: {json.dumps({'type': 'snapshot', 'job': initial}, ensure_ascii=False)}\n\n"
                if initial.get("status") in ("completed", "failed", "cancelled"):
                    return
            while True:
                try:
                    event = await asyncio.wait_for(q.get(), timeout=15.0)
                    yield f"data: {json.dumps(event, ensure_ascii=False)}\n\n"
                    if event.get("type") in ("done", "error", "cancelled"):
                        break
                except asyncio.TimeoutError:
                    yield ": keepalive\n\n"
        finally:
            subs = self._subscribers.get(run_id, [])
            if q in subs:
                subs.remove(q)

    def _notify(self, run_id: str, payload: dict[str, Any]) -> None:
        for q in list(self._subscribers.get(run_id, [])):
            try:
                q.put_nowait(payload)
            except asyncio.QueueFull:
                pass

    def _persist_summary(self, job: SimJob) -> None:
        run_dir = RUNS_DIR / job.run_id
        run_dir.mkdir(parents=True, exist_ok=True)
        tmp = run_dir / "summary.json.tmp"
        tmp.write_text(json.dumps(job.to_summary(), ensure_ascii=False, indent=2), encoding="utf-8")
        tmp.replace(run_dir / "summary.json")

    async def _worker_loop(self) -> None:
        while True:
            run_id = await self._queue.get()
            job = self._jobs.get(run_id)
            if not job or job._cancel_requested or job.status == "cancelled":
                self._queue.task_done()
                continue

            self._current_run_id = run_id
            try:
                await self._execute_job(job)
            except Exception as exc:
                job.status = "failed"
                job.error = str(exc)
                job.stage = "模拟失败"
                job.finished_at = time.time()
                self._persist_summary(job)
                self._notify(run_id, {"type": "error", "job": job.to_summary()})
            finally:
                self._current_run_id = None
                self._queue.task_done()

    def _parse_progress_line(self, line: str, job: SimJob) -> bool:
        m = PROGRESS_STAGE_RE.match(line)
        if m:
            label = m.group(1).strip()
            stage_cur, stage_tot = int(m.group(2)), max(1, int(m.group(3)))
            iter_cur, iter_tot = int(m.group(4)), max(1, int(m.group(5)))
            stage_frac = min(1.0, iter_cur / iter_tot)
            pct = ((stage_cur - 1) + stage_frac) / stage_tot * 96.0
            job.progress = max(job.progress, min(98.0, pct))
            job.stage = f"{label} ({stage_cur}/{stage_tot}) · 迭代 {iter_cur}/{iter_tot}"
            return True

        m2 = PROGRESS_ERR_RE.match(line)
        if m2:
            label = m2.group(1).strip()
            stage_cur, stage_tot = int(m2.group(2)), max(1, int(m2.group(3)))
            sub_pct = min(100.0, float(m2.group(4))) / 100.0
            pct = ((stage_cur - 1) + sub_pct) / stage_tot * 96.0
            job.progress = max(job.progress, min(98.0, pct))
            job.stage = f"{label} ({stage_cur}/{stage_tot}) · {m2.group(4)}%"
            return True

        m3 = PROGRESS_SIMPLE_RE.match(line)
        if m3:
            label = m3.group(1).strip()
            stage_cur, stage_tot = int(m3.group(2)), max(1, int(m3.group(3)))
            pct = (stage_cur - 0.5) / stage_tot * 96.0
            job.progress = max(job.progress, min(98.0, pct))
            job.stage = f"{label} ({stage_cur}/{stage_tot})"
            return True

        return False

    async def _execute_job(self, job: SimJob) -> None:
        run_dir = RUNS_DIR / job.run_id
        input_path = run_dir / "input.simc"
        json_path = run_dir / "output.json"
        html_path = run_dir / "report.html"
        log_path = run_dir / "run.log"

        simc_bin = find_simc_binary()
        job.status = "running"
        job.started_at = time.time()
        job.progress = 2.0
        job.stage = "启动 SimulationCraft 引擎..."
        self._persist_summary(job)
        self._notify(job.run_id, {"type": "status", "job": job.to_summary()})

        if job.mode == "stat_optimize":
            await run_stat_optimization_job(
                job=job,
                simc_bin=simc_bin,
                run_dir=run_dir,
                notify_cb=self._notify,
                persist_cb=self._persist_summary,
            )
            if job._cancel_requested and job.status != "cancelled":
                job.status = "cancelled"
                job.stage = "已由用户取消"
                job.finished_at = time.time()
                self._persist_summary(job)
                self._notify(job.run_id, {"type": "cancelled", "job": job.to_summary()})
            return

        if job.options.get("joint_sim_meta"):
            await run_joint_sim_job(
                job=job,
                simc_bin=simc_bin,
                run_dir=run_dir,
                notify_cb=self._notify,
                persist_cb=self._persist_summary,
            )
            if job._cancel_requested and job.status != "cancelled":
                job.status = "cancelled"
                job.stage = "已由用户取消"
                job.finished_at = time.time()
                self._persist_summary(job)
                self._notify(job.run_id, {"type": "cancelled", "job": job.to_summary()})
            return

        if job.mode == "consumable_matrix":
            await run_consumable_matrix_job(
                job=job,
                simc_bin=simc_bin,
                run_dir=run_dir,
                notify_cb=self._notify,
                persist_cb=self._persist_summary,
            )
            if job._cancel_requested and job.status != "cancelled":
                job.status = "cancelled"
                job.stage = "已由用户取消"
                job.finished_at = time.time()
                self._persist_summary(job)
                self._notify(job.run_id, {"type": "cancelled", "job": job.to_summary()})
            return

        if job.mode == "compare" and len(job.profileset_meta) > SMART_SCREEN_BATCH_SIZE:
            await self._execute_sharded_compare_job(job, simc_bin, run_dir, json_path, html_path, log_path)
            if job._cancel_requested and job.status != "cancelled":
                job.status = "cancelled"
                job.stage = "已由用户取消"
                job.finished_at = time.time()
                self._persist_summary(job)
                self._notify(job.run_id, {"type": "cancelled", "job": job.to_summary()})
            return

        # Safe argument list execution (NEVER shell=True)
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

        raw_log_lines: list[str] = []
        last_emit = 0.0
        buf = ""
        deadline = time.monotonic() + SIMC_PHASE_TIMEOUT_SECONDS

        assert proc.stdout is not None
        try:
            while True:
                if job._cancel_requested:
                    await _terminate_proc(proc)
                    break
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    await _terminate_proc(proc)
                    raise RuntimeError(f"SimC 执行超时（超过 {SIMC_PHASE_TIMEOUT_SECONDS} 秒）")
                try:
                    chunk = await asyncio.wait_for(proc.stdout.read(512), timeout=min(1.0, remaining))
                except asyncio.TimeoutError:
                    continue
                if not chunk:
                    break
                text = chunk.decode("utf-8", errors="replace")
                buf += text
                parts = re.split(r"[\r\n]+", buf)
                buf = parts[-1]
                for line in parts[:-1]:
                    s = line.strip()
                    if not s:
                        continue
                    is_prog = self._parse_progress_line(s, job)
                    if not is_prog:
                        raw_log_lines.append(s)
                        job.logs.append(s)
                        if len(job.logs) > 300:
                            job.logs = job.logs[-300:]

                    now = time.time()
                    if now - last_emit >= 0.12 or not is_prog:
                        last_emit = now
                        self._notify(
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

        log_path.write_text("\n".join(raw_log_lines), encoding="utf-8")

        if job._cancel_requested:
            job.status = "cancelled"
            job.stage = "已由用户取消"
            job.finished_at = time.time()
            self._persist_summary(job)
            self._notify(job.run_id, {"type": "cancelled", "job": job.to_summary()})
            return

        if rc != 0 or not json_path.is_file():
            err_lines = [l for l in raw_log_lines if "Error" in l or "Unable" in l or "invalid" in l.lower()]
            err_msg = "\n".join(err_lines[-6:]) if err_lines else f"SimC 退出码 {rc}，未生成结果文件。"
            if "expansion talent" in err_msg.lower() or "omnium_talents" in err_msg.lower():
                err_msg += "\n提示：检测到实验性天赋字段报错，请尝试勾选「兼容清洗」开关后重试，或点击顶部按钮更新 SimC 引擎。"
            job.status = "failed"
            job.error = err_msg
            job.stage = "模拟执行出错"
            job.finished_at = time.time()
            self._persist_summary(job)
            self._notify(job.run_id, {"type": "error", "job": job.to_summary()})
            return

        job.progress = 99.0
        job.stage = "解析模拟报告与伤害构成..."
        self._notify(job.run_id, {"type": "progress", "progress": 99.0, "stage": job.stage})

        json2_data = json.loads(json_path.read_text(encoding="utf-8", errors="replace"))
        result = extract_results_from_json2(
            json2_data=json2_data,
            mode=job.mode,
            parsed_profile=job.parsed_profile,
            profileset_meta=job.profileset_meta,
        )

        job.result = result
        job.has_html_report = html_path.is_file()
        job.progress = 100.0
        job.status = "completed"
        job.stage = "模拟完成"
        job.finished_at = time.time()
        self._persist_summary(job)
        self._notify(job.run_id, {"type": "done", "job": job.to_summary()})

    async def _execute_sharded_compare_job(
        self,
        job: SimJob,
        simc_bin: str,
        run_dir: Path,
        json_path: Path,
        html_path: Path,
        log_path: Path,
    ) -> None:
        t0 = time.time()
        raw_log_lines: list[str] = []
        clean_base = _strip_sim_control_lines(job.simc_input)
        user_iters_line, user_te_line = _extract_user_iter_header(job.simc_input)

        entries = list(job.profileset_meta.items())
        total_sets = len(entries)
        batch_size = SMART_SCREEN_BATCH_SIZE
        batches = [entries[i : i + batch_size] for i in range(0, total_sets, batch_size)]
        n_batches = len(batches)

        merged_json: dict[str, Any] | None = None
        all_ps_results: list[dict[str, Any]] = []
        done = 0

        for b_idx, batch in enumerate(batches, start=1):
            if job._cancel_requested:
                return
            pct_start = 4.0 + 92.0 * ((b_idx - 1) / n_batches)
            pct_end = 4.0 + 92.0 * (b_idx / n_batches)
            ps_lines = ["profileset_metric=dps"]
            for cname, meta in batch:
                for sline in meta.get("snippet_lines") or []:
                    ps_lines.append(f'profileset."{cname}"+={sline}')
            b_simc = f"{user_iters_line}\n{user_te_line}\n{clean_base}\n" + "\n".join(ps_lines) + "\n"
            b_in = run_dir / f"compare_batch_{b_idx:02d}.simc"
            b_json = run_dir / f"compare_batch_{b_idx:02d}.json"
            b_in.write_text(b_simc, encoding="utf-8")

            next_done = done + len(batch)
            b_label = f"分片方案对比：第 {b_idx}/{n_batches} 批 ({next_done}/{total_sets} 组)"
            b_data = await _run_simc_phase(
                job=job,
                simc_bin=simc_bin,
                simc_path=b_in,
                json_path=b_json,
                html_path=html_path if b_idx == 1 else None,
                text_path=None,
                run_dir=run_dir,
                stage_label=b_label,
                pct_start=pct_start,
                pct_end=pct_end,
                notify_cb=self._notify,
                raw_log_lines=raw_log_lines,
            )
            if job._cancel_requested:
                return
            if merged_json is None:
                merged_json = b_data
            all_ps_results.extend(b_data.get("sim", {}).get("profilesets", {}).get("results", []))
            done = next_done

        log_path.write_text("\n".join(raw_log_lines), encoding="utf-8")
        if not merged_json:
            raise RuntimeError("分片对比未生成有效结果。")
        merged_json.setdefault("sim", {}).setdefault("profilesets", {})["results"] = all_ps_results
        merged_json["sim"].setdefault("statistics", {})["elapsed_time_seconds"] = round(time.time() - t0, 2)
        json_path.write_text(json.dumps(merged_json, ensure_ascii=False), encoding="utf-8")

        result = extract_results_from_json2(
            json2_data=merged_json,
            mode=job.mode,
            parsed_profile=job.parsed_profile,
            profileset_meta=job.profileset_meta,
        )
        job.result = result
        job.has_html_report = html_path.is_file()
        job.progress = 100.0
        job.status = "completed"
        job.stage = f"分片方案对比完成 ({total_sets} 组)"
        job.finished_at = time.time()
        self._persist_summary(job)
        self._notify(job.run_id, {"type": "done", "job": job.to_summary()})


queue_manager = JobQueueManager()
