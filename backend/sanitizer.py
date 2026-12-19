from __future__ import annotations

import re
from dataclasses import dataclass, field

# Directives that perform file I/O, network fetches, or unsafe path operations.
# These must NEVER be controlled by user-supplied profile text or override snippets.
BLOCKED_DIRECTIVES = {
    "output",
    "html",
    "json",
    "json2",
    "xml",
    "csv",
    "input",
    "save",
    "save_profiles",
    "save_profile_stats",
    "save_gear_comments",
    "save_talents",
    "save_raid_summary",
    "log",
    "debug",
    "cache_dir",
    "local_json",
    "armory",
    "http_proxy",
    "apikey",
    "hosted_html",
    "dump_dbc",
    "export_dbc",
    "save_prefix",
    "save_suffix",
    "report_input",
    "json_full_states",
    "profileset_output_data",
}

# Experimental or expansion-specific fields that may cause errors on older or transitional builds.
EXPERIMENTAL_DIRECTIVES = {
    "omnium_talents",
}

# Directives controlled by the WebUI simulation parameters (stripped from raw profile so UI settings take effect cleanly)
ENGINE_OVERRIDE_DIRECTIVES = {
    "iterations",
    "target_error",
    "threads",
    "max_time",
    "vary_combat_length",
    "fight_style",
    "desired_targets",
    "calculate_scale_factors",
    "scale_only",
    "optimal_raid",
    "override.bloodlust",
    "override.arcane_intellect",
    "override.battle_shout",
    "override.fortitude",
    "override.mark_of_the_wild",
    "override.skyfury",
    "override.mystic_touch",
    "override.chaos_brand",
    "override.hunters_mark",
    "override.bleeding",
    "override.mortal_wounds",
}

CONSUMABLE_DIRECTIVES = {
    "flask",
    "phial",
    "potion",
    "food",
    "augmentation",
    "temporary_enchant",
}

DIRECTIVE_RE = re.compile(r"^\s*([a-zA-Z0-9_.\-\"\']+)\s*(\+?=)\s*(.*)$")


@dataclass
class SanitizeResult:
    cleaned_text: str
    blocked_lines: list[str] = field(default_factory=list)
    experimental_lines: list[str] = field(default_factory=list)
    overridden_engine_lines: list[str] = field(default_factory=list)


def _extract_key(line: str) -> str | None:
    m = DIRECTIVE_RE.match(line)
    if not m:
        return None
    raw_key = m.group(1).strip().lower()
    # Handle profileset."Name"+=key=...
    if raw_key.startswith("profileset."):
        rhs = m.group(3).strip()
        m2 = DIRECTIVE_RE.match(rhs)
        if m2:
            return m2.group(1).strip().lower()
        return "profileset"
    return raw_key


def _has_dangerous_path_token(line: str) -> bool:
    stripped = line.strip()
    if not stripped or stripped.startswith("#"):
        return False
    # Reject lines that look like bare file paths (SimC treats bare args as input files!)
    if "=" not in stripped:
        return True
    # Check for path traversal or home expansion in values
    if "../" in stripped or "..\\" in stripped:
        return True
    return False


def sanitize_simc_text(
    raw_text: str,
    *,
    strip_experimental: bool = False,
    strip_engine_options: bool = True,
    allow_profileset: bool = False,
    strip_keys: set[str] | None = None,
) -> SanitizeResult:
    """
    Sanitize user-provided SimC text so it cannot read/write arbitrary files,
    invoke external paths, or inject unsafe directives.
    By default, experimental directives (e.g. omnium_talents) are PRESERVED unless
    the user explicitly enables `strip_experimental=True`.
    """
    out_lines: list[str] = []
    blocked: list[str] = []
    experimental: list[str] = []
    overridden: list[str] = []

    for raw_line in raw_text.splitlines():
        line = raw_line.rstrip("\r")
        stripped = line.strip()

        if not stripped or stripped.startswith("#"):
            out_lines.append(line)
            continue

        # Reject bare lines without '=' (SimC interprets bare tokens as external .simc file paths!)
        if _has_dangerous_path_token(stripped):
            blocked.append(stripped)
            out_lines.append(f"# [Blocked unsafe directive] {stripped}")
            continue

        key = _extract_key(stripped)
        if not key:
            blocked.append(stripped)
            out_lines.append(f"# [Blocked invalid syntax] {stripped}")
            continue

        base_key = key.split(".")[0]
        if key in BLOCKED_DIRECTIVES or base_key in BLOCKED_DIRECTIVES:
            blocked.append(stripped)
            out_lines.append(f"# [Blocked file/IO directive] {stripped}")
            continue

        if not allow_profileset and stripped.lower().startswith("profileset."):
            blocked.append(stripped)
            out_lines.append(f"# [Blocked inline profileset] {stripped}")
            continue

        if key in EXPERIMENTAL_DIRECTIVES:
            experimental.append(stripped)
            if strip_experimental:
                out_lines.append(f"# [Compat cleaned by user option] {stripped}")
                continue

        if strip_keys and key in strip_keys:
            overridden.append(stripped)
            out_lines.append(f"# [Overridden by WebUI] {stripped}")
            continue

        if strip_engine_options and key in ENGINE_OVERRIDE_DIRECTIVES:
            overridden.append(stripped)
            out_lines.append(f"# [Managed by WebUI settings] {stripped}")
            continue

        out_lines.append(line)

    return SanitizeResult(
        cleaned_text="\n".join(out_lines) + "\n",
        blocked_lines=blocked,
        experimental_lines=experimental,
        overridden_engine_lines=overridden,
    )


def sanitize_override_snippet(snippet: str, *, strip_experimental: bool = False) -> tuple[list[str], list[str]]:
    """
    Sanitize a custom compare / profileset override snippet into individual safe SimC lines.
    Returns (safe_lines, blocked_lines).
    """
    safe: list[str] = []
    blocked: list[str] = []

    for raw_line in snippet.splitlines():
        stripped = raw_line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        if _has_dangerous_path_token(stripped):
            blocked.append(stripped)
            continue
        key = _extract_key(stripped)
        if not key:
            blocked.append(stripped)
            continue
        base_key = key.split(".")[0]
        if key in BLOCKED_DIRECTIVES or base_key in BLOCKED_DIRECTIVES or stripped.lower().startswith("profileset."):
            blocked.append(stripped)
            continue
        if strip_experimental and key in EXPERIMENTAL_DIRECTIVES:
            continue
        safe.append(stripped)

    return safe, blocked
