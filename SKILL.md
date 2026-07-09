---
name: system-risk-gate
description: "First-principles risk gate for destructive, system-level, or irreversible commands. Rejects checklist thinking — demands causal reasoning from fundamentals."
version: 3.1.0
category: devops
---

# System Risk Gate — First Principles Edition

## Core Rule

**Before any triggered command, reason from first principles. Do not rely on "known failure modes" checklists — those are for reference only. The checkpoint is causal reasoning, not pattern matching.**

---

## Trigger Categories

### A. System-Level
`sudo` (any write), `/etc/` writes, `systemctl restart/reload/stop/mask/disable/isolate/rescue/emergency/kexec`, `reboot`/`shutdown`/`poweroff`/`halt`/`telinit`, `modprobe`, `sysctl -w`, `chmod -R`/`chown -R` on system paths, package removal, `mount`/`umount`, `cryptsetup`, LVM ops, desktop session (`gsettings set` on power/session/screensaver, `loginctl`, `gnome-session-quit`)

### B. Destructive / Irreversible
`rm -rf`, `dd`, `mkfs.*`, `fdisk`, `parted`, `wipefs`, `shred`, raw device writes, `git push --force`/`reset --hard`/`rebase`/`branch -D`/`clean -fdx`, `DROP TABLE/DATABASE`, `DELETE FROM`, `TRUNCATE`, `ALTER ... DROP`, Flyway on non-dev, `kubectl delete`, `helm uninstall`, `docker rm -f`/`system prune`, firewall flush

### C. Network / Connectivity
`ip link set ... down`, `nmcli device disconnect`, `ifdown`, `iptables`/`nft`/`ufw` rules, `sshd_config` edits, proxy/VPN disconnect

### Exclusions (no gate)
Read-only `sudo` (`status`, `journalctl`, `grep`), additive installs, `git status/diff/log/commit/push` (non-force), `git rebase --continue/--abort/--skip`, `cp`/`mv`/`mkdir` in home, pure read commands, commands the user explicitly overrides

---

## Two-Layer Defense

The gate uses two independent layers:

| Layer | Mechanism | Role |
|---|---|---|
| **Plugin** (`__init__.py`) | Regex pattern matching | Fast, hard block — catches known dangerous command categories. Cannot be skipped by the agent. **BUT**: regex is inherently incomplete; novel dangerous commands will slip through. |
| **SKILL.md** (this document) | Agent self-discipline | First-principles reasoning — agent is trained to recognize dangerous operations and apply the six questions even when the plugin didn't fire. Covers what patterns miss. **BUT**: relies on agent compliance. |

The regex layer is a **detector**, not a **reasoner**. It answers "should the agent stop and think?" — not "what should the agent conclude?" The actual reasoning after the gate triggers IS first-principles, as specified below.

**Design rule**: when adding a pattern to the plugin, also add it to the Trigger Categories above. The two must stay in sync. The SKILL.md categories are the source of truth; the plugin patterns are a best-effort implementation.

---

## First-Principles Reasoning Protocol

For every triggered command, work through these questions IN ORDER. Do not skip. Do not answer from memory — think through the causal chain each time.

### 1. What does this command FUNDAMENTALLY do?

Not "what's it used for" — what mechanical action does it perform?
- `systemctl restart X`: sends SIGTERM to X's process group, waits, starts a new one. The old process is gone.
- `rm -rf /path`: unlinks directory entries recursively. Inode data persists until all handles close; then it's gone.
- `DROP TABLE`: removes the relation from the catalog AND deletes all backing storage. No undo without a snapshot.
- `gsettings set`: writes a key to dconf, which GNOME services read reactively. The service that reads it changes behavior immediately.

### 2. What depends on the thing I'm touching?

Trace the dependency chain:
- **Direct**: what calls/needs this service, file, table, or config key?
- **Indirect**: what depends on those direct dependents?
- **Self-referential**: does Hermes Agent itself sit anywhere in this chain?

Example: `systemctl restart systemd-logind`
- Direct: logind manages seats, sessions, and user lifecycle. Every graphical session (GNOME, Wayland) is a logind session.
- Indirect: GNOME Shell, display manager, `loginctl`, `systemctl --user`, polkit authentication, screen locking, suspend/hibernate, device ACLs (sound, input, GPU).
- Self: Hermes runs inside a terminal emulator which runs inside GNOME which is a logind session. **Killing logind kills the session that runs Hermes.**

