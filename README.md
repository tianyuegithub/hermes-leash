# Hermes Leash

A first-principles risk gate for Hermes Agent. Before any destructive, system-level, or irreversible command, Hermes must pass a causal reasoning audit — not a checklist of known failure modes, but a from-scratch derivation of what could go wrong.

## Why "Leash"?

Because a good agent needs one. Before `sudo`, `rm -rf`, `DROP TABLE`, `systemctl restart`, or `git push --force`, the leash yanks back and asks: _have you actually thought this through?_

## Triggers

- **System-level**: `sudo` writes, `/etc/` edits, systemd service restarts, kernel params, package removal
- **Destructive**: `rm -rf`, `dd`, `DROP TABLE`, `git push --force`, `kubectl delete`
- **Network**: firewall rules, interface down, SSH config changes

## First-Principles Protocol

Six questions, answered from scratch every time:

1. **Essence** — What does this command mechanically do?
2. **Dependency chain** — Who depends on it? Does Hermes itself sit in this chain?
3. **Invariants** — What system assumption does this break?
4. **Mid-execution state** — What if it dies halfway?
5. **Self-preservation** — Can this cripple Hermes itself?
6. **Blast radius** — If my understanding is completely wrong, how bad is the damage?

## Install

```bash
mkdir -p ~/.hermes/skills/system-risk-gate/
cp SKILL.md ~/.hermes/skills/system-risk-gate/
```

## Usage

Hermes Agent auto-loads this skill when it detects a dangerous command. The gate must be cleared before execution proceeds.
