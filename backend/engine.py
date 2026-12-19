from __future__ import annotations

import asyncio
import json
import os
import platform
import re
import shutil
import socket
import struct
import subprocess
import tempfile
import time
import zipfile
from pathlib import Path
from typing import Any

import httpx

from .config import (
    BASE_DIR,
    CPU_COUNT,
    DEFAULT_THREADS,
    GITHUB_COMMITS_URL,
    LOCAL_SIMC_DIR,
    NIGHTLY_BASE_URL,
    NIGHTLY_INDEX_URL,
    PORT,
    SIMC_HOME,
    get_subprocess_kwargs,
    is_windows,
)

_cached_engine_info: dict[str, Any] | None = None
_cached_at: float = 0.0
_CACHE_TTL_SEC = 120.0


def _is_valid_simc_binary(path: Path, win: bool | None = None) -> bool:
    use_win = is_windows() if win is None else win
    try:
        if not path.is_file():
            return False
        if use_win:
            return True
        return os.access(path, os.X_OK)
    except OSError:
        return False


def _find_in_dir_or_subdir(directory: Path, exe_name: str, win: bool) -> Path | None:
    direct = directory / exe_name
    if _is_valid_simc_binary(direct, win):
        return direct
    if directory.is_dir():
        try:
            for child in sorted(directory.iterdir()):
                if child.is_dir():
                    nested = child / exe_name
                    if _is_valid_simc_binary(nested, win):
                        return nested
        except OSError:
            pass
    return None


def find_simc_binary() -> str:
    win = is_windows()
    exe_name = "simc.exe" if win else "simc"

    # 1. Explicit SIMC_BIN environment variable
    env_bin = os.environ.get("SIMC_BIN", "").strip()
    if env_bin:
        env_path = Path(env_bin)
        if env_path.is_dir():
            cand = env_path / exe_name
            if _is_valid_simc_binary(cand, win):
                return str(cand)
        elif _is_valid_simc_binary(env_path, win):
            return str(env_path)

    # 2. Project-local simc directory: BASE_DIR/simc/simc(.exe) (or 1-level extracted subfolder)
    local_found = _find_in_dir_or_subdir(LOCAL_SIMC_DIR, exe_name, win)
    if local_found:
        return str(local_found)

    # 3. SIMC_HOME / Path.home() / "simc"
    home_dirs: list[Path] = [SIMC_HOME]
    default_home = Path.home() / "simc"
    if default_home != SIMC_HOME:
        home_dirs.append(default_home)
    for hdir in home_dirs:
        found_home = _find_in_dir_or_subdir(hdir, exe_name, win)
        if found_home:
            return str(found_home)

    # 4. System PATH lookup
    which_names = ("simc.exe", "simc") if win else ("simc",)
    for name in which_names:
        found = shutil.which(name)
        if found and _is_valid_simc_binary(Path(found), win):
            return found

    # 5. Windows common installation directories
    if win:
        win_candidates = [
            Path(r"C:\simc\simc.exe"),
            Path(r"C:\Program Files\SimulationCraft\simc.exe"),
            Path(r"C:\Program Files (x86)\SimulationCraft\simc.exe"),
            BASE_DIR / "simc.exe",
        ]
        prog_files = os.environ.get("ProgramFiles")
        if prog_files:
            win_candidates.append(Path(prog_files) / "SimulationCraft" / "simc.exe")
        local_app = os.environ.get("LOCALAPPDATA")
        if local_app:
            win_candidates.append(Path(local_app) / "SimulationCraft" / "simc.exe")
        for cand in win_candidates:
            if _is_valid_simc_binary(cand, win=True):
                return str(cand)
        return str(LOCAL_SIMC_DIR / "simc.exe")

    return str(SIMC_HOME / "simc")


def _is_usable_lan_ip(ip: str) -> bool:
    if not ip:
        return False
    if ip in ("127.0.0.1", "0.0.0.0"):
        return False
    if ip.startswith("169.254.") or ip.startswith("198.18."):
        return False
    return True


