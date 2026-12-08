"""Resolve and build agentenv selections using its version 1 CLI protocol."""

import hashlib
import json
import re
import shutil
import subprocess
from pathlib import Path

from .providers import LaunchError


def _executable():
    path = shutil.which("agentenv")
    if not path:
        raise LaunchError("put the variant-capable agentenv checkout's tools directory on PATH")
    return Path(path).resolve()


def _object(text):
    try:
        data = json.loads(text)
    except ValueError as exc:
        raise LaunchError(f"invalid agentenv JSON: {exc}") from exc
    if not isinstance(data, dict) or type(data.get("schemaVersion")) is not int:
        raise LaunchError("expected an agentenv schemaVersion 1 object")
    if data["schemaVersion"] != 1:
        raise LaunchError(f"unsupported agentenv schemaVersion {data['schemaVersion']}")
    return data


def _field(data, key, kind=str):
    value = data.get(key) if isinstance(data, dict) else None
    if not isinstance(value, kind) or (kind is str and not value):
        raise LaunchError(f"invalid agentenv response: expected {kind.__name__} for {key}")
    return value


def catalog():
    """Read the bundled catalog adjacent to the agentenv installation selected on PATH."""
    path = _executable().parents[1] / "lib" / "agentenv" / "catalog.json"
    raw = path.read_bytes()
    data = _object(raw)
    return {
        "revision": hashlib.sha256(raw).hexdigest(),
        "variants": list(_field(data, "variants", dict)),
        "layers": list(_field(data, "layers", dict)),
    }


def _request(operation, harness, runtime, draft):
    args = [_executable(), "variant", operation, "--harness", harness, "--target", runtime]
    args.append("--json")
    for group, flag in (("variants", "--variant"), ("layers", "--layer")):
        for name in draft[group]:
            args.extend([flag, name])
    # Build progress goes straight to the terminal. Docker builds can take several minutes.
    result = subprocess.run(args, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, check=False)
    if result.returncode and not result.stdout.strip():
        raise LaunchError(f"agentenv variant {operation} exited {result.returncode}; see stderr")
    data = _object(result.stdout)
    if result.returncode or "error" in data:
        detail = _field(data, "error", dict)
        raise LaunchError(f"{_field(detail, 'code')}: {_field(detail, 'message')}")
    if data.get("harness") != harness or data.get("target") != runtime:
        raise LaunchError("agentenv returned a plan for a different harness or runtime")
    _field(data, "environmentId")
    _field(data, "artifact", dict)
    return data


def resolve(harness, runtime, draft):
    """Read the effective selection without preparing software or a runtime."""
    return _request("resolve", harness, runtime, draft)


def _origin(value):
    if value == "explicit":
        return "selected"
    if isinstance(value, str):
        for prefix, label in (("variant:", "from "), ("required-by:", "required by ")):
            if value.startswith(prefix):
                return label + value[len(prefix):]
    raise LaunchError(f"invalid agentenv layer origin: {value!r}")


def describe(plan):
    """Render the resolved layer origins, effective settings and expected capabilities."""
    lines = [
        "Environment " + plan["environmentId"],
        "Artifact state: " + _field(plan["artifact"], "availability"),
    ]
    for layer in _field(plan, "layers", list):
        origins = ", ".join(_origin(item) for item in _field(layer, "origins", list))
        settings = _field(layer, "settings", dict)
        details = " " + json.dumps(settings, sort_keys=True) if settings else ""
        lines.append(f"  {_field(layer, 'id')} ({origins}) @ {_field(layer, 'version')}{details}")
    lines.append("Expected capabilities")
    capabilities = _field(plan, "capabilities", dict)
    for kind in capabilities:
        for item in _field(capabilities, kind, list):
            layers = _field(item, "layers", list)
            if not all(isinstance(layer, str) for layer in layers):
                raise LaunchError("invalid agentenv capability layer IDs")
            owners = ", ".join(layers)
            lines.append(f"  {kind}: {_field(item, 'id')} [{owners}]")
    return lines


def build(plan, draft):
    """Prepare the previewed environment and return its validated primary kit or image ID."""
    runtime = plan["target"]
    if runtime not in ("sbx", "docker"):
        raise LaunchError("native variants support preview only; choose sbx or docker to launch")
    result = _request("build", plan["harness"], runtime, draft)
    artifact = result["artifact"]
    previous = plan["artifact"].get("buildId")
    if result["environmentId"] != plan["environmentId"] or (
        previous is not None and artifact.get("buildId") != previous
    ):
        raise LaunchError("the environment changed since preview; refresh and review the selection")
    if artifact.get("availability") != "ready":
        raise LaunchError("agentenv did not produce a ready artifact")
    if runtime == "docker":
        image = _field(artifact, "imageId")
        if not re.fullmatch(r"sha256:[a-f0-9]{64}", image):
            raise LaunchError("agentenv returned an invalid Docker image ID")
        return image
    kit = Path(_field(artifact, "reference"))
    if not kit.is_absolute() or not (kit / "spec.yaml").is_file():
        raise LaunchError(f"agentenv returned an unusable sbx workload kit: {kit}")
    return str(kit)
