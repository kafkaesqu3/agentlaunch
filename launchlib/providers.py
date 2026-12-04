"""Resolve host credentials, discover models and translate endpoints for the guest."""

import ipaddress
import json
import os
import re
from dataclasses import dataclass, field
from pathlib import Path
from urllib.error import URLError
from urllib.parse import urlencode, urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener

PRESETS = {
    "litellm": {
        "url_env": "LITELLM_BASE_URL",
        "url": "http://localhost:4000",
        "key_env": "LITELLM_MASTER_KEY",
    },
    "anthropic_url": {
        "url_env": "ANTHROPIC_BASE_URL",
        "url": "https://api.anthropic.com",
        "key_env": "ANTHROPIC_AUTH_TOKEN",
        "protocol": "anthropic",
    },
}


class LaunchError(ValueError):
    """An actionable configuration or runtime error."""


class MissingCredential(LaunchError):
    """The profile has no key available in this environment."""


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        # Do not forward credentials across a redirect.
        return None


def base(url):
    """Validate an endpoint and strip the API version while keeping path prefixes."""
    p = urlsplit(url)
    if p.scheme not in {"http", "https"} or not p.hostname or p.username is not None:
        raise LaunchError("provider URL must be an absolute HTTP(S) URL without credentials")
    if p.query or p.fragment or re.search(r"[\s\\\x00-\x1f]", url):
        raise LaunchError("provider URL cannot contain whitespace, query, fragment or backslash")
    _ = p.port  # Validate the port before passing the URL to a runtime.
    return url.rstrip("/").removesuffix("/v1").rstrip("/")


def guest_url(url, runtime):
    p = urlsplit(url)
    try:
        local = ipaddress.ip_address(p.hostname).is_loopback
    except ValueError:
        local = p.hostname == "localhost"
    if runtime == "host" or not local:
        return url
    port = f":{p.port}" if p.port else ""
    return p._replace(netloc="host.docker.internal" + port).geturl()


@dataclass
class Gateway:
    name: str
    url: str
    protocol: str
    key: str = field(repr=False)
    api_key_header: bool = False


def read_key(spec, key_var):
    value = os.getenv(key_var)
    if value or "env_file" not in spec:
        return value
    for line in Path(spec["env_file"]).read_text().splitlines():
        name, sep, value = line.partition("=")
        if sep and name.strip() == key_var:
            value = value.strip()
            if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
                return value[1:-1]
            return value
    return None


def endpoint(spec):
    url_var = spec.get("url_env", "")
    url = os.getenv(url_var)
    if url_var == "ANTHROPIC_BASE_URL":
        url = url or os.getenv("ANTHROPIC_URL")
    return base(url or spec["url"])


def resolve(name, config):
    spec = config["providers"][name]
    if spec.get("auth") == "oauth":
        raise MissingCredential(
            f"{name} signs in with Claude's OAuth login, so it has no API key to authenticate with."
        )
    key_var = spec.get("key_env", "")
    key = spec.get("api_key") or read_key(spec, key_var)
    if key_var == "ANTHROPIC_AUTH_TOKEN" and not key and os.getenv("ANTHROPIC_API_KEY"):
        key_var = "ANTHROPIC_API_KEY"
        key = os.environ[key_var]
    if not key:
        raise MissingCredential(f"{name} needs a credential. Set {key_var or 'api_key'}.")
    if any(c in key for c in "\r\n\0"):
        raise LaunchError(f"{name} requires a single-line credential in {key_var}")
    return Gateway(
        name,
        endpoint(spec),
        spec.get("protocol", "gateway"),
        key,
        spec.get("auth", "api-key" if key_var == "ANTHROPIC_API_KEY" else "bearer") == "api-key",
    )


def model_ids(data):
    if not isinstance(data, list):
        raise LaunchError("models response must contain a data array")
    ids = [row.get("id") for row in data if isinstance(row, dict)]
    valid = [m for m in ids if isinstance(m, str) and re.fullmatch(r"[\w./:@+\[\]-]+", m)]
    if not valid:
        raise LaunchError("no selectable model IDs returned. Configure --models explicitly.")
    return list(dict.fromkeys(valid))


def filter_openrouter_models(models, provider_name):
    """Remove OpenRouter-routed models from rdsec and rdsec-ccug catalogs."""
    if provider_name not in ("rdsec", "rdsec-ccug"):
        return models
    openrouter_bare = {
        "minimax-m3",
        "qwen3.8-27b",
        "nemotron-3-ultra-550b",
        "step-3.7-flash",
        "ring-2.6-1t",
        "mistral-medium-3.5",
        "rone-auto",
        "jev-1.13",
        "muse-spark-open",
        "mistral-large-4",
        "nemotron-3.5-super-vl",
        "step-5-preview",
    }
    return [m for m in models if not m.endswith("-openrouter") and m not in openrouter_bare]


def _page(url, headers):
    request = Request(url, headers=headers)
    try:
        with build_opener(NoRedirect()).open(request, timeout=12) as response:
            payload = json.load(response)
    except (URLError, OSError, ValueError) as exc:
        raise LaunchError(
            f"GET {url} failed ({exc}). Check the endpoint and key, "
            "or set an explicit list with agentlaunch provider --models."
        ) from exc
    if not isinstance(payload, dict) or not isinstance(payload.get("data"), list):
        raise LaunchError("model discovery expected an object with a data array")
    return payload


def discover(gateway):
    """Fetch a catalog using bearer or Anthropic key auth and follow Anthropic cursors."""
    headers = {"anthropic-version": "2023-06-01"}
    if gateway.api_key_header:
        headers["x-api-key"] = gateway.key
    else:
        headers["Authorization"] = "Bearer " + gateway.key
    endpoint = gateway.url + "/v1/models"
    url, rows, cursors = endpoint, [], set()
    while True:
        page = _page(url, headers)
        rows.extend(page["data"])
        if not page.get("has_more"):
            return model_ids(rows)
        cursor = page.get("last_id")
        if not isinstance(cursor, str) or not cursor or cursor in cursors:
            raise LaunchError("provider returned an invalid model pagination cursor")
        cursors.add(cursor)
        url = endpoint + "?" + urlencode({"after_id": cursor})


def choose(models, agent, requested):
    if requested:
        if requested not in models:
            raise LaunchError(f"model {requested!r} is absent. Run agentlaunch models")
        return requested
    prefs = ("gpt-", "codex", "sonnet") if agent == "codex" else ("claude-sonnet", "sonnet", "gpt-")
    for term in prefs:
        for model in models:
            if term in model.lower():
                return model
    return models[0]
