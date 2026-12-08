"""Configure an environment selection against agentenv's bundled catalog."""

from __future__ import annotations

from typing import NamedTuple

from . import variants
from .configure import provider_name
from .harness import BUILD
from .providers import LaunchError

RUNTIMES = ("sbx", "docker", "host")


def selection_arguments(parser):
    parser.add_argument("--variant", action="append", default=[], help="named recipe (repeatable)")
    parser.add_argument("--layer", action="append", default=[], help="extra layer (repeatable)")


def add_commands(add_command):
    """Register the scriptable preview and interactive environment picker."""
    for name, description in (("preview", "preview an agentenv environment selection"),
                              ("tui", "select, build and launch an agentenv environment")):
        view = add_command(name, help=description)
        view.add_argument("target", choices=BUILD, nargs="?", help="harness (default: configured)")
        view.add_argument("--runtime", choices=RUNTIMES, default="sbx")
        selection_arguments(view)
        if name == "tui":
            view.add_argument("--profile", help="provider profile for this launch")
            view.add_argument("--model", help="model override for this launch")


def draft_for(args):
    return {
        "variants": list(dict.fromkeys(args.variant)),
        "layers": list(dict.fromkeys(args.layer)),
    }


class PreparedLaunch(NamedTuple):
    harness: str
    runtime: str
    profile: str | None
    model: str | None
    artifact: str


class Picker:
    """Hold the user's editable draft and the last successfully displayed plan."""

    def __init__(self, args, config):
        self.config = config
        self.harness = args.target or config["default_agent"]
        self.runtime = args.runtime
        self.profile = args.profile
        self.model = args.model
        self.draft = draft_for(args)
        self.catalog = None
        self.plan = None
        self.choices = []

    def _catalog(self):
        current = variants.catalog()
        if self.catalog and self.catalog["revision"] != current["revision"]:
            raise LaunchError("the agentenv catalog changed; enter refresh to review it")
        self.catalog = current
        return current

    def display(self):
        """Preview the draft and invalidate launch eligibility on any error."""
        self.plan = None
        self.choices = []
        profile = self.profile or self.config["defaults"].get(
            self.harness, self.config["default_profile"]
        )
        print(f"\n{self.harness} on {self.runtime} · {profile} · {self.model or 'profile model'}")
        catalog = self._catalog()
        for group, selected in self.draft.items():
            print(group.capitalize())
            for name in dict.fromkeys([*catalog[group], *selected]):
                self.choices.append((group, name))
                mark = "x" if name in selected else " "
                print(f"  {len(self.choices):>2} [{mark}] {name}")
        plan = variants.resolve(self.harness, self.runtime, self.draft)
        print(*variants.describe(plan), sep="\n")
        self.plan = plan
        if self.runtime == "host":
            print("Native environment preview")
        else:
            print("Enter launch to build and start this selection.")

    def toggle(self, words):
        try:
            indices = list(dict.fromkeys(int(word) for word in words))
        except ValueError:
            indices = []
        if not indices or not all(1 <= index <= len(self.choices) for index in indices):
            raise LaunchError("enter option numbers shown in the picker")
        for index in indices:
            group, name = self.choices[index - 1]
            selected = self.draft[group]
            if name in selected:
                selected.remove(name)
            else:
                selected.append(name)

    def edit(self, words):
        if words == ["refresh"]:
            self.catalog = None
        elif len(words) == 3 and words[0] == "target":
            if words[1] not in BUILD or words[2] not in RUNTIMES:
                raise LaunchError(f"target {'|'.join(BUILD)} {'|'.join(RUNTIMES)}")
            self.harness, self.runtime = words[1:]
        elif words[:1] == ["profile"] and len(words) <= 2:
            if len(words) == 2:
                provider_name(self.config, words[1])
            self.profile = words[1] if len(words) == 2 else None
        elif words[:1] == ["model"] and len(words) <= 2:
            self.model = words[1] if len(words) == 2 else None
        else:
            self.toggle(words)

    def prepare(self):
        if "guest" in self.config:
            raise LaunchError("launch a variant from the host")
        if self.plan is None:
            raise LaunchError("resolve the draft successfully before launching")
        self._catalog()
        if self.profile:
            provider_name(self.config, self.profile)
        artifact = variants.build(self.plan, self.draft)
        return PreparedLaunch(self.harness, self.runtime, self.profile, self.model, artifact)


def pick(args, config):
    """Return a prepared launch on explicit request, or None when the user quits."""
    picker = Picker(args, config)
    while True:
        try:
            picker.display()
        except (ValueError, OSError) as exc:
            print(f"Preview unavailable: {exc}")
        try:
            words = input(
                "\nToggle numbers, target HARNESS RUNTIME, profile [NAME], model [ID], "
                "refresh, launch, or quit > "
            ).split()
        except EOFError:
            return None
        if words in (["quit"], ["q"]):
            return None
        try:
            if words == ["launch"]:
                return picker.prepare()
            picker.edit(words)
        except (ValueError, OSError) as exc:
            print(f"agentlaunch: {exc}")