def get_local_ips() -> list[str]:
    ips: list[str] = []

    def add_ip(ip: str) -> None:
        if _is_usable_lan_ip(ip) and ip not in ips:
            ips.append(ip)

    # 1. Cross-platform UDP route probe (does not transmit any packet)
    for target_host in ("223.5.5.5", "8.8.8.8"):
        try:
            with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
                s.settimeout(0.3)
                s.connect((target_host, 80))
                add_ip(s.getsockname()[0])
                if ips:
                    break
        except Exception:
            pass

    # 2. Hostname IPv4 addresses via stdlib socket
    try:
        for info in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET):
            add_ip(info[4][0])
    except Exception:
        pass

    # 3. OS-specific fallback / multi-NIC enumeration
    if is_windows():
        if not ips:
            try:
                out = subprocess.check_output(
                    ["ipconfig"],
                    text=True,
                    encoding="utf-8",
                    errors="replace",
                    stderr=subprocess.DEVNULL,
                    timeout=5,
                    **get_subprocess_kwargs(),
                )
                for line in out.splitlines():
                    if "IPv4" in line or "IP Address" in line:
                        m = re.search(r"(\d+\.\d+\.\d+\.\d+)", line)
                        if m:
                            add_ip(m.group(1))
            except Exception:
                pass
    else:
        try:
            out = subprocess.check_output(
                ["ifconfig"],
                text=True,
                encoding="utf-8",
                errors="replace",
                stderr=subprocess.DEVNULL,
                timeout=5,
            )
            for line in out.splitlines():
                m = re.match(r"^\s+inet\s+(\d+\.\d+\.\d+\.\d+)\s+", line)
                if m:
                    add_ip(m.group(1))
        except Exception:
            try:
                out = subprocess.check_output(
                    ["ip", "-4", "-o", "addr", "show"],
                    text=True,
                    encoding="utf-8",
                    errors="replace",
                    stderr=subprocess.DEVNULL,
                    timeout=5,
                )
                for line in out.splitlines():
                    m = re.search(r"\binet\s+(\d+\.\d+\.\d+\.\d+)/", line)
                    if m:
                        add_ip(m.group(1))
            except Exception:
                pass

    return ips


def _probe_pe_arch(simc_bin: str) -> str | None:
    """Inspect Windows PE header machine type directly without external commands."""
    try:
        with open(simc_bin, "rb") as f:
            dos = f.read(64)
            if len(dos) < 64 or dos[:2] != b"MZ":
                return None
            pe_offset = struct.unpack("<I", dos[60:64])[0]
            f.seek(pe_offset)
            pe_hdr = f.read(6)
            if len(pe_hdr) < 6 or pe_hdr[:4] != b"PE\x00\x00":
                return None
            machine = struct.unpack("<H", pe_hdr[4:6])[0]
            return {
                0x8664: "Windows x64 (x86_64)",
                0xAA64: "Windows ARM64",
                0x014C: "Windows x86 (32-bit)",
            }.get(machine, f"Windows PE (0x{machine:04x})")
    except Exception:
        return None


def _probe_binary_arch(simc_bin: str) -> str:
    if is_windows():
        pe_arch = _probe_pe_arch(simc_bin)
        if pe_arch:
            return pe_arch
        return f"Windows ({platform.machine() or 'x64'})"
    try:
        out = subprocess.check_output(
            ["file", simc_bin],
            text=True,
            encoding="utf-8",
            errors="replace",
            stderr=subprocess.DEVNULL,
            timeout=5,
        )
        if "arm64" in out and "x86_64" in out:
            return "Universal (arm64 + x86_64)"
        if "arm64" in out:
            return "Apple Silicon (arm64)"
        if "x86_64" in out:
            return "x86_64"
    except Exception:
        pass
    return platform.machine()


