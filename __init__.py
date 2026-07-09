"""hermes-leash — first-principles risk gate for terminal commands.

Hooks ``pre_tool_call`` for the ``terminal`` tool. When a command matches
one of the dangerous-category patterns (system-level, destructive, or
network/connectivity), the plugin blocks the call and requires the agent
to complete a six-question causal-reasoning audit before re-issuing.

After the agent fills in the reasoning and re-calls the same command,
the plugin recognises it (by command hash + session) and lets it through.

This is not a checklist of known failure modes. It is first-principles
reasoning from scratch, every time.  Inspired by the logind incident:
restarting systemd-logind kills the GNOME session that runs Hermes.
"""

from __future__ import annotations

import hashlib
import logging
import re
from typing import Any, Dict, Optional, Set

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Per-session state — tracks which commands have passed the gate.
# Key: session_id → set of (normalized_command_hash)
# ---------------------------------------------------------------------------
_gate_passed: Dict[str, Set[str]] = {}

# Max entries per session before trimming oldest half
_MAX_GATE_ENTRIES = 100


def _gate_key(session_id: str, cmd_hash: str) -> str:
    return f"{session_id}:{cmd_hash}"


def _has_passed(session_id: str, cmd_hash: str) -> bool:
    return cmd_hash in _gate_passed.get(session_id, set())


def _mark_passed(session_id: str, cmd_hash: str) -> None:
    entries = _gate_passed.setdefault(session_id, set())
    if len(entries) > _MAX_GATE_ENTRIES:
        # Trim oldest half — process-local state, cheap to discard
        entries.clear()
    entries.add(cmd_hash)


# ---------------------------------------------------------------------------
# Command normalisation
# ---------------------------------------------------------------------------

def _normalize_command(command: str) -> str:
    """Collapse whitespace and strip common wrappers for pattern matching."""
    cmd = command.strip()
    # Collapse whitespace
    cmd = re.sub(r'\s+', ' ', cmd)
    # Normalise line continuations
    cmd = re.sub(r'\\\s*\n\s*', ' ', cmd)
    return cmd


def _cmd_hash(command: str) -> str:
    """Short hash of the normalised command for gate-state lookup."""
    return hashlib.sha256(_normalize_command(command).encode()).hexdigest()[:16]


# ---------------------------------------------------------------------------
# Six-question protocol template
# ---------------------------------------------------------------------------

_SIX_QUESTIONS = """\
⚡ **First-Principles Gate — Leash Protocol**

This command requires a causal-reasoning audit before execution.
Work through these six questions **in order** — do not skip, do not
pattern-match from memory. Reason from scratch.

---

**1. 本质** — What does this command **mechanically** do?
(Not "what's it used for" — what actual operation on processes/files/kernel?)

**2. 依赖链** — Who depends on the thing I'm touching?
Trace it: Direct dependents → indirect dependents → **does Hermes itself sit in this chain?**

**3. 不变式破坏** — What fundamental system assumption (invariant) does this violate?
(Example: "A running service expects its pidfile to point to a live process")

**4. 中途失败态** — If execution stops mid-way between atomic steps, what state is left?
(Consider each `&&` / pipe / multi-step — which step can fail and what does it leave behind?)

**5. 自保检查** — Can this make **Hermes unable to continue**?
- Kill its own terminal, shell, or session?
- Change network/proxy/firewall that routes its API calls?
- Uninstall/corrupt a dependency Hermes needs?
- Reboot/shutdown?

**6. 误判半径** — If I'm **completely wrong** about what this command does, what's the maximum damage?
(If "user needs to reinstall OS or restore from backup" → explicitly confirm with user first)

---

**→ After completing ALL six questions, re-issue the same command to proceed.**

Command that triggered this gate: `{command}`
"""

# ---------------------------------------------------------------------------
# Trigger patterns — derived from hermes-leash SKILL.md categories A/B/C
# ---------------------------------------------------------------------------

_BLOCK_PREAMBLE = """\
🛑 **Leash Gate: command blocked pending first-principles audit.**

Category: {category}
Command: `{command}`

"""

# --- Category A: System-Level ---

