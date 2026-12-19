from __future__ import annotations

import os
import platform
import subprocess
from pathlib import Path
from typing import Any

BASE_DIR = Path(__file__).resolve().parent.parent
FRONTEND_DIR = BASE_DIR / "frontend"
DATA_DIR = BASE_DIR / "data"
RUNS_DIR = DATA_DIR / "runs"
LOGS_DIR = BASE_DIR / "logs"
LOCAL_SIMC_DIR = BASE_DIR / "simc"
LOCAL_SIMS_DIR = BASE_DIR / "sims"

SIMC_HOME = Path(os.environ.get("SIMC_HOME", str(Path.home() / "simc")))
SIMC_SIMS_DIR = Path(os.environ.get("SIMC_SIMS_DIR", str(SIMC_HOME / "sims")))

HOST = os.environ.get("SIMC_WEBUI_HOST", "0.0.0.0")
PORT = int(os.environ.get("SIMC_WEBUI_PORT", "8765"))

CPU_COUNT = os.cpu_count() or 8
_raw_threads = min(14, max(4, CPU_COUNT - 4)) if CPU_COUNT >= 12 else max(2, CPU_COUNT - 2)
DEFAULT_THREADS = max(1, min(CPU_COUNT, _raw_threads))


def is_windows() -> bool:
    return os.name == "nt" or platform.system().lower() == "windows"


def get_subprocess_kwargs() -> dict[str, Any]:
    """Return platform-safe extra kwargs for subprocess / asyncio subprocess calls."""
    if is_windows():
        flags = getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0) | getattr(
            subprocess, "CREATE_NO_WINDOW", 0
        )
        if flags:
            return {"creationflags": flags}
    return {}


def get_sims_search_dirs() -> list[Path]:
    """
    Return ordered, deduplicated candidate directories for local .simc profiles.
    Supports both project-local `BASE_DIR/sims` and `Path.home()/simc/sims` (plus env overrides).
    Non-existent directories are skipped gracefully by callers.
    """
    raw_candidates: list[Path] = []
    env_sims = os.environ.get("SIMC_SIMS_DIR", "").strip()
    if env_sims:
        raw_candidates.append(Path(env_sims))
    if is_windows():
        raw_candidates.append(LOCAL_SIMS_DIR)
        raw_candidates.append(SIMC_SIMS_DIR)
        raw_candidates.append(Path.home() / "simc" / "sims")
    else:
        raw_candidates.append(SIMC_SIMS_DIR)
        raw_candidates.append(LOCAL_SIMS_DIR)
        raw_candidates.append(Path.home() / "simc" / "sims")

    seen: set[str] = set()
    result: list[Path] = []
    for cand in raw_candidates:
        try:
            key = str(cand.resolve()).lower() if is_windows() else str(cand.resolve())
        except OSError:
            key = str(cand)
        if key not in seen:
            seen.add(key)
            result.append(cand)
    return result


SMART_SCREEN_THRESHOLD = 96
SMART_SCREEN_MID_THRESHOLD = 300
SMART_SCREEN_MID_TOP_K = 72
SMART_SCREEN_TOP_K = 24
SMART_SCREEN_BATCH_SIZE = 200

STAT_OPT_SCREEN_THRESHOLD = 24
STAT_OPT_SCREEN_TOP_K = 16

MAX_COMBINATIONS_LIMIT = 2000
MAX_TOP_GEAR_COMBINATIONS = MAX_COMBINATIONS_LIMIT
MAX_JOINT_COMBINATIONS = MAX_COMBINATIONS_LIMIT
MAX_STAT_OPT_JOINT_COMBOS = MAX_COMBINATIONS_LIMIT
WARN_TOP_GEAR_COMBINATIONS = 96
MAX_COMPARE_PROFILESETS = MAX_COMBINATIONS_LIMIT
MAX_PROFILE_BYTES = 512 * 1024  # 512 KB

SIMC_PHASE_TIMEOUT_SECONDS = 1800  # 30 min per simc subprocess phase
SIMC_JOB_TIMEOUT_SECONDS = 3600    # 60 min total per large batch job

NIGHTLY_INDEX_URL = "http://downloads.simulationcraft.org/nightly/?C=M;O=D"
NIGHTLY_BASE_URL = "http://downloads.simulationcraft.org/nightly/"
GITHUB_COMMITS_URL = "https://api.github.com/repos/simulationcraft/simc/commits?sha=midnight&per_page=5"

RUNS_DIR.mkdir(parents=True, exist_ok=True)
LOGS_DIR.mkdir(parents=True, exist_ok=True)
LOCAL_SIMS_DIR.mkdir(parents=True, exist_ok=True)