def probe_engine_info(force: bool = False) -> dict[str, Any]:
    global _cached_engine_info, _cached_at
    now = time.time()
    if not force and _cached_engine_info and (now - _cached_at) < _CACHE_TTL_SEC:
        return _cached_engine_info

    simc_bin = find_simc_binary()
    win = is_windows()
    exists = _is_valid_simc_binary(Path(simc_bin), win)

    info: dict[str, Any] = {
        "available": exists,
        "os_platform": "Windows" if win else platform.system(),
        "binary_path": simc_bin,
        "binary_arch": _probe_binary_arch(simc_bin) if exists else "unknown",
        "simc_version": "unknown",
        "wow_version": "unknown",
        "wow_major_minor": "unknown",
        "wow_build": 0,
        "hotfix_date": "",
        "ptr_version": "",
        "git_revision": "",
        "git_branch": "",
        "build_date": "",
        "raw_banner": "",
        "supports_12_1_7": False,
        "cpu_count": CPU_COUNT,
        "default_threads": DEFAULT_THREADS,
        "hostname": platform.node(),
        "local_ips": get_local_ips(),
        "port": PORT,
    }

    if not exists:
        _cached_engine_info = info
        _cached_at = now
        return info

    try:
        with tempfile.TemporaryDirectory(prefix="simc_probe_") as td:
            json_path = Path(td) / "probe.json"
            proc = subprocess.run(
                [
                    simc_bin,
                    "priest=probe",
                    "level=90",
                    "spec=shadow",
                    "iterations=1",
                    "threads=1",
                    "max_time=10",
                    f"json2={json_path}",
                ],
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=20,
                **get_subprocess_kwargs(),
            )
            first_line = ""
            for line in ((proc.stdout or "") + "\n" + (proc.stderr or "")).splitlines():
                if "SimulationCraft" in line:
                    first_line = line.strip()
                    break
            info["raw_banner"] = first_line

            if json_path.is_file():
                data = json.loads(json_path.read_text(encoding="utf-8", errors="replace"))
                info["simc_version"] = data.get("version", "unknown")
                info["git_revision"] = data.get("git_revision", "")
                info["git_branch"] = data.get("git_branch", "")
                info["build_date"] = data.get("build_date", "")
                dbc = data.get("sim", {}).get("options", {}).get("dbc", {})
                live = dbc.get("Live", {})
                ptr = dbc.get("PTR", {})
                wow_ver = live.get("wow_version", "")
                info["wow_version"] = wow_ver or "unknown"
                info["wow_build"] = int(live.get("build_level", 0) or 0)
                info["hotfix_date"] = live.get("hotfix_date", "")
                info["ptr_version"] = ptr.get("wow_version", "")
                if wow_ver:
                    parts = wow_ver.split(".")
                    info["wow_major_minor"] = ".".join(parts[:3]) if len(parts) >= 3 else wow_ver
                    info["supports_12_1_7"] = wow_ver.startswith("12.1.7") or info["wow_build"] >= 71423
    except Exception as exc:
        info["probe_error"] = str(exc)

    _cached_engine_info = info
    _cached_at = now
    return info


def parse_nightly_listing(html: str, target_platform: str | None = None) -> dict[str, str] | None:
    """
    Parse SimulationCraft Apache Nightly directory HTML for the newest matching build.
    - Windows: matches `simc-*-win64.(7z|zip)` (e.g. `simc-1210.01.5f60698-win64.7z`)
    - macOS:   matches `simc-*-macos-<rev>.dmg` (e.g. `simc-1210-01-macos-5f60698.dmg`)
    """
    plat = (target_platform or ("Windows" if is_windows() else platform.system())).lower()
    if plat == "windows":
        # Prefer standard win64 builds (supports both .zip and .7z, hash before or after -win64)
        pattern_win = re.compile(
            r'href="(simc-[^"]*(?:[.-]([0-9a-f]{6,12})-win64|-win64-([0-9a-f]{6,12}))\.(?:zip|7z))"[^>]*>[^<]+</a></td>'
            r'\s*<td[^>]*>\s*([^<]+?)\s*</td>'
            r'\s*<td[^>]*>\s*([^<]+?)\s*</td>',
            re.IGNORECASE,
        )
        m = pattern_win.search(html)
        if m:
            filename = m.group(1)
            rev = (m.group(2) or m.group(3) or "").lower()
            dt_str, size_str = m.group(4).strip(), m.group(5).strip()
            return {
                "filename": filename,
                "revision": rev,
                "date": dt_str,
                "size": size_str,
                "download_url": NIGHTLY_BASE_URL + filename,
            }
        # Fallback: any win64 .zip/.7z listing row
        pattern_win_fallback = re.compile(
            r'href="(simc-[^"]*-win64[^"]*\.(?:zip|7z))"[^>]*>[^<]+</a></td>'
            r'\s*<td[^>]*>\s*([^<]+?)\s*</td>'
            r'\s*<td[^>]*>\s*([^<]+?)\s*</td>',
            re.IGNORECASE,
        )
        m2 = pattern_win_fallback.search(html)
        if m2:
            filename = m2.group(1)
            rev_m = re.search(r"[.-]([0-9a-f]{6,12})(?:[.-]|$)", filename, re.IGNORECASE)
            return {
                "filename": filename,
                "revision": rev_m.group(1).lower() if rev_m else "",
                "date": m2.group(2).strip(),
                "size": m2.group(3).strip(),
                "download_url": NIGHTLY_BASE_URL + filename,
            }
        return None

    # Default / macOS DMG listing
    pattern_mac = re.compile(
        r'href="(simc-[^"]+-macos-([0-9a-f]{6,12})\.dmg)"[^>]*>[^<]+</a></td>'
        r'\s*<td[^>]*>\s*([^<]+?)\s*</td>'
        r'\s*<td[^>]*>\s*([^<]+?)\s*</td>',
        re.IGNORECASE,
    )
    m = pattern_mac.search(html)
    if m:
        filename, rev, dt_str, size_str = m.group(1), m.group(2).lower(), m.group(3).strip(), m.group(4).strip()
        return {
            "filename": filename,
            "revision": rev,
            "date": dt_str,
            "size": size_str,
            "download_url": NIGHTLY_BASE_URL + filename,
        }
    return None


