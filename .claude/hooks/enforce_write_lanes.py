"""PreToolUse hook: keep each dashboard agent inside its write lane.

The `tools` frontmatter field gates which tools an agent may call, not which
paths it may touch. Three of the dashboard agents can write, so without this
hook their file boundaries are a convention the prompt asks for politely.

Reads the hook payload on stdin, and denies a write whose target falls outside
the calling agent's lane. Anything not covered here defers to the normal
permission flow.

Known gap: this inspects the file-path tools only. An agent could still write
through a shell redirect in Bash; catching that reliably means parsing shell,
which is its own source of false denials.
"""

from __future__ import annotations

import json
import os
import sys

# agent_type -> (allowed prefixes, denied prefixes). An empty allow list means
# "anywhere except the denied prefixes".
LANES: dict[str, tuple[tuple[str, ...], tuple[str, ...]]] = {
    "ux-designer": (("design/",), ()),
    "dashboard-qa": (("tests/",), ()),
    "dashboard-dev": ((), ("design/", "tests/")),
}

PATH_TOOLS = {"Write", "Edit", "NotebookEdit"}


def relative_target(raw_path: str, cwd: str) -> str | None:
    """Normalise a tool's file_path to a forward-slash path relative to cwd."""
    if not raw_path:
        return None
    try:
        rel = os.path.relpath(os.path.abspath(raw_path), os.path.abspath(cwd))
    except ValueError:
        # Different drive on Windows — outside the project either way.
        return None
    return rel.replace(os.sep, "/")


def decide(payload: dict) -> tuple[bool, str]:
    """Return (allowed, reason)."""
    agent = payload.get("agent_type")
    lane = LANES.get(agent or "")
    if lane is None:
        return True, ""

    if payload.get("tool_name") not in PATH_TOOLS:
        return True, ""

    target = relative_target(
        payload.get("tool_input", {}).get("file_path", ""), payload.get("cwd", ".")
    )
    if target is None or target.startswith(".."):
        return False, f"{agent} may only write inside the project directory."

    allowed, denied = lane
    if allowed and not any(target.startswith(p) for p in allowed):
        return False, (
            f"{agent} owns {' and '.join(allowed)} and may not write {target}. "
            f"Report the change instead — another agent owns that file."
        )
    for prefix in denied:
        if target.startswith(prefix):
            return False, (
                f"{agent} may not write {target}: {prefix} belongs to another agent. "
                f"Report the change instead of making it."
            )
    return True, ""


def main() -> int:
    try:
        payload = json.load(sys.stdin)
    except (json.JSONDecodeError, ValueError):
        # Never block real work because the hook could not parse its own input.
        return 0

    allowed, reason = decide(payload)
    if allowed:
        return 0

    json.dump(
        {
            "hookSpecificOutput": {
                "hookEventName": "PreToolUse",
                "permissionDecision": "deny",
                "permissionDecisionReason": reason,
            }
        },
        sys.stdout,
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
