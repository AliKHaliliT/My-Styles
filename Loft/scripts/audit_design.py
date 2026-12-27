"""Audit the design's ledgers and the tree around them against the six rules of docs/DESIGN.md.

A design kept as text is held by three ledgers at the root. The brief states every requirement
with its numbers, the test that holds it, the tools the test runs, a deliberately broken design
the test must fail on and what a pass does not show. The measures ledger holds every value
accepted for a measured number, each with its reason, and grows only by appending. The tools
ledger writes down every tool with its version and how the maker's package is cut. This script
decides the shapes of the three and what binds them to the tree: one test for each requirement
and one requirement for each test under tests/design, a planted break that stands at exactly
one place of a design file, a design folder of text alone, a build folder git never tracks, the
harness wired into the suite, every release record signed with a commit and a package, and, in
a project aligned to the style, the style's design tools standing as the alignment left them.

What a run decides is the harness's, which judges each number against its limits, turns the
verdict around on the broken design and stops a number that moved. What neither decides stays
with review, and docs/DESIGN.md names it beside each rule. A check the tree gave nothing to run
is named as not run. Run with --selftest first on any change to this file, because a check that
never fires and a check that cannot fire look identical.
"""

import ast
import io
import re
import subprocess
import sys
import tempfile
import tomllib
from datetime import date
from pathlib import Path
from typing import Any, TypeGuard

ROOT = Path(__file__).resolve().parent.parent

BRIEF, MEASURES, TOOLS = "brief.toml", "measures.toml", "tools.toml"
DESIGN, CHECKS, BUILD, RELEASES = "design", "tests/design", "build", "docs/releases"
# Where a repository keeps the images it embeds, the one home of a tracked file that is not text.
ASSETS = "util_resources/"
HARNESS = "scripts/design_harness.py"
# The design tools a project carries verbatim from the style, beside the documents its guide marks frozen.
FROZEN_TOOLS = ("scripts/audit_design.py", "scripts/cut_release.py", HARNESS)
# This sentence dates the freeze's arrival in the tree's own history, so it is what the check searches for.
FREEZE_SCOPE = "the style's design tools held as the alignment left them: the design audit, the release tool and the harness"
ALIGNED = re.compile(r"^Aligned to .+ at `?(?P<pin>[0-9a-f]{7,40})`?\.?$", re.MULTILINE)
MEASURE_NAME = re.compile(r"^[a-z][a-z0-9_]*$")
TEST_NAME = re.compile(r"^(?P<file>tests/design/[A-Za-z0-9_/]+\.py)::(?P<name>test_[A-Za-z0-9_]+)$")
RELEASE_LINES = {
    "Date": re.compile(r"^Date: (\d{4}-\d{2}-\d{2})$", re.MULTILINE),
    "Commit": re.compile(r"^Commit: ([0-9a-f]{40})$", re.MULTILINE),
    "Package": re.compile(r"^Package: ([0-9a-f]{64})$", re.MULTILINE),
    "Approved by": re.compile(r"^Approved by: ([^\s<>\[\]{}][^<>\[\]{}]*)$", re.MULTILINE),
}
RELEASE_SECTIONS = ("## What was sent", "## What the checks showed", "## What they do not show")
ALL_FIRE = "every rule fires"


def git(root: Path, *args: str) -> str:
    """One git call in the project; empty when git says no."""
    # The arguments are this script's own constants and git is the tool the family runs on.
    done = subprocess.run(["git", *args], cwd=root, capture_output=True, text=True, encoding="utf-8", errors="replace", check=False)  # noqa: S603, S607
    return done.stdout if done.returncode == 0 else ""


def tracked_files(root: Path) -> list[str]:
    """Every tracked path outside a project kept inside this one, posix and relative to the root."""
    paths = [path for path in git(root, "ls-files", "-z").split("\0") if path]
    nests = {path.rsplit("/", 1)[0] for path in paths if path.endswith("/AGENTS.md") and not path.startswith(("docs/", "edition/"))}
    return [path for path in paths if not any(path.startswith(f"{nest}/") for nest in nests)]


def read_ledger(problems: list[str], root: Path, name: str, why: str) -> dict[str, Any] | None:
    """A ledger as TOML parsed it, or nothing with the finding where it is missing or does not parse."""
    path = root / name
    if not path.is_file():
        problems.append(f"{name}: missing; {why}")
        return None
    try:
        return tomllib.loads(path.read_text(encoding="utf-8", errors="replace"))
    except tomllib.TOMLDecodeError as error:
        problems.append(f"{name}: does not parse as TOML ({error})")
        return None


def is_number(value: object) -> TypeGuard[float]:
    """Whether a TOML value is a number, which a truth value is not."""
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def is_sentence(value: object) -> bool:
    """Whether a TOML value is words that close with a full stop."""
    return isinstance(value, str) and bool(value.strip()) and value.strip().endswith(".")


def is_words(value: object) -> bool:
    """Whether a TOML value is a string that holds something."""
    return isinstance(value, str) and bool(value.strip())


def design_checks(root: Path) -> dict[str, set[str]]:
    """Every test function at the top of every test file under tests/design, by the file's path."""
    found: dict[str, set[str]] = {}
    folder = root / CHECKS
    for path in sorted(folder.rglob("test_*.py")) if folder.is_dir() else []:
        tree = ast.parse(path.read_text(encoding="utf-8", errors="replace"))
        found[path.relative_to(root).as_posix()] = {node.name for node in tree.body if isinstance(node, ast.FunctionDef) and node.name.startswith("test_")}
    return found


def check_words(problems: list[str], entry: dict[str, Any], label: str) -> None:
    """A requirement says what it demands, what is measured and in what unit, and what a pass does not show."""
    if not is_sentence(entry.get("states")):
        problems.append(f"{BRIEF}: {label} does not state its demand as a sentence under states")
    if not isinstance(entry.get("measure"), str) or not MEASURE_NAME.match(entry["measure"]):
        problems.append(f"{BRIEF}: {label} names no measure; a measure is a lowercase name such as cutoff_hz")
    if not is_words(entry.get("unit")):
        problems.append(f"{BRIEF}: {label} gives its measure no unit")
    if not is_sentence(entry.get("does_not_show")):
        problems.append(f"{BRIEF}: {label} does not say what a pass does not show, as a sentence under does_not_show")
    tools = entry.get("tools")
    if not isinstance(tools, list) or not all(is_words(tool) for tool in tools):
        problems.append(f"{BRIEF}: {label} does not list the tools its test runs under tools, an empty list where it runs none")


