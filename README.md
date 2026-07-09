# Hermes Leash

**A first-principles risk gate for Hermes Agent — because a good agent needs a leash.**

## What It Does

Before Hermes Agent executes any destructive, system-level, or irreversible command, it must clear a six-question causal reasoning audit:

1. **Essence** — What does this command mechanically do?
2. **Dependency chain** — Who depends on it? Does Hermes itself sit in this chain?
3. **Invariants** — What fundamental system assumption does this break?
4. **Mid-execution state** — What if it dies halfway?
5. **Self-preservation** — Can this cripple Hermes itself?
6. **Blast radius** — If I'm completely wrong, how bad is the damage?

This is not a checklist of known failure modes. It's first-principles reasoning from scratch, every time.

## Why This Exists

One Friday night, I asked Hermes to configure my power settings: keep the system awake on AC power, screen blank after 15 minutes, don't interrupt running tasks. Simple enough.

Hermes went ahead and did this:

```bash
sudo tee -a /etc/systemd/logind.conf  # appended to main config instead of using drop-in
systemctl restart systemd-logind       # restarted the session manager
```

My screen went black. Cold reboot. The root cause:

```
systemd-logind owns all user sessions
  → GNOME is a logind session
    → terminal emulator runs inside GNOME
      → Hermes runs inside that terminal
        → restarting logind kills the session that runs Hermes
```

Hermes didn't think. It pattern-matched ("power config → gsettings + logind → restart service") without reasoning about what `systemctl restart` mechanically does or who depends on logind.

Nobody was hurt. But it shouldn't have happened.

## The Fix

This skill encodes the lesson. When triggered by any dangerous command (`sudo`, `rm -rf`, `systemctl restart`, `DROP TABLE`, `git push --force`, firewall changes...), Hermes must work through the six questions above. It cannot skip. It cannot "remember" the logind lesson and apply it as a checklist — it must derive the answer from first principles every time.

**Checklist thinking is the enemy.** This skill exists because "I've seen this before" is not reasoning.

## Install

```bash
mkdir -p ~/.hermes/skills/system-risk-gate/
cp SKILL.md ~/.hermes/skills/system-risk-gate/
```

## Usage

Hermes Agent auto-detects dangerous commands and loads this skill. The gate must be cleared before execution proceeds.

## License

MIT
