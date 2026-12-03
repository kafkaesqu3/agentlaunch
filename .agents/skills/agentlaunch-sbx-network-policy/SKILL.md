---
name: agentlaunch-sbx-network-policy
description: Use when agentlaunch --internet or sbx network allow rules.
category: general
---

# Network policy in agentlaunch is per workspace

Network commands change only the entry for the current project's workspace, keyed by the sbx-translated cwd. Never change a global default or another workspace's entry.

- Resolve the workspace with `runtime.sbx_path(Path.cwd())`. `runtime.workspace_network(config)` defaults to that key.
- Pass the host-side policy into `runtime.sbx(args, config, net)` and `sandbox(config, net)`. Do not read it back from the guest snapshot.
- Test with two workspaces in the config: change one, assert the other keeps its network mode and allow list.
- `--internet` only applies to `sbx` launches; keep the error for other runtimes.
