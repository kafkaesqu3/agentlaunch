---
name: sbx-clone-worktree-checkout
description: Use when sbx --clone worktree fetch or checkout fails.
category: debugging
---

# sbx clone worktree checkout

`sbx create --clone` copies the host's `origin` URL into the sandbox clone. Do not fetch `origin` inside the clone to get a worktree branch: it points at the upstream and fails for unpushed branches.

Fetch from the host's read-only mount through a `host` remote:

- Take the mount path from the sbx VM mounts, not from a guessed workspace path.
- `git remote add host <mount>` or `git remote set-url host <mount>`, then `git fetch -q host`.
- Switch to `host/<branch>` and run `git branch --set-upstream-to host/<branch>`.
- Sync agent commits back with `git merge --ff-only host/<branch>`.
- Commit identity: `sbx` leaves the clone with the sandbox user and hostname (`agent@sbx-…`), so commits leak agent identity. Copy the host's `user.name` and `user.email` for the worktree into the clone's local config, set on both author and committer. If either is unset on the host, stop the launch with a message to set it; never fall back to the sandbox identity.
- Parse `sbx ls --json` with `i.get("workspaces") or []`. Some entries lack the `workspaces` key and a plain `i["workspaces"]` raises `KeyError`.

Verify with a real `sbx` run on an unpushed branch: `origin` stays unchanged, `host` points at the mount, and `git status -sb` shows `host/<branch> [ahead 1]` after an agent commit.

Test stubs must mirror this: give the clone a bogus `origin` and report the read-only mount, or the test passes on the buggy fetch. Have the identity test unset `user.email` and expect the launch to stop. Without the identity fix, the commit author is `user@hostname`, not the host identity. See `regression-test-red-green-check`.
