"""Interactive, read-only environment selection using the agentenv catalog."""

from . import variants
from .harness import BUILD
from .providers import LaunchError

RUNTIMES = ("sbx", "docker", "host")


def add_commands(add_command):
    """Add the interactive and scriptable entry points for environment previews."""
    for name, description in (
        ("preview", "preview an agentenv environment selection"),
        ("tui", "interactively preview agentenv variants and layers"),
    ):
        view = add_command(name, help=description)
        view.add_argument("target", choices=BUILD, nargs="?", help="harness (default: configured)")
        view.add_argument("--runtime", choices=RUNTIMES, default="sbx")
        view.add_argument("--variant", action="append", default=[], help="recipe (repeatable)")
        view.add_argument("--layer", action="append", default=[], help="extra layer (repeatable)")


def run(args, default_agent):
    """Preview the supplied draft once or open it for editing."""
    agent = args.target or default_agent
    draft = {
        "variants": list(dict.fromkeys(args.variant)),
        "layers": list(dict.fromkeys(args.layer)),
    }
    if args.command == "tui":
        return pick(agent, args.runtime, draft)
    catalog = variants.catalog(agent, args.runtime)
    lines, resolved = variants.preview(agent, args.runtime, catalog["catalog_revision"], **draft)
    print(*lines, sep="\n")
    return 0 if resolved else 1


def _options(catalog, draft):
    choices = []
    for group, selected in draft.items():
        entries = {entry["id"]: entry["description"] for entry in catalog[group]}
        # A refresh can retire a selected ID. Keep it visible so the user can remove it.
        for name in selected:
            entries.setdefault(name, "unavailable in this catalog")
        print(group.capitalize())
        for name, description in entries.items():
            choices.append((group, name))
            mark = "x" if name in selected else " "
            print(f"  {len(choices):>2} [{mark}] {name}  {description}")
    return choices


def _toggle(words, choices, draft):
    try:
        indices = [int(word) for word in words]
    except ValueError:
        indices = []
    if not indices or not all(1 <= index <= len(choices) for index in indices):
        print("Enter option numbers shown in the picker.")
        return False
    for index in dict.fromkeys(indices):
        group, name = choices[index - 1]
        selected = draft[group]
        if name in selected:
            selected.remove(name)
        else:
            selected.append(name)
    return True


def _screen(harness, runtime, catalog, draft):
    print(f"\nEnvironment preview · {harness} on {runtime} · {catalog['catalog_revision']}")
    choices = _options(catalog, draft)
    print()
    try:
        lines, _ = variants.preview(harness, runtime, catalog["catalog_revision"], **draft)
        print(*lines, sep="\n")
    except (LaunchError, OSError) as exc:
        print(f"Preview unavailable: {exc}")
    return choices


def _read_action():
    try:
        return input("\nToggle numbers, target HARNESS RUNTIME, refresh, or quit > ").split()
    except EOFError:
        return ["quit"]


def pick(harness, runtime, draft):
    """Edit a selection in memory, pinning its catalog revision until refresh or target change."""
    catalog = None
    choices = []
    redraw = True
    while True:
        if redraw:
            try:
                catalog = catalog or variants.catalog(harness, runtime)
                choices = _screen(harness, runtime, catalog, draft)
            except (LaunchError, OSError) as exc:
                choices = []
                print(f"Catalog unavailable for {harness} on {runtime}: {exc}")
        words = _read_action()
        if words in (["quit"], ["q"]):
            return 0
        redraw = True
        if words == ["refresh"]:
            catalog = None
        elif words[:1] == ["target"]:
            if len(words) == 3 and words[1] in BUILD and words[2] in RUNTIMES:
                harness, runtime = words[1:]
                catalog = None
            else:
                print(f"Targets: {'|'.join(BUILD)} {'|'.join(RUNTIMES)}")
                redraw = False
        else:
            redraw = _toggle(words, choices, draft)
