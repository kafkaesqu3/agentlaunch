"""Create Codex's model catalog in the executing runtime, then start the harness."""

import hashlib
import json
import os
import sys
import tempfile
from pathlib import Path


def run():
    """Write content-addressed model metadata, then replace this process with Codex."""
    models = json.loads(sys.argv[1])
    rows = [
        {
            "slug": model,
            "display_name": model,
            "description": model,
            "visibility": "list",
            "priority": index,
            "shell_type": "unified_exec",
            "supported_in_api": True,
            "supported_reasoning_levels": [],
            "experimental_supported_tools": [],
            "support_verbosity": False,
            "base_instructions": "You are a coding assistant.",
            "truncation_policy": {"mode": "tokens", "limit": 10000},
        }
        for index, model in enumerate(models)
    ]
    data = json.dumps({"models": rows}).encode()
    directory = Path.home() / ".cache" / "agentlaunch"
    directory.mkdir(parents=True, exist_ok=True, mode=0o700)
    path = directory / (hashlib.sha256(data).hexdigest() + ".json")
    with tempfile.NamedTemporaryFile(dir=directory, delete=False) as stream:
        try:
            stream.write(data)
            stream.close()
            os.replace(stream.name, path)
        finally:
            Path(stream.name).unlink(missing_ok=True)
    args = ["codex", "-c", "model_catalog_json=" + json.dumps(str(path)), *sys.argv[2:]]
    os.execvp("codex", args)


if __name__ == "__main__":
    run()