async def check_nightly_update() -> dict[str, Any]:
    current = probe_engine_info()
    current_rev = (current.get("git_revision") or "").lower()
    win = is_windows()
    target_plat = "Windows" if win else platform.system()

    result: dict[str, Any] = {
        "platform": target_plat,
        "installed": bool(current.get("available")),
        "current_revision": current_rev,
        "current_wow_version": current.get("wow_version"),
        "latest_filename": None,
        "latest_revision": None,
        "latest_date": None,
        "latest_size": None,
        "download_url": None,
        "update_available": False,
        "latest_commit_message": None,
        "checked_at": time.strftime("%Y-%m-%d %H:%M:%S"),
    }

    async with httpx.AsyncClient(timeout=20.0, follow_redirects=True) as client:
        resp = await client.get(NIGHTLY_INDEX_URL)
        resp.raise_for_status()
        html = resp.text

        parsed = parse_nightly_listing(html, target_platform=target_plat)
        if parsed:
            rev = parsed["revision"]
            result["latest_filename"] = parsed["filename"]
            result["latest_revision"] = rev
            result["latest_date"] = parsed["date"]
            result["latest_size"] = parsed["size"]
            result["download_url"] = parsed["download_url"]
            if not current.get("available"):
                result["update_available"] = True
            else:
                result["update_available"] = bool(
                    rev and current_rev and not current_rev.startswith(rev) and not rev.startswith(current_rev)
                )

        # Optionally fetch latest midnight commit message from GitHub (non-fatal)
        try:
            gh = await client.get(GITHUB_COMMITS_URL, headers={"Accept": "application/vnd.github+json"})
            if gh.status_code == 200:
                commits = gh.json()
                if isinstance(commits, list) and commits:
                    top = commits[0]
                    result["latest_commit_message"] = top.get("commit", {}).get("message", "").splitlines()[0]
                    result["github_head_sha"] = top.get("sha", "")[:8]
        except Exception:
            pass

    return result


def _find_7z_executable() -> str | None:
    for name in ("7z", "7za", "7zz"):
        found = shutil.which(name)
        if found:
            return found
    if is_windows():
        for cand in (
            Path(r"C:\Program Files\7-Zip\7z.exe"),
            Path(r"C:\Program Files (x86)\7-Zip\7z.exe"),
        ):
            if cand.is_file():
                return str(cand)
    return None


def _get_windows_install_dir() -> Path:
    if os.environ.get("SIMC_HOME", "").strip():
        return Path(os.environ["SIMC_HOME"].strip())
    return LOCAL_SIMC_DIR


async def _extract_windows_archive(archive_path: Path, extract_dir: Path) -> bool:
    suffix = archive_path.suffix.lower()
    if suffix == ".zip":
        with zipfile.ZipFile(archive_path, "r") as zf:
            zf.extractall(extract_dir)
        return True

    if suffix == ".7z":
        # 1. Try 7-Zip CLI
        seven_z = _find_7z_executable()
        if seven_z:
            proc = await asyncio.create_subprocess_exec(
                seven_z,
                "x",
                str(archive_path),
                f"-o{extract_dir}",
                "-y",
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
                **get_subprocess_kwargs(),
            )
            await proc.communicate()
            if proc.returncode == 0 and any(extract_dir.rglob("simc.exe")):
                return True

        # 2. Try Windows 11 built-in libarchive tar.exe
        tar_bin = shutil.which("tar")
        if tar_bin:
            proc = await asyncio.create_subprocess_exec(
                tar_bin,
                "-xf",
                str(archive_path),
                "-C",
                str(extract_dir),
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
                **get_subprocess_kwargs(),
            )
            await proc.communicate()
            if proc.returncode == 0 and any(extract_dir.rglob("simc.exe")):
                return True

        # 3. Try optional py7zr if present in environment
        try:
            import py7zr  # type: ignore[import-not-found]

            with py7zr.SevenZipFile(archive_path, mode="r") as z7:
                z7.extractall(path=extract_dir)
            if any(extract_dir.rglob("simc.exe")):
                return True
        except Exception:
            pass

    return False