_SYSTEM_LEVEL = [
    # systemctl destructive operations
    (r'\bsystemctl\s+(restart|reload|stop|disable|mask|isolate|rescue|emergency|kexec)\b',
     "systemctl destructive operation"),
    # reboot / shutdown / poweroff / halt
    (r'\b(?:reboot|shutdown|poweroff|halt|telinit)\b',
     "system power-state change (reboot/shutdown/halt)"),
    # modprobe (kernel module loading/unloading)
    (r'\bmodprobe\b',
     "kernel module operation (modprobe)"),
    # sysctl -w (kernel parameter write)
    (r'\bsysctl\s+-w\b',
     "kernel parameter write (sysctl -w)"),
    # Recursive chmod/chown on system paths
    (r'\bch(?:mod|own)\s+-R[^\s]*\s+(?:/etc|/usr|/var|/bin|/sbin|/lib|/boot|/opt|/sys|/proc|/dev)',
     "recursive permission change on system path"),
    # mount / umount
    (r'\b(?:mount|umount)\b',
     "filesystem mount/umount operation"),
    # cryptsetup
    (r'\bcryptsetup\b',
     "disk encryption operation (cryptsetup)"),
    # LVM operations
    (r'\b(?:lvcreate|lvremove|lvresize|lvextend|lvreduce|vgcreate|vgremove|pvcreate|pvremove|lvm)\b',
     "LVM volume operation"),
    # Package removal
    (r'\b(?:apt(?:\-get)?|aptitude)\s+(?:remove|purge|autoremove)\b',
     "system package removal"),
    (r'\b(?:pacman|yum|dnf|zypper)\s+(?:-R|-e|remove|erase)\b',
     "system package removal"),
    # gsettings on power/session/screensaver
    (r'\bgsettings\s+set\b.*\b(?:power|session|screensaver|idle|lock)',
     "GNOME power/session/screensaver setting"),
    # loginctl
    (r'\bloginctl\b',
     "login session management (loginctl)"),
    # gnome-session-quit
    (r'\bgnome-session-quit\b',
     "GNOME session termination"),
    # sudo writes to /etc (tee, cp, mv, install, redirect, sed, etc.)
    (r'\bsudo\b.*(?:>\s*/etc/|tee\s+/etc/|sed\s+.*/etc/|cp\b.*/etc/|mv\b.*/etc/|install\b.*/etc/)',
     "sudo write to /etc"),
]

# --- Category B: Destructive / Irreversible ---

_DESTRUCTIVE = [
    # rm -rf (recursive force delete)
    (r'\brm\s+-(?:[a-z]*r[a-z]*f|f[a-z]*r[a-z]*)\b',
     "recursive force delete (rm -rf)"),
    # dd
    (r'\bdd\b\s+.*\b(?:if=|of=)',
     "raw disk operation (dd)"),
    # mkfs
    (r'\bmkfs\.\w+',
     "filesystem creation (mkfs)"),
    # fdisk / parted / wipefs / shred
    (r'\b(?:fdisk|parted|wipefs|shred)\b',
     "disk partition/wipe operation"),
    # git destructive
    (r'\bgit\s+push\b.*--force',
     "git force push (rewrites remote history)"),
    (r'\bgit\s+reset\s+--hard\b',
     "git reset --hard (destroys uncommitted changes)"),
    (r'\bgit\s+rebase\b(?!\s+--(?:continue|abort|skip)(?:\s|$))',
     "git rebase (rewrites commit history)"),
    (r'\bgit\s+branch\s+-D\b',
     "git branch force delete"),
    (r'\bgit\s+clean\s+-[a-z]*f',
     "git clean with force (deletes untracked files)"),
    # SQL destructive
    (r'\bDROP\s+(?:TABLE|DATABASE)\b',
     "SQL DROP"),
    (r'\bDELETE\s+FROM\b',
     "SQL DELETE"),
    (r'\bTRUNCATE\b',
     "SQL TRUNCATE"),
    (r'\bALTER\b.*\bDROP\b',
     "SQL ALTER ... DROP"),
    # kubectl / helm destructive
    (r'\bkubectl\s+delete\b',
     "Kubernetes resource deletion"),
    (r'\bhelm\s+uninstall\b',
     "Helm release uninstall"),
    # Docker destructive
    (r'\bdocker\s+(?:rm\s+-f|system\s+prune)\b',
     "Docker destructive operation"),
    (r'\bdocker\s+compose\s+down\b',
     "Docker Compose down"),
]

# --- Category C: Network / Connectivity ---

_NETWORK = [
    # Interface down
    (r'\bip\s+link\s+set\b.*\bdown\b',
     "network interface down"),
    # nmcli disconnect
    (r'\bnmcli\s+device\s+disconnect\b',
     "NetworkManager device disconnect"),
    # ifdown
    (r'\bifdown\b',
     "network interface down (ifdown)"),
    # Firewall rules
    (r'\b(?:iptables|nft|ufw)\b',
     "firewall rule modification"),
    # sshd_config edits
    (r'\bsshd_config\b',
     "SSH daemon configuration edit"),
    # Proxy/VPN disconnect
    (r'\b(?:clash|v2ray|xray|sing-box|wireguard|openvpn)\b.*\b(?:stop|restart|disconnect|down)\b',
     "proxy/VPN service stop/restart"),
]

# --- Exclusions (no gate) ---