def check_limits(problems: list[str], entry: dict[str, Any], label: str) -> None:
    """A requirement is written with numbers: a limit below, a limit above or both, and how closely a rerun repeats."""
    low, high = entry.get("at_least"), entry.get("at_most")
    if low is None and high is None:
        problems.append(f"{BRIEF}: {label} has no limit; a requirement is written with a number under at_least, at_most or both")
    for name, value in (("at_least", low), ("at_most", high)):
        if value is not None and not is_number(value):
            problems.append(f"{BRIEF}: {label} writes {name} as {value!r}; a limit is a number")
    if is_number(low) and is_number(high) and low > high:
        problems.append(f"{BRIEF}: {label} sets at_least above at_most, so no number can meet it")
    within = entry.get("repeats_within")
    if not is_number(within) or within < 0:
        problems.append(f"{BRIEF}: {label} does not say how closely a rerun repeats, a number of zero or more under repeats_within")


def check_test(problems: list[str], entry: dict[str, Any], label: str, checks: dict[str, set[str]]) -> None:
    """A requirement names its test, a function that stands at the top of a test file under tests/design."""
    named = TEST_NAME.match(entry["test"]) if isinstance(entry.get("test"), str) else None
    if named is None:
        problems.append(f"{BRIEF}: {label} names no test; a test is named as {CHECKS}/<file>.py::<function>")
    elif named["name"] not in checks.get(named["file"], set()):
        problems.append(f"{BRIEF}: {label} names {entry['test']}, and no such function stands at the top of that file")


def check_break(problems: list[str], root: Path, entry: dict[str, Any], label: str) -> None:
    """A requirement plants one break: a text that stands exactly once in a design file, and what replaces it."""
    broken = entry.get("broken")
    if not isinstance(broken, dict) or not all(isinstance(broken.get(key), str) for key in ("file", "find", "put")):
        problems.append(f"{BRIEF}: {label} plants no break; a break is a table under broken with a file, the text to find and the text to put")
        return
    file, find, put = broken["file"], broken["find"], broken["put"]
    target = root / file
    if not file.startswith(f"{DESIGN}/") or not target.is_file():
        problems.append(f"{BRIEF}: {label} plants its break in {file or 'no file'}; a break is planted in a file under {DESIGN}/")
        return
    stands = target.read_text(encoding="utf-8", errors="replace").count(find) if find else 0
    if stands != 1:
        problems.append(f"{BRIEF}: {label} plants its break on a text that stands {stands} time(s) in {file}; a break is planted at exactly one place")
    if find == put:
        problems.append(f"{BRIEF}: {label} plants a break that changes nothing, since what it puts is what it finds")


def check_brief(problems: list[str], root: Path) -> list[dict[str, Any]]:
    """Every requirement in its shape, one test to each and one requirement to every test under tests/design."""
    brief = read_ledger(problems, root, BRIEF, "the brief states every requirement of the design with its numbers")
    if brief is None:
        return []
    entries = [entry for entry in brief.get("requirement", []) if isinstance(entry, dict)] if isinstance(brief.get("requirement"), list) else []
    if not entries:
        problems.append(f"{BRIEF}: states no requirement; a design with nothing demanded of it has nothing to check")
    checks = design_checks(root)
    seen: dict[str, dict[str, str]] = {"id": {}, "measure": {}, "test": {}}
    for position, entry in enumerate(entries, 1):
        label = str(entry["id"]) if is_words(entry.get("id")) else f"requirement {position}"
        if not is_words(entry.get("id")):
            problems.append(f"{BRIEF}: {label} has no id")
        check_words(problems, entry, label)
        check_limits(problems, entry, label)
        check_test(problems, entry, label, checks)
        check_break(problems, root, entry, label)
        for key in seen:
            value = entry.get(key)
            if isinstance(value, str) and value in seen[key]:
                problems.append(f"{BRIEF}: {label} and {seen[key][value]} share the {key} {value}; a requirement has an id, a measure and a test of its own")
            elif isinstance(value, str):
                seen[key][value] = label
    for file, names in sorted(checks.items()):
        problems.extend(
            f"{file}::{name}: no requirement names this test; a design check holds exactly one requirement, and a test of the code lives under tests/src"
            for name in sorted(names) if f"{file}::{name}" not in seen["test"]
        )
    return entries


def is_text(data: bytes) -> bool:
    """Whether a file's bytes are text, which is UTF-8 with no zero byte in it."""
    if b"\0" in data:
        return False
    try:
        data.decode("utf-8")
    except UnicodeDecodeError:
        return False
    return True


def check_design(problems: list[str], root: Path, tracked: list[str]) -> None:
    """The design is tracked text, the build folder is never tracked, and nothing else tracked is a file that is not text."""
    drawn = [path for path in tracked if path.startswith(f"{DESIGN}/")]
    if not drawn:
        problems.append(f"{DESIGN}/: holds no tracked file; the design lives in text files there")
    for path in tracked:
        file = root / path
        if path.startswith(ASSETS) or not file.is_file() or is_text(file.read_bytes()):
            continue
        if path.startswith(f"{DESIGN}/"):
            problems.append(f"{path}: is not text; the design lives in text files, and what a tool derives from them is rebuilt")
        else:
            problems.append(f"{path}: is tracked and is not text; everything but the design's text is rebuilt, so a derived file is never tracked, and an image the repository embeds lives under {ASSETS}")
    problems.extend(f"{path}: is tracked under {BUILD}/; what is built is rebuilt and never tracked" for path in tracked if path.startswith(f"{BUILD}/"))
    if not git(root, "check-ignore", f"{BUILD}/planted").strip():
        problems.append(f".gitignore: does not ignore {BUILD}/; what is built is rebuilt and never tracked")


def check_accepted(problems: list[str], entries: list[Any]) -> dict[str, float]:
    """Every entry of the measures ledger in its shape, its dates never running backward, and the last value accepted for each measure."""
    last: dict[str, float] = {}
    latest = ""
    for position, entry in enumerate(entries, 1):
        where = f"{MEASURES}: entry {position}"
        if not isinstance(entry, dict) or not is_words(entry.get("measure")) or not is_number(entry.get("value")):
            problems.append(f"{where} does not name a measure and a number accepted for it under value")
            continue
        if not is_sentence(entry.get("reason")):
            problems.append(f"{where} accepts {entry['measure']} with no reason; a value is accepted with a reason, as a sentence")
        try:
            day = date.fromisoformat(entry["on"]).isoformat() if isinstance(entry.get("on"), str) else ""
        except ValueError:
            day = ""
        if not day:
            problems.append(f"{where} does not say the day it was accepted on, as YYYY-MM-DD")
        elif day < latest:
            problems.append(f"{where} is dated {day}, before the entry above it; the ledger grows by appending")
        latest = max(latest, day)
        last[entry["measure"]] = float(entry["value"])
    return last


def landing_base(root: Path) -> str | None:
    """The commit this tree left main at, or nothing where it knows no main."""
    for ref in ("main", "origin/main"):
        if git(root, "rev-parse", "--verify", "--quiet", ref).strip():
            return git(root, "merge-base", "HEAD", ref).strip() or None
    return None


