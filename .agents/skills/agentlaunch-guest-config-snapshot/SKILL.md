---
name: agentlaunch-guest-config-snapshot
description: Use when agentlaunch builds a guest config snapshot.
category: general
---

# Guest config snapshots must drop host-only sections explicitly

`guest.snapshot()` deep-copies the host config. Any new top-level section is sent to every guest unless it is removed. When adding a config section, decide whether the guest needs it, and pop host-only keys in `snapshot()` (currently `host_imports` and `workspaces`).

- Add a test that inspects the guest packet and asserts host-only keys are absent.
- Keep secrets out of the guest; the sbx path uses placeholders and never receives real keys.
- If a function reads host policy from the snapshot, move that read to the host side before the snapshot.
