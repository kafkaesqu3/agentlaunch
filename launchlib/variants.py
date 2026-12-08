"""Read and display agentenv's version 1 environment selection messages."""

import json
import subprocess

from .providers import LaunchError


def _request(operation, harness, runtime, **selection):
    payload = dict(version=1, operation=operation, harness=harness, runtime=runtime, **selection)
    command = ["agentenv", "variant", operation, "--json"]
    try:
        result = subprocess.run(
            command, input=json.dumps(payload), capture_output=True, encoding="utf-8",
            timeout=15, check=False,
        )
    except FileNotFoundError as exc:
        raise LaunchError("install a variant-capable agentenv on PATH for previews") from exc
    except subprocess.TimeoutExpired as exc:
        raise LaunchError(f"agentenv variant {operation} timed out after 15 seconds") from exc
    except UnicodeError as exc:
        raise LaunchError(f"invalid UTF-8 from agentenv variant {operation}") from exc
    if result.returncode:
        reason = result.stderr.strip() or f"exit {result.returncode}"
        raise LaunchError(f"agentenv variant {operation} failed: {reason}")
    try:
        data = json.loads(result.stdout)
    except ValueError as exc:
        raise LaunchError(f"invalid JSON from agentenv variant {operation}: {exc}") from exc
    if not isinstance(data, dict) or type(data.get("version")) is not int or data["version"] != 1:
        raise LaunchError(f"expected a version 1 object from agentenv variant {operation}")
    return data


def _field(obj, key, kind=str):
    value = obj.get(key) if isinstance(obj, dict) else None
    if not isinstance(value, kind) or (kind is str and not value):
        raise LaunchError(f"invalid agentenv response: expected {kind.__name__} for {key}")
    return value


def catalog(harness, runtime):
    """Discover the choices for a target and the revision to resolve against."""
    data = _request("catalog", harness, runtime)
    _field(data, "catalog_revision")
    for group in ("variants", "layers"):
        seen = set()
        for entry in _field(data, group, list):
            name = _field(entry, "id")
            _field(entry, "description")
            if name in seen:
                raise LaunchError(f"duplicate {group} ID in agentenv catalog: {name}")
            seen.add(name)
    return data


def _origin(origin):
    if isinstance(origin, dict):
        if origin.get("explicit") is True:
            return "selected"
        if "variant" in origin:
            return "from " + _field(origin, "variant")
        if "required_by" in origin:
            return "required by " + _field(origin, "required_by")
    raise LaunchError("invalid agentenv response: unrecognized layer origin")


def _conflict_lines(data):
    if "identity" in data or "environment" in data:
        raise LaunchError("invalid agentenv conflict: contains a launch identity or environment")
    lines = []
    for conflict in _field(data, "conflicts", list):
        sources = []
        for source in _field(conflict, "sources", list):
            variant = _field(source, "variant")
            if "value" not in source:
                raise LaunchError(f"invalid agentenv conflict: missing value from {variant}")
            sources.append(f"{variant} = {json.dumps(source['value'], ensure_ascii=False)}")
        if len(sources) < 2:
            raise LaunchError("invalid agentenv conflict: expected two or more sources")
        key = _field(conflict, "layer") + "." + _field(conflict, "setting")
        lines.append(f"Conflict on {key}: " + ", ".join(sources))
    if not lines:
        raise LaunchError("invalid agentenv conflict: no conflicts supplied")
    return lines


def _resolved_lines(data):
    parent = _field(data, "parent", dict)
    lines = [
        "Environment " + _field(data, "identity"),
        "Parent " + _field(parent, "id") + " @ " + _field(parent, "revision"),
        "Artifact state: " + _field(_field(data, "environment", dict), "state"),
    ]
    for layer in _field(data, "layers", list):
        origins = ", ".join(_origin(item) for item in _field(layer, "origins", list))
        version = _field(layer, "version")
        settings = _field(layer, "settings", dict)
        details = json.dumps(settings, ensure_ascii=False, sort_keys=True) if settings else ""
        lines.append(f"  {_field(layer, 'id')} ({origins}) @ {version} {details}".rstrip())
    capabilities = _field(data, "capabilities", list)
    if capabilities:
        lines.append("Expected capabilities")
    for item in capabilities:
        lines.append(f"  {_field(item, 'kind')}: {_field(item, 'name')} [{_field(item, 'layer')}]")
    return lines


def preview(harness, runtime, revision, *, variants, layers):
    """Return a displayable preview and whether the requested selection resolved."""
    data = _request(
        "resolve", harness, runtime, catalog_revision=revision, variants=variants, layers=layers
    )
    if _field(data, "catalog_revision") != revision:
        raise LaunchError("agentenv returned a different catalog revision; refresh the catalog")
    status = _field(data, "status")
    if status == "conflict":
        return _conflict_lines(data), False
    if status != "resolved":
        raise LaunchError(f"unsupported agentenv resolution status: {status}")
    return _resolved_lines(data), True
