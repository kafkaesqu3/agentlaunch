---
name: agentlaunch-guest-shell-after-harness
description: Use when editing agentlaunch sbx or Docker launch behavior.
category: general
---

# Harness launches in sbx or Docker end in a guest shell

After a harness exits in an sbx or Docker launch, the guest opens `bash -l` through the same entrypoint. This is the default; do not add an opt-out flag unless the user asks for one.

- Scope: harness launches only. `--host` and the `shell` target are unchanged.
- The guest command is `bash -c 'trap : INT; "$0" "$@"; trap - INT; exec "$0" bash -l'` with the entrypoint as `$0`. The `INT` trap keeps the wrapper alive when a harness dies on Ctrl+C.
- Ctrl+D in the guest shell leaves the sandbox; the launch exit code is then the guest shell's, not the harness's. Say so in the PR body.
- Docker runs the wrapper inside the existing `docker exec`, so the container is still removed afterwards.
- Keep the README and CHANGELOG lines in sync with the behavior.