async def _upgrade_windows_nightly(check: dict[str, Any]) -> dict[str, Any]:
    download_url = check.get("download_url")
    filename = check.get("latest_filename")
    if not download_url or not filename:
        raise RuntimeError(
            "未能从 SimulationCraft 官方 Nightly 镜像解析到 Windows (win64) 安装包链接。"
            "请手动访问 http://downloads.simulationcraft.org/nightly/ 下载 win64 构建并解压到 simc-webui\\simc\\simc.exe。"
        )

    install_dir = _get_windows_install_dir()
    install_dir.mkdir(parents=True, exist_ok=True)
    tmp_dir = Path(tempfile.mkdtemp(prefix="simc_upgrade_"))
    archive_path = tmp_dir / filename
    extract_dir = tmp_dir / "extracted"
    extract_dir.mkdir(parents=True, exist_ok=True)

    try:
        async with httpx.AsyncClient(timeout=300.0, follow_redirects=True) as client:
            async with client.stream("GET", download_url) as resp:
                resp.raise_for_status()
                with archive_path.open("wb") as f:
                    async for chunk in resp.aiter_bytes(chunk_size=1024 * 256):
                        f.write(chunk)

        extracted = await _extract_windows_archive(archive_path, extract_dir)
        if not extracted:
            saved_archive = install_dir / filename
            try:
                shutil.copy2(archive_path, saved_archive)
            except Exception:
                saved_archive = archive_path
            raise RuntimeError(
                f"已下载最新安装包至 {saved_archive}，但当前系统未检测到 7-Zip 且内置 tar 无法解压 {archive_path.suffix}。"
                f"请使用 7-Zip / Bandizip / WinRAR 手动解压该文件至 {install_dir}（确保 simc.exe 及同目录 DLL 位于 {install_dir}\\simc.exe），完成后刷新页面即可。"
            )

        src_simc = next((c for c in extract_dir.rglob("simc.exe") if c.is_file()), None)
        if not src_simc:
            raise RuntimeError("解压后的安装包内未找到 simc.exe。")

        src_root = src_simc.parent

        # Copy simc.exe atomically where possible
        dst_new = install_dir / "simc.exe.new"
        dst_bin = install_dir / "simc.exe"
        shutil.copy2(src_simc, dst_new)
        try:
            os.replace(dst_new, dst_bin)
        except PermissionError as exc:
            if dst_new.exists():
                dst_new.unlink(missing_ok=True)
            raise RuntimeError(f"无法覆盖 {dst_bin}（文件可能正被占用），请确认没有正在运行的 simc.exe 后重试。") from exc

        # Copy companion DLLs required by Windows simc.exe (e.g., runtime / SSL / Qt DLLs)
        for dll in src_root.glob("*.dll"):
            if dll.is_file():
                try:
                    shutil.copy2(dll, install_dir / dll.name)
                except PermissionError:
                    pass

        # Copy profiles directory if present
        src_profiles = src_root / "profiles"
        if src_profiles.is_dir():
            dst_profiles = install_dir / "profiles"
            dst_profiles_new = install_dir / "profiles.new"
            dst_profiles_old = install_dir / "profiles.old"
            if dst_profiles_new.exists():
                shutil.rmtree(dst_profiles_new, ignore_errors=True)
            shutil.copytree(src_profiles, dst_profiles_new)
            if dst_profiles_old.exists():
                shutil.rmtree(dst_profiles_old, ignore_errors=True)
            if dst_profiles.exists():
                dst_profiles.rename(dst_profiles_old)
            dst_profiles_new.rename(dst_profiles)
            if dst_profiles_old.exists():
                shutil.rmtree(dst_profiles_old, ignore_errors=True)

        updated_info = probe_engine_info(force=True)
        return {
            "status": "upgraded",
            "installed_filename": filename,
            "install_dir": str(install_dir),
            "engine": updated_info,
        }
    finally:
        shutil.rmtree(tmp_dir, ignore_errors=True)


