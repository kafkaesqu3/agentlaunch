---
name: agentlaunch-worktree-host-test
description: Use when testing agentlaunch worktree code on the host.
category: testing
---

# Run the worktree's agentlaunch script, not the installed one

The installed `agentlaunch` (`~/.local/bin/agentlaunch`) is a symlink to the main checkout, so it never runs worktree code. Check with `ls -l $(which agentlaunch)`.

Run the worktree script directly from the project folder you want to test in:

    AGENTLAUNCH_KIT=~/Projects/CAT_AI/agentenv /Users/david/orca/workspaces/agentlaunch/fix-exit/agentlaunch claude --sbx

- The kit path defaults from the script's location. From a worktree under `~/orca/workspaces` it resolves to a directory that usually does not exist, so set `AGENTLAUNCH_KIT` explicitly.
- Changes reach the installed command only after they merge to main.

## Run the test suite

`uv run pytest` fails here with `Failed to spawn: pytest` because pytest is not a uv-run executable in this repo. Run `python3 -m pytest -q tests` instead, and use `-k` to run only the tests that cover the changed modules.