def check_measures(problems: list[str], root: Path, requirements: list[dict[str, Any]]) -> None:
    """Every requirement's measure has an accepted value inside its limits, and the ledger extends the one main holds."""
    ledger = read_ledger(problems, root, MEASURES, "every measured number has an accepted value, each with its reason")
    if ledger is None:
        return
    last = check_accepted(problems, ledger["accepted"] if isinstance(ledger.get("accepted"), list) else [])
    for entry in requirements:
        measure, label = entry.get("measure"), entry.get("id")
        if not isinstance(measure, str):
            continue
        if measure not in last:
            problems.append(f'{MEASURES}: holds no accepted value for {measure}, which {label} limits; accept it with pytest {CHECKS} --accept "<reason>"')
            continue
        low, high = entry.get("at_least"), entry.get("at_most")
        if (is_number(low) and last[measure] < low) or (is_number(high) and last[measure] > high):
            problems.append(f"{MEASURES}: accepts {measure} at {last[measure]!r}, outside the limits {label} sets; a value outside its limits is no value to accept")
    base = landing_base(root)
    held = git(root, "show", f"{base}:./{MEASURES}") if base is not None else ""
    if held and not (root / MEASURES).read_text(encoding="utf-8", errors="replace").replace("\r\n", "\n").startswith(held.replace("\r\n", "\n")):
        problems.append(f"{MEASURES}: an entry main already holds was changed or removed; the ledger grows by appending, and a value that was wrong is answered by a new entry with its reason")


def check_tool(problems: list[str], tool: dict[str, Any], label: str) -> None:
    """A tool is written with what it does, its version and how this machine is asked for that version."""
    if not is_sentence(tool.get("does")):
        problems.append(f"{TOOLS}: {label} does not say what it does, as a sentence under does")
    if not is_words(tool.get("version")):
        problems.append(f"{TOOLS}: {label} is written with no version; a tool is written down with the version the accepted measures were taken with")
    kind = tool.get("kind")
    if kind == "library":
        if not is_words(tool.get("distribution")):
            problems.append(f"{TOOLS}: {label} is a library with no distribution to read its version from")
    elif kind == "program":
        commands, arguments = tool.get("commands"), tool.get("version_arguments")
        if not isinstance(commands, list) or not commands or not all(is_words(command) for command in commands):
            problems.append(f"{TOOLS}: {label} is a program with no command to find it by under commands")
        if not isinstance(arguments, list) or not all(isinstance(argument, str) for argument in arguments):
            problems.append(f"{TOOLS}: {label} does not list under version_arguments what the program is asked its version with")
        try:
            re.compile(tool["version_pattern"]) if is_words(tool.get("version_pattern")) else problems.append(f"{TOOLS}: {label} has no version_pattern to read its version by")
        except re.error as error:
            problems.append(f"{TOOLS}: {label} reads its version by a pattern that does not compile ({error})")
    else:
        problems.append(f"{TOOLS}: {label} is of kind {kind!r}; a tool is a program or a library")


def check_tools(problems: list[str], root: Path, requirements: list[dict[str, Any]]) -> None:
    """Every tool in its shape, every tool a requirement names written down, no tool written that no test runs, and the release commands."""
    ledger = read_ledger(problems, root, TOOLS, "every tool a design check runs is written down with its version")
    if ledger is None:
        return
    written: set[str] = set()
    for position, tool in enumerate(tool for tool in ledger.get("tool", []) if isinstance(tool, dict)):
        label = str(tool["name"]) if is_words(tool.get("name")) else f"tool {position + 1}"
        if not is_words(tool.get("name")):
            problems.append(f"{TOOLS}: {label} has no name")
        elif label in written:
            problems.append(f"{TOOLS}: {label} is written twice; a tool has one line and one version")
        written.add(label)
        check_tool(problems, tool, label)
    run = {tool for entry in requirements if isinstance(entry.get("tools"), list) for tool in entry["tools"] if isinstance(tool, str)}
    problems.extend(f"{BRIEF}: a requirement's test runs {tool}, which {TOOLS} does not write down" for tool in sorted(run - written))
    problems.extend(f"{TOOLS}: {tool} is written and no requirement's test runs it; a tool that left the design leaves the ledger" for tool in sorted(written - run))
    release = ledger.get("release")
    if not isinstance(release, dict):
        release = {}
    for key, slot in (("checks", "{report}"), ("package", "{destination}")):
        command = release.get(key)
        if not isinstance(command, list) or not command or not all(isinstance(part, str) for part in command) or slot not in command:
            problems.append(f"{TOOLS}: its release table gives no {key} command with {slot} among its arguments, so the release tool has nothing to run")


def check_wiring(problems: list[str], root: Path) -> None:
    """The harness is in the tree and the suite's root conftest names it, so every design check is held while it runs."""
    if not (root / HARNESS).is_file():
        problems.append(f"{HARNESS}: missing; the harness is what holds a design check to the brief while it runs")
    conftest = root / "tests/conftest.py"
    named = False
    if conftest.is_file():
        for node in ast.parse(conftest.read_text(encoding="utf-8", errors="replace")).body:
            if isinstance(node, ast.Assign) and any(isinstance(target, ast.Name) and target.id == "pytest_plugins" for target in node.targets):
                named = "design_harness" in ast.unparse(node.value)
    if not named:
        problems.append("tests/conftest.py: does not name design_harness under pytest_plugins, so no design check is held to the brief")
    pyproject = root / "pyproject.toml"
    settings = tomllib.loads(pyproject.read_text(encoding="utf-8", errors="replace")) if pyproject.is_file() else {}
    if "scripts" not in settings.get("tool", {}).get("pytest", {}).get("ini_options", {}).get("pythonpath", []):
        problems.append("pyproject.toml: pytest's pythonpath does not hold scripts, so the suite cannot load the harness")


def check_releases(problems: list[str], root: Path) -> None:
    """Every release record names its day, the commit it was cut from, the package it sent and the person who approved it."""
    folder = root / RELEASES
    for record in sorted(folder.glob("*.md")) if folder.is_dir() else []:
        rel, text = record.relative_to(root).as_posix(), record.read_text(encoding="utf-8", errors="replace")
        found = {name: pattern.search(text) for name, pattern in RELEASE_LINES.items()}
        problems.extend(
            f"{rel}: has no line that reads {name}: with {'a person' + chr(39) + 's name' if name == 'Approved by' else 'its value'} after it; a release names its day, its commit, its package and the person who approved it"
            for name, match in found.items() if match is None
        )
        problems.extend(f"{rel}: has no section headed {section}" for section in RELEASE_SECTIONS if section not in text.split("\n"))
        if found["Date"] is not None and not record.name.startswith(found["Date"].group(1)):
            problems.append(f"{rel}: is dated {found['Date'].group(1)} inside and another day in its name")
        if found["Commit"] is not None and not git(root, "cat-file", "-t", found["Commit"].group(1)).strip() == "commit":
            problems.append(f"{rel}: names the commit {found['Commit'].group(1)[:12]}, which this history does not hold; a package is cut from a commit of this project")