async def upgrade_to_latest_nightly() -> dict[str, Any]:
    check = await check_nightly_update()
    if is_windows():
        return await _upgrade_windows_nightly(check)

    download_url = check.get("download_url")
    filename = check.get("latest_filename")
    if not download_url or not filename:
        raise RuntimeError("未能从 SimulationCraft 官方 Nightly 镜像解析到 macOS 安装包链接。")

    tmp_dir = Path(tempfile.mkdtemp(prefix="simc_upgrade_"))
    dmg_path = tmp_dir / filename
    mnt_dir = tmp_dir / "mnt"
    mnt_dir.mkdir(parents=True, exist_ok=True)
    mounted = False

    try:
        async with httpx.AsyncClient(timeout=300.0, follow_redirects=True) as client:
            async with client.stream("GET", download_url) as resp:
                resp.raise_for_status()
                with dmg_path.open("wb") as f:
                    async for chunk in resp.aiter_bytes(chunk_size=1024 * 256):
                        f.write(chunk)

        proc = await asyncio.create_subprocess_exec(
            "hdiutil",
            "attach",
            "-nobrowse",
            "-readonly",
            "-mountpoint",
            str(mnt_dir),
            str(dmg_path),
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        _, stderr = await proc.communicate()
        if proc.returncode != 0:
            raise RuntimeError(f"挂载 DMG 失败: {stderr.decode('utf-8', errors='replace')}")
        mounted = True

        src_simc = mnt_dir / "simc"
        if not src_simc.is_file():
            candidates = list(mnt_dir.rglob("simc"))
            src_simc = next((c for c in candidates if c.is_file() and os.access(c, os.X_OK)), None)
        if not src_simc:
            raise RuntimeError("DMG 包内未找到可执行文件 simc")

        SIMC_HOME.mkdir(parents=True, exist_ok=True)
        dst_new = SIMC_HOME / "simc.new"
        dst_bin = SIMC_HOME / "simc"
        shutil.copy2(src_simc, dst_new)
        os.chmod(dst_new, 0o755)
        os.replace(dst_new, dst_bin)

        src_profiles = mnt_dir / "profiles"
        if src_profiles.is_dir():
            dst_profiles = SIMC_HOME / "profiles"
            dst_profiles_new = SIMC_HOME / "profiles.new"
            dst_profiles_old = SIMC_HOME / "profiles.old"
            if dst_profiles_new.exists():
                shutil.rmtree(dst_profiles_new)
            shutil.copytree(src_profiles, dst_profiles_new)
            if dst_profiles_old.exists():
                shutil.rmtree(dst_profiles_old)
            if dst_profiles.exists():
                dst_profiles.rename(dst_profiles_old)
            dst_profiles_new.rename(dst_profiles)
            if dst_profiles_old.exists():
                shutil.rmtree(dst_profiles_old)

        # Strip macOS quarantine attribute if set
        xattr_proc = await asyncio.create_subprocess_exec(
            "xattr", "-d", "com.apple.quarantine", str(dst_bin),
            stdout=asyncio.subprocess.DEVNULL, stderr=asyncio.subprocess.DEVNULL
        )
        await xattr_proc.communicate()

        # Ensure ~/.local/bin/simc points to SIMC_HOME/simc if it exists
        local_bin = Path.home() / ".local" / "bin" / "simc"
        if local_bin.is_symlink() or not local_bin.exists():
            local_bin.parent.mkdir(parents=True, exist_ok=True)
            if local_bin.is_symlink():
                local_bin.unlink()
            local_bin.symlink_to(dst_bin)

        updated_info = probe_engine_info(force=True)
        return {
            "status": "upgraded",
            "installed_filename": filename,
            "engine": updated_info,
        }
    finally:
        if mounted:
            detach = await asyncio.create_subprocess_exec(
                "hdiutil", "detach", str(mnt_dir), "-force",
                stdout=asyncio.subprocess.DEVNULL, stderr=asyncio.subprocess.DEVNULL
            )
            await detach.communicate()
        shutil.rmtree(tmp_dir, ignore_errors=True)