_EXCLUSIONS = [
    # Read-only sudo
    r'\bsudo\b.*\b(?:status|journalctl|grep|cat|less|head|tail|ls|find|which|whereis|whoami|id|id\b|who\b|date|echo|printenv|env\b|pwd|uname|hostname|df|du|free|uptime|ps\b|pgrep|pidof|top|htop|ss\b|netstat|ip\s+a|ip\s+addr|ip\s+route\s+show|ip\s+link\s+show)\b',
    # git read-only
    r'\bgit\s+(?:status|diff|log|show|branch\b(?!\s+-D)|remote\b(?!\s+remove)|stash\s+list|tag\b(?!\s+-d)|config\s+--get|rev-parse|ls-files|ls-tree)\b',
    # Non-force git push / commit
    r'\bgit\s+push\b(?!.*--force)',
    r'\bgit\s+commit\b',
    # Package install (not remove)
    r'\b(?:apt|apt-get|aptitude)\s+(?:install|update|upgrade|search|show|list)\b',
    r'\b(?:pacman\s+-S|yum\s+install|dnf\s+install|brew\s+install)\b',
    # Home-directory file ops
    r'\b(?:cp|mv|mkdir|touch)\b\s+(?:~|(?:\$HOME)|(?:\$\{HOME\}))',
    # Pure read commands
    r'^(?:cat|less|head|tail|grep|find|ls|which|whereis|file|stat|wc|sort|uniq|cut|tr\b|awk|sed\s+-n|jq|yq|python3?\s+-c\s*["\']print)',
    # Package manager read-only
    r'\b(?:pip|npm|yarn|cargo|gem|composer)\s+(?:list|show|info|search|outdated)\b',
]

# Compile all patterns
_TRIGGERS = []
for _pattern, _desc in _SYSTEM_LEVEL:
    _TRIGGERS.append((re.compile(_pattern, re.IGNORECASE | re.DOTALL), "A: System-Level", _desc))
for _pattern, _desc in _DESTRUCTIVE:
    _TRIGGERS.append((re.compile(_pattern, re.IGNORECASE | re.DOTALL), "B: Destructive", _desc))
for _pattern, _desc in _NETWORK:
    _TRIGGERS.append((re.compile(_pattern, re.IGNORECASE | re.DOTALL), "C: Network/Connectivity", _desc))

_EXCLUSIONS_COMPILED = [re.compile(p, re.IGNORECASE | re.DOTALL) for p in _EXCLUSIONS]


def _is_excluded(command: str) -> bool:
    """True if command matches an exclusion pattern (no gate needed)."""
    for pattern in _EXCLUSIONS_COMPILED:
        if pattern.search(command):
            return True
    return False


def _match_triggers(command: str) -> Optional[tuple[str, str]]:
    """Return (category, description) for the first matching trigger, or None."""
    for pattern, category, description in _TRIGGERS:
        if pattern.search(command):
            return (category, description)
    return None


# ---------------------------------------------------------------------------
# pre_tool_call hook
# ---------------------------------------------------------------------------

def _on_pre_tool_call(
    tool_name: str = "",
    args: Optional[Dict[str, Any]] = None,
    session_id: str = "",
    **_: Any,
) -> Optional[Dict[str, str]]:
    """Intercept terminal calls that match dangerous-category patterns.

    First hit → block with six-question protocol.
    Second hit (same session + command) → allow through.
    """
    # Only gate the terminal tool
    if tool_name != "terminal":
        return None

    if not isinstance(args, dict):
        return None

    command = args.get("command", "")
    if not command or not isinstance(command, str):
        return None

    # Normalise for matching
    normalized = _normalize_command(command)

    # Check exclusions first
    if _is_excluded(normalized):
        return None

    # Check triggers
    match = _match_triggers(normalized)
    if match is None:
        return None

    category, description = match

    # Check if this command has already passed the gate in this session
    cmd_hash = _cmd_hash(command)
    if _has_passed(session_id, cmd_hash):
        logger.debug("hermes-leash: command %s passed gate (re-issue)", cmd_hash)
        return None  # Allow through

    # First hit — block with the six-question protocol
    logger.info("hermes-leash: blocking %s command [%s]: %s", category, description, cmd_hash)

    # Mark as passed so the re-issue goes through
    _mark_passed(session_id, cmd_hash)

    block_msg = (
        _BLOCK_PREAMBLE.format(category=category, command=command)
        + _SIX_QUESTIONS.format(command=command)
    )

    return {"action": "block", "message": block_msg}


# ---------------------------------------------------------------------------
# Plugin entry point
# ---------------------------------------------------------------------------

def register(ctx) -> None:
    """Register the pre_tool_call hook with Hermes."""
    ctx.register_hook("pre_tool_call", _on_pre_tool_call)
    logger.info("hermes-leash plugin registered — first-principles risk gate active")