def freeze_base(root: Path) -> str | None:
    """The commit an aligned project's design tools are held from, the later of its alignment and this rule's arrival, or nothing in a tree that is not aligned."""
    upstream = root / "docs/UPSTREAM.md"
    aligned = ALIGNED.search(upstream.read_text(encoding="utf-8", errors="replace")) if upstream.is_file() else None
    if aligned is None:
        return None
    born = git(root, "log", "--reverse", "--format=%H", "-G", f"^Aligned to .* at `*{aligned['pin'][:7]}", "--", "docs/UPSTREAM.md").split("\n")[0].strip()
    binding = git(root, "log", "--reverse", "--format=%H", "-S", FREEZE_SCOPE, "--", "scripts/audit_design.py").split("\n")[0].strip()
    if not born or not binding:
        return None
    # The later of the two commits, read from history: the rule's arrival where commits lead from the alignment to it.
    return binding if git(root, "rev-list", "-1", f"{born}..{binding}").strip() else born


def check_freeze(problems: list[str], root: Path) -> None:
    """In a project aligned to the style, the design tools stand as the alignment left them, but for a change an open upstream entry names."""
    base = freeze_base(root)
    if base is None:
        return
    carried = (root / "docs/UPSTREAM.md").read_text(encoding="utf-8", errors="replace").partition("## Open")[2]
    for row in git(root, "diff", "--relative", "--no-renames", "--name-status", base, "--", *FROZEN_TOOLS).split("\n"):
        _, _, path = row.partition("\t")
        if path and path not in carried:
            problems.append(
                f"{path}: differs from what it was at this project's commit {base[:12]}, from which its alignment is held; a design tool the style carries changes only"
                f" when the project re-aligns, so put the file back with git checkout {base[:12]} -- {path}, or carry the change as an open entry in docs/UPSTREAM.md that names the file"
            )


def unrun_checks(root: Path) -> list[str]:
    """Every check the tree gave nothing to run, each named with what it needs."""
    unrun = []
    if not any((root / RELEASES).glob("*.md")):
        unrun.append(f"check_releases did not run: {RELEASES} holds no record in this tree, so no package has been released from it")
    if landing_base(root) is None:
        unrun.append("the measures ledger was not held to the one main holds: this repository knows no branch named main")
    if not (root / "docs/UPSTREAM.md").is_file():
        unrun.append("check_freeze did not run: docs/UPSTREAM.md is absent, so this tree is aligned to no style and its design tools are its own")
    return unrun


def audit(root: Path) -> list[str]:
    """Every disagreement between the project at the root and the six rules, as far as a tree decides them."""
    problems: list[str] = []
    tracked = tracked_files(root)
    requirements = check_brief(problems, root)
    check_design(problems, root, tracked)
    check_measures(problems, root, requirements)
    check_tools(problems, root, requirements)
    check_wiring(problems, root)
    check_releases(problems, root)
    check_freeze(problems, root)
    return problems


# The files of a project of the selftest's own making, legal under every rule.
REQUIREMENT = (
    '[[requirement]]\nid = "R1"\nstates = "The part is at most 5 mm long."\nmeasure = "length_mm"\nunit = "mm"\nat_most = 5.0\nrepeats_within = 0.001\n'
    'test = "tests/design/test_part.py::test_the_part_is_short_enough"\ntools = ["ruler"]\ndoes_not_show = "That the built part is that long."\n'
    'broken = { file = "design/part.toml", find = "length_mm = 4.0", put = "length_mm = 9.0" }\n'
)
ACCEPTED = '[[accepted]]\nmeasure = "length_mm"\nvalue = 4.0\non = "2026-01-02"\nreason = "First measured."\n'
RULER = '[[tool]]\nname = "ruler"\ndoes = "Measures the part."\nkind = "library"\ndistribution = "ruler"\nversion = "1.0"\n'
GAUGE = '[[tool]]\nname = "gauge"\ndoes = "Measures the part again."\nkind = "program"\ncommands = ["gauge"]\nversion_arguments = ["--version"]\nversion_pattern = "gauge (\\\\d+)"\nversion = "2"\n'
RELEASE_TABLE = '\n[release]\nchecks = ["python", "check.py", "{report}"]\npackage = ["python", "package.py", "{destination}"]\n'
CHECK = "def test_the_part_is_short_enough(held):\n    held.measure(4.0)\n"
RECORD = "docs/releases/2026-01-02-first-article.md"
LEGAL = {
    ".gitignore": "build/\n",
    BRIEF: REQUIREMENT,
    MEASURES: ACCEPTED,
    TOOLS: RULER + RELEASE_TABLE,
    "design/part.toml": "length_mm = 4.0\n",
    "tests/conftest.py": 'pytest_plugins = ["design_harness"]\n',
    "tests/design/test_part.py": CHECK,
    HARNESS: "# The harness.\n",
    "scripts/cut_release.py": "# The release tool.\n",
    "pyproject.toml": '[tool.pytest.ini_options]\npythonpath = ["scripts"]\n',
}
ALIGNMENT = "Aligned to Planted at `0123456789ab`."
UPSTREAM = f"# Upstream\n\n{ALIGNMENT}\n\n## Open\n\n"
# The headings of a release record and its package are written out here, so a heading dropped from the rule's own
# list, or a digit from what a package may hold, is a plant that stops firing.
HEADINGS = ("## What was sent", "## What the checks showed", "## What they do not show")
PACKAGE = "a1" * 32
Step = tuple[str, ...]


def swap(path: str, old: str, new: str) -> Step:
    """A step that replaces a text standing in a file."""
    return ("swap", path, old, new)


def write(path: str, text: str) -> Step:
    """A step that writes a file whole."""
    return ("write", path, text)


def second(changes: dict[str, str]) -> str:
    """A second requirement beside the legal one, differing from it by the fields given."""
    fields = {"id": "R2", "measure": "width_mm", "test": "tests/design/test_part.py::test_the_part_is_narrow_enough", **changes}
    text = REQUIREMENT
    for key, value in fields.items():
        text = re.sub(rf'^{key} = "[^"]*"$', f'{key} = "{value}"', text, flags=re.MULTILINE)
    return REQUIREMENT + "\n" + text