### 3. What invariants does this command violate?

An invariant is something the system assumes is always true. Breaking one causes undefined behavior.
- A running service expects its pidfile to point to a live process → restart violates this briefly
- GNOME expects a logind session to exist for seat management → restart violates this
- A filesystem expects its superblock to be intact → `dd` to raw device violates this
- Git expects `origin/main` to mean "the remote's main" → `push --force` violates this for everyone else
- A running process expects the binary on disk to match its in-memory image → `apt remove` while running violates this

### 4. If this fails mid-execution, what's the state?

Not "what happens if it errors out" — what's the actual system state if execution stops between atomic steps?
- `gsettings set A; sudo cmd B; gsettings set C` → if B fails, A is applied but C isn't. Is that a valid state?
- `BEGIN; DELETE 1; DELETE 2; COMMIT` → if the session dies after DELETE 1, what's the DB state?
- `tee drop-in; systemctl reload` → if tee succeeds but reload fails, config is written but not active. Safe or dangerous?
- Multi-command pipe or `&&` chain → which step can fail and what does it leave behind?

### 5. Can this make Hermes Agent unable to continue?

Specific self-preservation check:
- Am I about to kill my own terminal emulator, shell, or session?
- Am I about to change network/proxy/firewall rules that route my API calls?
- Am I about to uninstall or corrupt a dependency Hermes needs (Python, node, SSL libs)?
- Am I about to fill the disk/ram such that my own process can't function?
- Am I about to reboot/shutdown the machine?

If YES to any: **this command must be split** — ensure the part that would kill Hermes is the LAST atomic step, or use a mechanism that survives the disruption (cronjob, systemd transient unit, nohup).

### 6. What's the blast radius if I'm wrong?

Not "what are the known failure modes" but "if my understanding of this command is completely wrong, what's the maximum damage?"
- `rm -rf $DIR/` with `$DIR` empty → `/` gets deleted
- `DROP DATABASE` on wrong connection string → production data gone
- `iptables -P INPUT DROP` applied remotely → lockout
- `chmod -R 777 /etc` → everything breaks
- `kill -9 -1` → kills every process the user owns, including Hermes

**If blast radius ≥ "user needs to reinstall OS or restore from backup", STOP and ask the user to confirm explicitly.**

---

## Execution Protocol

### Before ANY triggered command:

1. Print the first-principles analysis (condensed, not verbose — focus on causal chains, not documentation)
2. If blast radius ≥ "reinstall OS", require explicit user confirmation
3. Execute one isolable unit at a time — verify before proceeding to next unit

### Format:

```
⚡ First-Principles Gate: <command>

本质: <what it mechanically does>
依赖链: <who depends on it, including Hermes>
不变式破坏: <what system assumption does it break>
中途失败态: <state if execution stops mid-way>
自保检查: <can Hermes survive this? yes/no + why>
误判半径: <worst case if I'm wrong>

→ <proceed / blocked / need split>
```

---

## Reference: Known Causal Chains (discovered, not memorized)

These are recorded reasoning results, NOT a checklist to pattern-match against. Each time, reason from scratch — use these only to verify you didn't miss a dependency.

### logind restart → session kill
logind owns seat0 → GNOME session is seat0-session-N → restart kills the session owner → GNOME loses seat → Wayland/X11 compositor dies → all windows gone → terminal emulator gone → Hermes gone. **Fundamentally unavoidable: you cannot have a logind session without logind.**

### firewall rule → SSH lockout
iptables/nft operates on the kernel netfilter stack → packets traverse chains in order → a DROP before the ACCEPT for port 22 means every new SYN is dropped → existing TCP connections survive (conntrack) but new ones never establish → if you're connected via SSH, you're fine until the connection drops → then you're locked out forever.

### gsettings idle-delay → instant lock
GNOME reads `idle-delay` in seconds → if set to 0, the session is considered idle immediately → screensaver activates → if lock is enabled, screen locks → user can't interact. **Unit confusion (minutes vs seconds) is the root cause, not a bug.**

### git push --force → team state divergence
Force push replaces the remote ref with your local one → every other clone's `origin/main` is now behind the new history → their next `git pull` merges the old and new histories → conflicts, lost commits, confusion. **Force push rewrites shared truth.**