SECOND_CHECK = CHECK + "\n\ndef test_the_part_is_narrow_enough(held):\n    held.measure(4.0)\n"
SECOND_ACCEPTED = ACCEPTED + '\n[[accepted]]\nmeasure = "width_mm"\nvalue = 4.0\non = "2026-01-02"\nreason = "First measured."\n'


def brief_plants() -> list[tuple[str | None, tuple[Step, ...]]]:
    """The plants against the brief, one field or one binding broken in each, beside the legal shapes that look like one."""
    line = "length_mm = 4.0\n"
    return [
        ("brief.toml: missing", (("delete", BRIEF),)),
        ("does not parse as TOML", (write(BRIEF, "[[requirement\n"),)),
        ("states no requirement", (write(BRIEF, ""),)),
        ("requirement 1 has no id", (swap(BRIEF, 'id = "R1"\n', ""),)),
        ("requirement 1 has no id", (swap(BRIEF, 'id = "R1"', 'id = ["R1"]'),)),
        ("states no requirement", (write(BRIEF, 'requirement = ["words"]\n'),)),
        ("does not state its demand", (swap(BRIEF, "at most 5 mm long.", "at most 5 mm long"),)),
        ("does not state its demand", (swap(BRIEF, 'states = "The part is at most 5 mm long."\n', ""),)),
        ("names no measure", (swap(BRIEF, 'measure = "length_mm"', 'measure = "Length"'),)),
        ("names no measure", (swap(BRIEF, 'measure = "length_mm"', 'measure = "length_mm!"'),)),
        ("names no measure", (swap(BRIEF, 'measure = "length_mm"\n', ""),)),
        (None, (write(BRIEF, second({"measure": "w"})), write("tests/design/test_part.py", SECOND_CHECK), write(MEASURES, SECOND_ACCEPTED.replace("width_mm", "w")))),
        ("gives its measure no unit", (swap(BRIEF, 'unit = "mm"\n', ""),)),
        ("gives its measure no unit", (swap(BRIEF, 'unit = "mm"', 'unit = " "'),)),
        ("does not say what a pass does not show", (swap(BRIEF, 'does_not_show = "That the built part is that long."\n', ""),)),
        ("does not list the tools", (swap(BRIEF, 'tools = ["ruler"]\n', ""),)),
        ("does not list the tools", (swap(BRIEF, 'tools = ["ruler"]', 'tools = ["ruler", ""]'),)),
        ("does not list the tools", (swap(BRIEF, 'tools = ["ruler"]', "tools = 5"),)),
        ("has no limit", (swap(BRIEF, "at_most = 5.0\n", ""),)),
        ("a limit is a number", (swap(BRIEF, "at_most = 5.0", 'at_most = "5.0"'),)),
        ("a limit is a number", (swap(BRIEF, "at_most = 5.0", "at_most = true"),)),
        ("writes at_least as", (swap(BRIEF, "at_most = 5.0", 'at_least = "1.0"\nat_most = 5.0'),)),
        (None, (swap(BRIEF, "at_most = 5.0", "at_most = 5"),)),
        ("sets at_least above at_most", (swap(BRIEF, "at_most = 5.0", "at_least = 6.0\nat_most = 5.0"),)),
        (None, (swap(BRIEF, "at_most = 5.0", "at_least = 1.0\nat_most = 5.0"),)),
        (None, (swap(BRIEF, "at_most = 5.0", "at_least = 4.0\nat_most = 4.0"),)),
        ("does not say how closely a rerun repeats", (swap(BRIEF, "repeats_within = 0.001\n", ""),)),
        ("does not say how closely a rerun repeats", (swap(BRIEF, "repeats_within = 0.001", "repeats_within = -1.0"),)),
        (None, (swap(BRIEF, "repeats_within = 0.001", "repeats_within = 0"),)),
        ("names no test", (swap(BRIEF, "tests/design/test_part.py::", "tests/src/test_part.py::"),)),
        ("names no test", (swap(BRIEF, "tests/design/test_part.py::", "tests/design/.py::"),)),
        ("names no test", (swap(BRIEF, "::test_the_part_is_short_enough", "::test_"),)),
        ("names no test", (swap(BRIEF, '::test_the_part_is_short_enough"', '::test_the_part_is_short_enough!"'),)),
        (None, (write("tests/design/Sub2/test_Part2.py", "def test_The_part_2(held):\n    held.measure(4.0)\n"), ("delete", "tests/design/test_part.py"), swap(BRIEF, "tests/design/test_part.py::test_the_part_is_short_enough", "tests/design/Sub2/test_Part2.py::test_The_part_2"))),
        (None, (write("tests/design/test_part.py", "def helper():\n    return 4.0\n\n\n" + CHECK),)),
        ("no such function stands at the top", (swap(BRIEF, "::test_the_part_is_short_enough", "::test_the_part_is_absent"),)),
        ("plants no break", (swap(BRIEF, 'broken = { file = "design/part.toml", find = "length_mm = 4.0", put = "length_mm = 9.0" }\n', ""),)),
        *(("plants no break", (swap(BRIEF, f'{key} = "{value}"', f"{key} = 1"),)) for key, value in (("file", "design/part.toml"), ("find", "length_mm = 4.0"), ("put", "length_mm = 9.0"))),
        ("a break is planted in a file under design/", (swap(BRIEF, 'file = "design/part.toml"', 'file = "pyproject.toml"'),)),
        ("a break is planted in a file under design/", (swap(BRIEF, 'file = "design/part.toml"', 'file = "design/absent.toml"'),)),
        ("stands 0 time(s)", (swap(BRIEF, 'find = "length_mm = 4.0"', 'find = "length_mm = 7.0"'),)),
        ("stands 0 time(s)", (swap(BRIEF, 'find = "length_mm = 4.0"', 'find = ""'),)),
        ("stands 2 time(s)", (write("design/part.toml", line + line),)),
        ("changes nothing", (swap(BRIEF, 'put = "length_mm = 9.0"', 'put = "length_mm = 4.0"'),)),
        ("share the id", (write(BRIEF, second({"id": "R1"})), write("tests/design/test_part.py", SECOND_CHECK), write(MEASURES, SECOND_ACCEPTED))),
        ("share the measure", (write(BRIEF, second({"measure": "length_mm"})), write("tests/design/test_part.py", SECOND_CHECK))),
        ("share the test", (write(BRIEF, second({"test": "tests/design/test_part.py::test_the_part_is_short_enough"})), write(MEASURES, SECOND_ACCEPTED))),
        (None, (write(BRIEF, second({})), write("tests/design/test_part.py", SECOND_CHECK), write(MEASURES, SECOND_ACCEPTED))),
        ("no requirement names this test", (write("tests/design/test_part.py", SECOND_CHECK),)),
    ]


def tree_plants() -> list[tuple[str | None, tuple[Step, ...]]]:
    """The plants against the design folder, the build folder and the harness's wiring."""
    return [
        ("holds no tracked file", (("untrack", "design/part.toml"),)),
        ("is not text; the design lives", (("track", "design/part.bin"),)),
        ("is tracked and is not text", (("track", "part.bin"),)),
        ("is tracked and is not text", (("track", "part.latin"),)),
        (None, (("track", "apps/client/AGENTS.md"), ("track", "apps/client/inner.bin"))),
        ("apps/part.bin: is tracked and is not text", (("track", "apps/client/AGENTS.md"), ("track", "apps/part.bin"))),
        ("edition/overlay/part.bin: is tracked and is not text", (("track", "edition/overlay/AGENTS.md"), ("track", "edition/overlay/part.bin"))),
        ("docs/kept/part.bin: is tracked and is not text", (("track", "docs/kept/AGENTS.md"), ("track", "docs/kept/part.bin"))),
        (None, (("track", "util_resources/readme/part.bin"),)),
        ("is tracked under build/", (("track", "build/part.toml"),)),
        ("does not ignore build/", (write(".gitignore", "dist/\n"),)),
        ("scripts/design_harness.py: missing", (("delete", HARNESS),)),
        ("does not name design_harness", (write("tests/conftest.py", 'pytest_plugins = ["another"]\n'),)),
        ("does not name design_harness", (write("tests/conftest.py", 'other_plugins = ["design_harness"]\n'),)),
        (None, (write("tests/conftest.py", 'import sys\n\nsys.dont_write_bytecode = True\npytest_plugins = ["design_harness"]\n'),)),
        ("does not name design_harness", (("delete", "tests/conftest.py"),)),
        ("pythonpath does not hold scripts", (write("pyproject.toml", '[tool.pytest.ini_options]\npythonpath = ["src"]\n'),)),
    ]


def ledger_plants() -> list[tuple[str | None, tuple[Step, ...]]]:
    """The plants against the measures ledger and the tools ledger."""
    later = '\n[[accepted]]\nmeasure = "length_mm"\nvalue = 4.5\non = "2026-02-03"\nreason = "The part was lengthened."\n'
    return [
        ("measures.toml: missing", (("delete", MEASURES),)),
        ("entry 1 does not name a measure and a number", (swap(MEASURES, "value = 4.0\n", ""),)),
        ("entry 1 does not name a measure and a number", (write(MEASURES, 'accepted = ["words"]\n'),)),
        ("does not name a measure and a number", (swap(MEASURES, 'measure = "length_mm"\n', ""),)),
        ("does not name a measure and a number", (swap(MEASURES, "value = 4.0", 'value = "4.0"'),)),
        ("with no reason", (swap(MEASURES, 'reason = "First measured."\n', ""),)),
        ("does not say the day", (swap(MEASURES, 'on = "2026-01-02"', 'on = "the second"'),)),
        ("before the entry above it", (write(MEASURES, ACCEPTED + later.replace("2026-02-03", "2025-12-31")),)),
        ("holds no accepted value for", (swap(MEASURES, 'measure = "length_mm"', 'measure = "width_mm"'),)),
        ("outside the limits", (write(MEASURES, ACCEPTED + later.replace("4.5", "9.0")),)),
        ("outside the limits", (swap(BRIEF, "at_most = 5.0", "at_least = 4.5\nat_most = 5.0"),)),
        ("an entry main already holds was changed", (swap(MEASURES, "value = 4.0", "value = 4.1"),)),
        ("an entry main already holds was changed", (write(MEASURES, later.lstrip("\n")),)),
        (None, (write(MEASURES, ACCEPTED + later),)),
        ("tools.toml: missing", (("delete", TOOLS),)),
        ("tool 1 has no name", (swap(TOOLS, 'name = "ruler"\n', ""),)),
        ("does not say what it does", (swap(TOOLS, 'does = "Measures the part."\n', ""),)),
        ("written with no version", (swap(TOOLS, 'version = "1.0"\n', ""),)),
        ("a tool is a program or a library", (swap(TOOLS, 'kind = "library"', 'kind = "service"'),)),
        ("no distribution", (swap(TOOLS, 'distribution = "ruler"\n', ""),)),
        ("does not write down", (swap(TOOLS, 'name = "ruler"', 'name = "caliper"'),)),
        ("does not write down", (write(TOOLS, 'tool = ["words"]\n' + RELEASE_TABLE),)),
        ("no requirement's test runs it", (write(TOOLS, RULER + "\n" + GAUGE + RELEASE_TABLE),)),
        ("is written twice", (write(TOOLS, RULER + "\n" + RULER + RELEASE_TABLE),)),
        (None, (write(TOOLS, RULER + "\n" + GAUGE + RELEASE_TABLE), swap(BRIEF, 'tools = ["ruler"]', 'tools = ["ruler", "gauge"]'))),
        ("no command to find it by", (write(TOOLS, RULER + "\n" + GAUGE.replace('commands = ["gauge"]\n', "") + RELEASE_TABLE), swap(BRIEF, 'tools = ["ruler"]', 'tools = ["ruler", "gauge"]'))),
        *(("no command to find it by", (write(TOOLS, RULER + "\n" + GAUGE.replace('commands = ["gauge"]', f"commands = {commands}") + RELEASE_TABLE), swap(BRIEF, 'tools = ["ruler"]', 'tools = ["ruler", "gauge"]'))) for commands in ('"gauge"', "[]", '[""]')),
        ("does not list under version_arguments", (write(TOOLS, RULER + "\n" + GAUGE.replace('version_arguments = ["--version"]\n', "") + RELEASE_TABLE), swap(BRIEF, 'tools = ["ruler"]', 'tools = ["ruler", "gauge"]'))),
        ("does not list under version_arguments", (write(TOOLS, RULER + "\n" + GAUGE.replace('version_arguments = ["--version"]', "version_arguments = [1]") + RELEASE_TABLE), swap(BRIEF, 'tools = ["ruler"]', 'tools = ["ruler", "gauge"]'))),
        ("has no version_pattern", (write(TOOLS, RULER + "\n" + GAUGE.replace('version_pattern = "gauge (\\\\d+)"\n', "") + RELEASE_TABLE), swap(BRIEF, 'tools = ["ruler"]', 'tools = ["ruler", "gauge"]'))),
        ("does not compile", (write(TOOLS, RULER + "\n" + GAUGE.replace("gauge (\\\\d+)", "gauge (") + RELEASE_TABLE), swap(BRIEF, 'tools = ["ruler"]', 'tools = ["ruler", "gauge"]'))),
        ("gives no checks command", (swap(TOOLS, 'checks = ["python", "check.py", "{report}"]\n', ""),)),
        ("gives no checks command", (swap(TOOLS, '"check.py", "{report}"]', '"check.py"]'),)),
        ("gives no checks command", (swap(TOOLS, 'checks = ["python", "check.py", "{report}"]', 'checks = "python check.py {report}"'),)),
        ("gives no checks command", (swap(TOOLS, '"check.py", "{report}"]', '5, "{report}"]'),)),
        ("gives no package command", (swap(TOOLS, '"package.py", "{destination}"]', '"package.py"]'),)),
        ("gives no package command", (swap(TOOLS, RELEASE_TABLE, ""),)),
    ]


def record_plants() -> list[tuple[str | None, tuple[Step, ...]]]:
    """The plants against a release record, and against the design tools of an aligned project."""
    aligned = (write("docs/UPSTREAM.md", UPSTREAM), ("commit", "Align the project"))
    edited = swap(HARNESS, "# The harness.", "# The harness, edited.")
    read = (ALIGNMENT.replace("`", ""), ALIGNMENT.rstrip("."), "Aligned to Planted at `0123456`.", f"Aligned to Planted at `{'0123456789' * 4}`.")
    unread = ("Aligned to Planted at `012345`.", f"It was {ALIGNMENT}", f"{ALIGNMENT} And more.", "Aligned to  at `0123456789ab`.")
    return [
        ("has no line that reads Approved by", (swap(RECORD, "Approved by: A Person\n", ""),)),
        ("has no line that reads Approved by", (swap(RECORD, "Approved by: A Person", "Approved by: <name>"),)),
        ("has no line that reads Approved by", (swap(RECORD, "Approved by: A Person", "Approved by: "),)),
        *(("has no line that reads Approved by", (swap(RECORD, "Approved by: A Person", f"Approved by: {name}"),)) for name in ("<A Person", ">A Person", "[A Person", "]A Person", "{A Person", "}A Person", "A<Person", "A>Person", "A[Person", "A]Person", "A{Person", "A}Person")),
        (None, (swap(RECORD, "Approved by: A Person", "Approved by: A"),)),
        *((f"has no line that reads {name}", (swap(RECORD, f"{name}: ", f" {name}: "),)) for name in ("Date", "Commit", "Package", "Approved by")),
        ("has no line that reads Date", (swap(RECORD, "Date: 2026-01-02", "Date: 2026-01-02 or so"),)),
        ("has no line that reads Commit", (swap(RECORD, "\nPackage: ", " or so\nPackage: "),)),
        ("has no line that reads Package", (swap(RECORD, "\nApproved by: ", " or so\nApproved by: "),)),
        ("which this history does not hold", (("recommit", RECORD),)),
        ("has no line that reads Commit", (swap(RECORD, "Commit: ", "Commit: main "),)),
        ("has no line that reads Package", (swap(RECORD, f"Package: {PACKAGE}", f"Package: {PACKAGE[:-2]}"),)),
        ("has no line that reads Date", (swap(RECORD, "Date: 2026-01-02\n", ""),)),
        ("another day in its name", (swap(RECORD, "Date: 2026-01-02", "Date: 2026-01-03"),)),
        *((f"has no section headed {section}", (swap(RECORD, section, section.replace("## ", "### ")),)) for section in HEADINGS),
        ("differs from what it was at this project's commit", (*aligned, edited)),
        ("differs from what it was at this project's commit", (*aligned, swap("scripts/audit_design.py", "import ast\n", "import ast  # edited\n"))),
        ("differs from what it was at this project's commit", (*aligned, swap("scripts/cut_release.py", "# The release tool.", "# The release tool, edited."))),
        *(("differs from what it was at this project's commit", (write("docs/UPSTREAM.md", UPSTREAM.replace(ALIGNMENT, line)), ("commit", "Align the project"), edited)) for line in read),
        *((None, (write("docs/UPSTREAM.md", UPSTREAM.replace(ALIGNMENT, line)), ("commit", "Align the project"), edited)) for line in unread),
        (None, (edited, ("commit", "A change before the alignment"), *aligned)),
        (None, (write("docs/UPSTREAM.md", UPSTREAM + f"### 2026-01-03 A repair carried\n\nIt changes {HARNESS}.\n"), ("commit", "Align the project"), edited)),
        (None, aligned),
        (None, (edited,)),
    ]


def scratch_git(project: Path, *args: str) -> str:
    """One git call in the scratch project, which must succeed."""
    # The arguments are this script's own constants, run in a repository the selftest made.
    done = subprocess.run(["git", *args], cwd=project, capture_output=True, text=True, encoding="utf-8", errors="replace", check=False)  # noqa: S603, S607
    if done.returncode != 0:
        raise RuntimeError(f"git {' '.join(args)} failed in the scratch project: {done.stderr.strip()}")
    return done.stdout.strip()


def scratch_project(project: Path) -> str:
    """Build the legal project in a repository of its own, a release record in its second commit, and give the commit it stands at."""
    for path, text in {**LEGAL, "scripts/audit_design.py": Path(__file__).read_text(encoding="utf-8", errors="replace")}.items():
        (project / path).parent.mkdir(parents=True, exist_ok=True)
        (project / path).write_text(text, encoding="utf-8", newline="\n")
    scratch_git(project, "init", "-q", "-b", "main")
    for key, value in (("user.email", "selftest@example.invalid"), ("user.name", "Selftest"), ("core.autocrlf", "false"), ("commit.gpgsign", "false")):
        scratch_git(project, "config", key, value)
    scratch_git(project, "add", "-A")
    scratch_git(project, "commit", "-q", "-m", "The project")
    record = f"# The first article\n\nDate: 2026-01-02\nCommit: {scratch_git(project, 'rev-parse', 'HEAD')}\nPackage: {PACKAGE}\nApproved by: A Person\n\n" + "".join(f"{section}\n\nSaid.\n\n" for section in HEADINGS)
    (project / RECORD).parent.mkdir(parents=True)
    (project / RECORD).write_text(record.rstrip("\n") + "\n", encoding="utf-8", newline="\n")
    scratch_git(project, "add", "-A")
    scratch_git(project, "commit", "-q", "-m", "A release")
    return scratch_git(project, "rev-parse", "HEAD")


def take(project: Path, step: Step) -> None:
    """Carry out one step of a plant in the scratch project."""
    kind, path = step[0], project / step[1]
    if kind == "swap":
        text = path.read_text(encoding="utf-8", errors="replace")
        if step[2] not in text:
            raise RuntimeError(f"a plant looks for {step[2]!r} in {step[1]}, which does not hold it")
        path.write_text(text.replace(step[2], step[3]), encoding="utf-8", newline="\n")
    elif kind == "write":
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(step[2], encoding="utf-8", newline="\n")
    elif kind == "delete":
        path.unlink()
    elif kind == "track":
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes({".toml": b"length_mm = 4.0\n", ".latin": b"\xff\xfe, which is no UTF-8\n"}.get(path.suffix, b"\x00\x01\x02 not text"))
        scratch_git(project, "add", "-f", step[1])
    elif kind == "untrack":
        scratch_git(project, "rm", "-q", "--cached", step[1])
    elif kind == "rename":
        scratch_git(project, "branch", "-m", "main", step[1])
    elif kind == "recommit":
        # The record now names a commit no history holds, a well-formed name that points at nothing.
        path.write_text(re.sub(r"^Commit: [0-9a-f]{40}$", "Commit: " + "0123456789" * 4, path.read_text(encoding="utf-8", errors="replace"), flags=re.MULTILINE), encoding="utf-8", newline="\n")
    else:
        scratch_git(project, "add", "-A")
        scratch_git(project, "commit", "-q", "-m", step[1])


def prove(project: Path, legal: str, needle: str | None, steps: tuple[Step, ...]) -> int:
    """Plant one defect, or one legal shape that looks like a defect, and say whether the audit judged it rightly, then take it back."""
    try:
        for step in steps:
            take(project, step)
        problems = audit(project)
    finally:
        scratch_git(project, "reset", "-q", "--hard", legal)
        scratch_git(project, "clean", "-fdqx")
    said = " then ".join(" ".join(step[:2]) for step in steps)
    if needle is None and problems:
        print(f"WRONG: a legal project ({said}) raised {problems[:2]}")
        return 1
    if needle is not None and not any(needle in problem for problem in problems):
        print(f"WRONG: the plant ({said}) did not raise {needle!r}; it raised {problems[:2]}")
        return 1
    return 0


def prove_unrun(project: Path, legal: str) -> int:
    """Each check the tree gives nothing to run is named as not run, and none is named where the tree gives it something."""
    cases: list[tuple[tuple[Step, ...], tuple[str, ...], tuple[str, ...]]] = [
        ((), ("check_freeze did not run",), ("check_releases did not run", "knows no branch named main")),
        ((("delete", RECORD),), ("check_releases did not run", "check_freeze did not run"), ("knows no branch named main",)),
        ((write("docs/UPSTREAM.md", UPSTREAM),), (), ("check_freeze did not run", "check_releases did not run")),
        ((("rename", "trunk"),), ("knows no branch named main",), ("check_releases did not run",)),
    ]
    failures = 0
    for steps, named, unnamed in cases:
        try:
            for step in steps:
                take(project, step)
            said = "\n".join(unrun_checks(project))
        finally:
            if steps and steps[0][0] == "rename":
                scratch_git(project, "branch", "-m", "trunk", "main")
            scratch_git(project, "reset", "-q", "--hard", legal)
            scratch_git(project, "clean", "-fdqx")
        if any(words not in said for words in named) or any(words in said for words in unnamed):
            print(f"WRONG: after {steps or 'nothing'}, the checks named as not run were {said!r}")
            failures += 1
    return failures


def prove_remote_base(project: Path, legal: str) -> int:
    """Where the checkout holds no branch named main and knows the remote's, the measures ledger is held to that one."""
    scratch_git(project, "branch", "-m", "main", "trunk")
    scratch_git(project, "update-ref", "refs/remotes/origin/main", legal)
    try:
        take(project, swap(MEASURES, "value = 4.0", "value = 4.1"))
        problems = audit(project)
    finally:
        scratch_git(project, "update-ref", "-d", "refs/remotes/origin/main")
        scratch_git(project, "branch", "-m", "trunk", "main")
        scratch_git(project, "reset", "-q", "--hard", legal)
        scratch_git(project, "clean", "-fdqx")
    if any("an entry main already holds was changed" in problem for problem in problems):
        return 0
    print(f"WRONG: with no branch named main and the remote's main known, a changed entry of the measures ledger raised {problems[:2]}")
    return 1


def prove_red_exit() -> int:
    """A copy of this audit over a folder that holds nothing else names what the folder lacks and ends with a failing status, which is all a workflow reads of a run."""
    with tempfile.TemporaryDirectory(prefix="design-audit-", ignore_cleanup_errors=True) as scratch:
        home = Path(scratch) / "scripts" / Path(__file__).name
        home.parent.mkdir()
        home.write_bytes(Path(__file__).read_bytes())
        # The interpreter is this one and the script is this file's own copy.
        done = subprocess.run([sys.executable, str(home)], cwd=scratch, capture_output=True, text=True, encoding="utf-8", errors="replace", check=False)  # noqa: S603
    if done.returncode == 1 and "Traceback" not in done.stderr and "brief.toml: missing" in done.stdout and "check_releases did not run" in done.stdout and "problem(s). The design's ledgers disagree with the six rules." in done.stdout:
        return 0
    print(f"WRONG: over a folder that holds nothing but the audit, the run ended with status {done.returncode} and said {(done.stderr or done.stdout).strip()[-160:]!r}")
    return 1


def selftest() -> int:
    """Prove each rule fires against a planted defect in a project of the selftest's own making, stays silent on the legal project and on each legal shape that looks like a defect, holds the measures ledger to the remote's main where the checkout has no main of its own, and ends a run that finds something with a failing status."""
    plants: list[tuple[str | None, tuple[Step, ...]]] = [(None, ()), *brief_plants(), *tree_plants(), *ledger_plants(), *record_plants()]
    with tempfile.TemporaryDirectory(prefix="design-audit-", ignore_cleanup_errors=True) as scratch:
        project = Path(scratch) / "project"
        project.mkdir()
        legal = scratch_project(project)
        failures = sum(prove(project, legal, needle, steps) for needle, steps in plants) + prove_unrun(project, legal) + prove_remote_base(project, legal) + prove_red_exit()
    if failures:
        print(f"{failures} rule(s) do not work")
        return 1
    print(f"The design audit judged {len(plants)} plants rightly: {ALL_FIRE}.")
    return 0


def speak_utf8() -> None:
    """Make what this run prints UTF-8 whatever the machine's own encoding, so a line that quotes the tree is never one the console cannot carry."""
    for stream in (sys.stdout, sys.stderr):
        if isinstance(stream, io.TextIOWrapper):
            stream.reconfigure(encoding="utf-8", errors="backslashreplace")


def main() -> int:
    """Audit the project this file lives in and report each disagreement with the six rules, or prove the checks."""
    speak_utf8()
    if "--selftest" in sys.argv:
        return selftest()
    problems, unrun = audit(ROOT), unrun_checks(ROOT)
    if unrun:
        print(f"{len(unrun)} check(s) did not run on this tree, each named with what it needs:")
        for item in unrun:
            print(f"  {item}")
    for problem in problems:
        print(problem)
    if problems:
        print(f"\n{len(problems)} problem(s). The design's ledgers disagree with the six rules.")
        return 1
    print("The design's ledgers agree with the six rules, as far as a tree decides them; what a run decides is the harness's.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
