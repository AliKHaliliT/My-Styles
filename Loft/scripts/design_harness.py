"""Hold the design's checks to the brief while they run.

A design check lives under tests/design and measures one number. This plugin binds the test to
the requirement that names it in brief.toml and then does what no test may do for itself. It
judges the number against the requirement's limits. It runs the test a second time on a copy of
the design that carries the requirement's planted break, and passes that run only when the limit
refuses the number, because a test that cannot fail proves nothing. It compares the number with
the value last accepted in measures.toml and stops a change until it is accepted with a reason.
It finds the tools the requirement names in tools.toml and reports the check as not run where
one is missing or is another version than the one written, never as a pass.

The suite's root conftest names this file as a plugin. Run with --every-tool where a check that
did not run must fail, with --accept "<reason>" to accept the values a run measured, and with
--design-report <file> to write what every requirement measured. The audit beside this file
holds the shapes this one relies on, so a finding about a file's shape is read there.

Run as a command with --selftest, the harness proves itself: it builds a project of its own
making whose checks each go wrong in one way, and requires every one to come to what its rule says.
"""

import importlib.metadata
import io
import json
import math
import os
import re
import shutil
import subprocess
import sys
import tempfile
import tomllib
from collections.abc import Generator
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path
from typing import Any

import pytest

DESIGN_FOLDER = "design"
ACCEPTING = 'pytest tests/design --accept "<reason>"'
# What a design check's run on the drawn design and on the broken one can come to.
HELD, NOT_HELD, NOT_RUN, REFUSED, NOT_REFUSED = "held", "not held", "not run", "refused", "not refused"


class OutsideLimits(AssertionError):
    """A measured number lies outside the limits its requirement states."""


class NotAccepted(AssertionError):
    """A measured number has no accepted value, or has moved from the one accepted."""


@dataclass(frozen=True)
class Requirement:
    """One requirement of the brief, as far as a run of its test needs it."""

    ident: str
    states: str
    measure: str
    unit: str
    at_least: float | None
    at_most: float | None
    repeats_within: float
    test: str
    tools: tuple[str, ...]
    does_not_show: str
    broken: dict[str, str]


@dataclass
class Run:
    """What one test session knows, the three ledgers as read and what the checks have come to so far."""

    root: Path
    requirements: dict[str, Requirement]
    accepted: dict[str, float]
    tools: dict[str, dict[str, Any]]
    every_tool: bool
    accept_reason: str | None
    found: dict[str, str | None] = field(default_factory=dict)
    values: dict[str, float] = field(default_factory=dict)
    drawn: dict[str, str] = field(default_factory=dict)
    broken: dict[str, str] = field(default_factory=dict)
    to_accept: dict[str, float] = field(default_factory=dict)
    not_run: dict[str, str] = field(default_factory=dict)
    said: list[str] = field(default_factory=list)


RUN = pytest.StashKey[Run]()


def read_table(path: Path) -> dict[str, Any]:
    """A ledger as TOML parsed it, an absent one as an empty table, and one that does not parse as a usage error that names the audit."""
    if not path.is_file():
        return {}
    try:
        return tomllib.loads(path.read_text(encoding="utf-8", errors="replace"))
    except tomllib.TOMLDecodeError as error:
        raise pytest.UsageError(f"{path.name} does not parse ({error}); the design audit names what is wrong with it") from error


def number(value: object) -> float | None:
    """A TOML number as a float, and anything else, a truth value included, as nothing."""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    return float(value)


def read_requirement(entry: dict[str, Any]) -> Requirement:
    """One entry of the brief as a requirement, each field read leniently, since the audit is what holds its shape."""
    broken = entry.get("broken")
    return Requirement(
        ident=str(entry.get("id", "")),
        states=str(entry.get("states", "")),
        measure=str(entry.get("measure", "")),
        unit=str(entry.get("unit", "")),
        at_least=number(entry.get("at_least")),
        at_most=number(entry.get("at_most")),
        repeats_within=number(entry.get("repeats_within")) or 0.0,
        test=str(entry.get("test", "")),
        tools=tuple(str(tool) for tool in entry.get("tools", []) if isinstance(tool, str)),
        does_not_show=str(entry.get("does_not_show", "")),
        broken={key: str(value) for key, value in broken.items()} if isinstance(broken, dict) else {},
    )


def read_run(root: Path, every_tool: bool, accept_reason: str | None) -> Run:
    """The three ledgers of the project at the root, read for one session."""
    entries = [entry for entry in read_table(root / "brief.toml").get("requirement", []) if isinstance(entry, dict)]
    requirements = {requirement.test: requirement for requirement in map(read_requirement, entries)}
    accepted: dict[str, float] = {}
    for entry in read_table(root / "measures.toml").get("accepted", []):
        value = number(entry.get("value")) if isinstance(entry, dict) else None
        if value is not None:
            # The file is a ledger read from its top, so a later entry for a measure replaces an earlier one.
            accepted[str(entry.get("measure", ""))] = value
    tools = {str(tool.get("name", "")): tool for tool in read_table(root / "tools.toml").get("tool", []) if isinstance(tool, dict)}
    return Run(root=root, requirements=requirements, accepted=accepted, tools=tools, every_tool=every_tool, accept_reason=accept_reason)


def version_found(tool: dict[str, Any]) -> str | None:
    """The version of a tool as this machine has it, an empty one where it will not say, and nothing where it is not installed."""
    if tool.get("kind") == "library":
        try:
            return importlib.metadata.version(str(tool.get("distribution", "")))
        except importlib.metadata.PackageNotFoundError:
            return None
    for command in tool.get("commands", []):
        program = shutil.which(str(command))
        if program is None:
            continue
        arguments = [str(argument) for argument in tool.get("version_arguments", [])]
        try:
            # The program is the one the tools ledger names, asked for nothing but its version.
            done = subprocess.run([program, *arguments], capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=30, check=False)  # noqa: S603
        except (OSError, subprocess.TimeoutExpired):
            return ""
        said = re.search(str(tool.get("version_pattern", "")), done.stdout + done.stderr)
        if said is None:
            return ""
        return said.group(1) if said.groups() else said.group(0)
    return None


def unusable(run: Run, name: str) -> str | None:
    """Why a tool cannot stand behind a check on this machine, or nothing where it is the tool the ledger writes."""
    tool = run.tools.get(name)
    if tool is None:
        return f"{name} is not in tools.toml"
    if name not in run.found:
        run.found[name] = version_found(tool)
    found, written = run.found[name], str(tool.get("version", ""))
    if found is None:
        return f"{name} is not installed"
    if found != written:
        return f"{name} {found or 'of no stated version'} is installed where tools.toml writes {written}"
    return None


def plant(folder: Path, requirement: Requirement) -> None:
    """Break the copy of the design at the one place the requirement names, or fail where that place is not exactly one."""
    file, find, put = (requirement.broken.get(key, "") for key in ("file", "find", "put"))
    target = folder / Path(file).relative_to(DESIGN_FOLDER) if file.startswith(f"{DESIGN_FOLDER}/") else None
    if target is None or not target.is_file():
        pytest.fail(f"{requirement.ident}: its planted break names {file or 'no file'}, and a break is planted in a file of the design", pytrace=False)
    text = target.read_text(encoding="utf-8", errors="replace")
    if not find or text.count(find) != 1 or find == put:
        pytest.fail(
            f"{requirement.ident}: its planted break is to replace a text that stands {text.count(find) if find else 0} time(s) in {file};"
            " a break is planted at exactly one place and changes it, so a design that has moved takes its break along",
            pytrace=False,
        )
    target.write_text(text.replace(find, put), encoding="utf-8", newline="\n")


class Held:
    """What a design check hands its one measured number to."""

    def __init__(self, run: Run, requirement: Requirement, state: str) -> None:
        """Bind one run of one test to its requirement and to the design it runs on, drawn or broken."""
        self.run = run
        self.requirement = requirement
        self.state = state
        self.measured = False

    def measure(self, value: float) -> None:
        """Judge the number against the requirement's limits, then against the value accepted for it."""
        requirement = self.requirement
        if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
            raise TypeError(f"{requirement.ident}: a design check measures one finite number, and this one handed over {value!r}")
        if self.measured:
            raise AssertionError(f"{requirement.ident}: its test measured twice, and a requirement is one number")
        self.measured = True
        said = f"{requirement.ident}: {requirement.measure} measured {float(value)!r} {requirement.unit}"
        if requirement.at_least is not None and value < requirement.at_least:
            raise OutsideLimits(f"{said}, below its limit of {requirement.at_least!r}")
        if requirement.at_most is not None and value > requirement.at_most:
            raise OutsideLimits(f"{said}, above its limit of {requirement.at_most!r}")
        if self.state == "drawn":
            self.run.values[requirement.ident] = float(value)
            self.settle(float(value), said)

    def settle(self, value: float, said: str) -> None:
        """Hold a number measured on the drawn design to the value accepted for it, or queue it where the run accepts."""
        requirement, run = self.requirement, self.run
        accepted = run.accepted.get(requirement.measure)
        if accepted is not None and abs(value - accepted) <= requirement.repeats_within:
            return
        if run.accept_reason is not None:
            run.to_accept[requirement.measure] = value
        elif accepted is None:
            raise NotAccepted(f"{said} and has no accepted value; a measured number is accepted with a reason: {ACCEPTING}")
        else:
            raise NotAccepted(
                f"{said} where measures.toml accepts {accepted!r}, a move of more than {requirement.repeats_within!r};"
                f" a change is stopped until it is accepted with a reason: {ACCEPTING}"
            )


def pytest_addoption(parser: pytest.Parser) -> None:
    """Add the three options a design run takes."""
    group = parser.getgroup("design", "the design's checks")
    group.addoption("--every-tool", action="store_true", help="fail a design check whose tool is missing or is another version, where it would report not run")
    group.addoption("--accept", metavar="REASON", default=None, help="accept every value this run measures that is new or has moved, with this reason")
    group.addoption("--design-report", metavar="FILE", default=None, help="write what every requirement measured to this file, as JSON")


def pytest_configure(config: pytest.Config) -> None:
    """Read the ledgers once for the session."""
    reason = config.getoption("--accept")
    if reason is not None and (not reason.strip() or "\n" in reason):
        raise pytest.UsageError("--accept takes the reason as one line of words; a value is accepted with a reason")
    config.stash[RUN] = read_run(config.rootpath, bool(config.getoption("--every-tool")), reason)


def pytest_generate_tests(metafunc: pytest.Metafunc) -> None:
    """Run every design check twice, on the design as drawn and on the design with its planted break."""
    if "held" in metafunc.fixturenames:
        metafunc.parametrize("design_state", ("drawn", "broken"), indirect=True)


@pytest.fixture
def design_state(request: pytest.FixtureRequest) -> str:
    """Which design this run of a check is on, the drawn one or the broken one; the drawn one for a test that is no design check, which the binding then refuses by name."""
    return str(getattr(request, "param", "drawn"))


def bound(request: pytest.FixtureRequest) -> Requirement:
    """The requirement that names the test now running, or a failure where none does."""
    run = request.config.stash[RUN]
    name = f"{request.path.relative_to(run.root).as_posix()}::{request.function.__name__}"
    requirement = run.requirements.get(name)
    if requirement is None:
        pytest.fail(f"{name}: no requirement in brief.toml names this test, and a design check holds exactly one", pytrace=False)
    return requirement


@pytest.fixture
def held(request: pytest.FixtureRequest, design_state: str) -> Held:
    """What a design check hands its number to, after the tools its requirement names were found."""
    run, requirement = request.config.stash[RUN], bound(request)
    reasons = [reason for reason in (unusable(run, tool) for tool in requirement.tools) if reason is not None]
    if reasons:
        run.not_run[requirement.ident] = "; ".join(reasons)
        if run.every_tool:
            pytest.fail(f"{requirement.ident} was not run, and every tool was demanded: {run.not_run[requirement.ident]}", pytrace=False)
        pytest.skip(f"not run: {run.not_run[requirement.ident]}")
    return Held(run, requirement, design_state)


@pytest.fixture
def design_folder(request: pytest.FixtureRequest, design_state: str, tmp_path: Path) -> Path:
    """The folder a design check reads the design from, the project's own or a copy with the planted break."""
    run, requirement = request.config.stash[RUN], bound(request)
    drawn = run.root / DESIGN_FOLDER
    if design_state == "drawn":
        return drawn
    broken = tmp_path / DESIGN_FOLDER
    shutil.copytree(drawn, broken)
    plant(broken, requirement)
    return broken


@pytest.hookimpl(wrapper=True)
def pytest_pyfunc_call(pyfuncitem: pytest.Function) -> Generator[None, object, object]:
    """Turn the verdict of a run on the broken design around, and fail a check that never measured."""
    check = pyfuncitem.funcargs.get("held")
    if not isinstance(check, Held):
        return (yield)
    ident, run = check.requirement.ident, check.run
    marks = run.drawn if check.state == "drawn" else run.broken
    marks[ident] = NOT_HELD if check.state == "drawn" else NOT_REFUSED
    try:
        result = yield
    except OutsideLimits:
        if check.state == "drawn":
            raise
        marks[ident] = REFUSED
        return True
    except Exception as error:
        if check.state == "drawn":
            raise
        raise AssertionError(
            f"{ident}: on the broken design its test failed before a limit judged the number ({type(error).__name__}: {error});"
            " a planted break leaves the design measurable, so the failure it shows is the limit's"
        ) from error
    if not check.measured:
        raise AssertionError(f"{ident}: its test never measured; a design check hands one number to held.measure")
    if check.state == "broken":
        raise AssertionError(f"{ident}: its test passed on the broken design the brief plants; a test that cannot fail proves nothing")
    marks[ident] = HELD
    return result


def toml_string(text: str) -> str:
    """A line of words as a TOML basic string."""
    return '"' + text.replace("\\", "\\\\").replace('"', '\\"') + '"'


def accept(run: Run) -> list[str]:
    """Append every queued value to the ledger of accepted measures, and say what was appended."""
    if run.accept_reason is None or not run.to_accept:
        return []
    ledger = run.root / "measures.toml"
    text = ledger.read_text(encoding="utf-8", errors="replace") if ledger.is_file() else ""
    today, lines = date.today().isoformat(), []
    for measure, value in sorted(run.to_accept.items()):
        text += f"{'\n' if text else ''}[[accepted]]\nmeasure = {toml_string(measure)}\nvalue = {value!r}\non = {toml_string(today)}\nreason = {toml_string(run.accept_reason)}\n"
        lines.append(f"accepted {measure} = {value!r}")
    ledger.write_text(text, encoding="utf-8", newline="\n")
    return lines


def report(run: Run) -> dict[str, Any]:
    """What every requirement came to in this session, and the tools as written and as found."""
    requirements = [
        {
            "id": requirement.ident,
            "states": requirement.states,
            "measure": requirement.measure,
            "unit": requirement.unit,
            "at_least": requirement.at_least,
            "at_most": requirement.at_most,
            "value": run.values.get(requirement.ident),
            "drawn": run.drawn.get(requirement.ident, NOT_RUN),
            "broken": run.broken.get(requirement.ident, NOT_RUN),
            "does_not_show": requirement.does_not_show,
        }
        for requirement in run.requirements.values()
    ]
    tools = [{"name": name, "written": str(tool.get("version", "")), "found": run.found.get(name)} for name, tool in sorted(run.tools.items())]
    return {"requirements": requirements, "tools": tools}


def pytest_sessionfinish(session: pytest.Session) -> None:
    """Accept what the session was asked to accept, and write the report it was asked for."""
    run = session.config.stash[RUN]
    run.said = [f"{ident} not run: {reason}" for ident, reason in sorted(run.not_run.items())] + accept(run)
    target = session.config.getoption("--design-report")
    if target is not None:
        Path(target).write_text(json.dumps(report(run), indent=2) + "\n", encoding="utf-8", newline="\n")


def pytest_terminal_summary(terminalreporter: pytest.TerminalReporter) -> None:
    """Say which design checks were not run and which values the run accepted."""
    said = terminalreporter.config.stash[RUN].said
    if said:
        terminalreporter.section("the design's checks")
        for line in said:
            terminalreporter.write_line(line)


# What follows proves the harness. It builds a project of its own making whose checks each go wrong in
# one way, runs the suite on it as a project would, and reads back what every check came to.
ALL_FIRE = "every rule fires"
CASE_FILE = "tests/design/test_part.py"
READ = "import tomllib\n\n\ndef length(folder):\n    return tomllib.loads((folder / 'part.toml').read_text(encoding='utf-8'))['length_mm']\n\n\n"
# A case of the scratch project: its name, the body of its test, the fields of its requirement that differ
# from a good one, and what its run on the drawn design and on the broken one must come to, each an outcome
# and the words its line must hold.
Case = tuple[str, str, dict[str, str], tuple[str, str], tuple[str, str]]
CASES: tuple[Case, ...] = (
    ("good", "held.measure(length(design_folder))", {}, ("PASSED", ""), ("PASSED", "")),
    ("repeats", "held.measure(length(design_folder) + 0.0005)", {}, ("PASSED", ""), ("PASSED", "")),
    ("outside", "held.measure(length(design_folder) + 3.0)", {}, ("FAILED", "above its limit of 5.0"), ("PASSED", "")),
    ("below", "held.measure(length(design_folder))", {"at_least": "4.5"}, ("FAILED", "below its limit of 4.5"), ("PASSED", "")),
    ("cannot_fail", "held.measure(4.0)", {}, ("PASSED", ""), ("FAILED", "passed on the broken design")),
    ("never_measures", "assert length(design_folder) > 0", {}, ("FAILED", "never measured"), ("FAILED", "never measured")),
    ("measures_twice", "held.measure(4.0)\n    held.measure(4.0)", {}, ("FAILED", "measured twice"), ("FAILED", "failed before a limit judged")),
    ("breaks_first", "assert length(design_folder) < 5.0, 'the design is unbuildable'\n    held.measure(4.0)", {}, ("PASSED", ""), ("FAILED", "failed before a limit judged")),
    ("not_a_number", "held.measure('four')", {}, ("FAILED", "one finite number"), ("FAILED", "failed before a limit judged")),
    ("moved", "held.measure(length(design_folder) + 0.5)", {}, ("FAILED", "a move of more than 0.001"), ("PASSED", "")),
    ("unaccepted", "held.measure(length(design_folder))", {"measure": '"unaccepted_mm"'}, ("FAILED", "has no accepted value"), ("PASSED", "")),
    ("stale_break", "held.measure(length(design_folder))", {"broken": '{ file = "design/part.toml", find = "length_mm = 7.0", put = "length_mm = 9.0" }'}, ("PASSED", ""), ("ERROR", "stands 0 time(s)")),
    ("idle_break", "held.measure(length(design_folder))", {"broken": '{ file = "design/part.toml", find = "length_mm = 4.0", put = "length_mm = 4.0" }'}, ("PASSED", ""), ("ERROR", "a break is planted at exactly one place and changes it")),
    ("stray_break", "held.measure(length(design_folder))", {"broken": '{ file = "brief.toml", find = "x", put = "y" }'}, ("PASSED", ""), ("ERROR", "a break is planted in a file of the design")),
    ("absent_tool", "held.measure(length(design_folder))", {"tools": '["absent"]'}, ("SKIPPED", "not run: absent is not installed"), ("SKIPPED", "not run: absent is not installed")),
    ("unwritten_tool", "held.measure(length(design_folder))", {"tools": '["unwritten"]'}, ("SKIPPED", "not run: unwritten is not in tools.toml"), ("SKIPPED", "not run: unwritten is not in tools.toml")),
    ("other_version", "held.measure(length(design_folder))", {"tools": '["stale"]'}, ("SKIPPED", "is installed where tools.toml writes 0.0"), ("SKIPPED", "is installed where tools.toml writes 0.0")),
    ("mute_program", "held.measure(length(design_folder))", {"tools": '["mute"]'}, ("SKIPPED", "mute of no stated version is installed"), ("SKIPPED", "mute of no stated version is installed")),
    ("program", "held.measure(length(design_folder))", {"tools": '["interpreter", "present"]'}, ("PASSED", ""), ("PASSED", "")),
)
UNNAMED = "def test_unnamed(design_folder, held):\n    held.measure(4.0)\n\n\ndef test_borrows_the_folder(design_folder):\n    assert design_folder.is_dir()\n"


def scratch_files(harness: str, interpreter: str) -> dict[str, str]:
    """The files of the scratch project, one requirement and one test for each case, and a test no requirement names."""
    brief, tests = [], [READ]
    for name, body, changes, _, _ in CASES:
        fields = {
            "id": f'"{name}"', "states": '"The part is at most 5 mm long."', "measure": f'"{name}_mm"', "unit": '"mm"', "at_most": "5.0", "repeats_within": "0.001",
            "test": f'"{CASE_FILE}::test_{name}"', "tools": "[]", "does_not_show": '"That the built part is that long."',
            "broken": '{ file = "design/part.toml", find = "length_mm = 4.0", put = "length_mm = 9.0" }', **changes,
        }
        brief.append("[[requirement]]\n" + "".join(f"{key} = {value}\n" for key, value in fields.items()))
        tests.append(f"def test_{name}(design_folder, held):\n    {body}\n\n\n")
    accepted = "".join(f'[[accepted]]\nmeasure = "{name}_mm"\nvalue = 4.0\non = "2026-01-02"\nreason = "First measured."\n\n' for name, *_ in CASES if name != "unaccepted")
    tools = (
        '[[tool]]\nname = "absent"\nkind = "library"\ndistribution = "a-distribution-nobody-installed"\nversion = "1.0"\n\n'
        '[[tool]]\nname = "stale"\nkind = "library"\ndistribution = "pytest"\nversion = "0.0"\n\n'
        f'[[tool]]\nname = "present"\nkind = "library"\ndistribution = "pytest"\nversion = "{importlib.metadata.version("pytest")}"\n\n'
        f'[[tool]]\nname = "interpreter"\nkind = "program"\ncommands = ["a-command-nobody-installed", {json.dumps(interpreter)}]\nversion_arguments = ["--version"]\nversion_pattern = "Python (\\\\d+)\\\\."\nversion = "3"\n\n'
        f'[[tool]]\nname = "mute"\nkind = "program"\ncommands = [{json.dumps(interpreter)}]\nversion_arguments = ["--version"]\nversion_pattern = "no such words"\nversion = "3"\n'
    )
    return {
        "brief.toml": "\n".join(brief),
        "measures.toml": accepted,
        "tools.toml": tools,
        "design/part.toml": "length_mm = 4.0\n",
        "tests/conftest.py": 'pytest_plugins = ["design_harness"]\n',
        CASE_FILE: "".join(tests) + UNNAMED,
        "scripts/design_harness.py": harness,
        "pyproject.toml": '[tool.pytest.ini_options]\npythonpath = ["scripts"]\n',
    }


def suite(project: Path, *options: str) -> dict[str, list[str]]:
    """Run the scratch project's suite as a project would and give the lines of its short summary, by the outcome each opens with."""
    # The interpreter is this one, and the arguments are this script's own constants.
    done = subprocess.run(  # noqa: S603
        [sys.executable, "-m", "pytest", "-q", "-rA", "-p", "no:cacheprovider", "-p", "no:randomly", *options],
        cwd=project, capture_output=True, text=True, encoding="utf-8", errors="replace", check=False, env={**os.environ, "COLUMNS": "2000", "PYTHONDONTWRITEBYTECODE": "1"},
    )
    lines: dict[str, list[str]] = {"PASSED": [], "FAILED": [], "ERROR": [], "SKIPPED": [], "ALL": done.stdout.split("\n")}
    for line in done.stdout.split("\n"):
        outcome = line.split(" ", 1)[0]
        if outcome in lines:
            lines[outcome].append(line)
    return lines


def came_to(lines: dict[str, list[str]], name: str, state: str, expected: tuple[str, str]) -> bool:
    """Whether one run of one case came to the outcome expected with the words expected, a skip being read by its reason, since a skip's line names no test."""
    outcome, words = expected
    if outcome == "SKIPPED":
        return any(words in line for line in lines["SKIPPED"])
    return any(f"::test_{name}[{state}]" in line and words in line for line in lines[outcome])


def prove_outcomes(project: Path) -> int:
    """Every case comes to what its rule says on the drawn design and on the broken one, and a test no requirement names is refused."""
    lines, failures = suite(project), 0
    for name, _, _, drawn, broken in CASES:
        for state, expected in (("drawn", drawn), ("broken", broken)):
            if not came_to(lines, name, state, expected):
                print(f"WRONG: the case {name} on the {state} design did not come to {expected}")
                failures += 1
    if not any("::test_unnamed[" in line and "no requirement in brief.toml names this test" in line for line in lines["ERROR"]):
        print("WRONG: a test no requirement names was not refused")
        failures += 1
    # A test that asks for the design's folder and hands no number over is no design check, and is refused by the same words.
    if not any("::test_borrows_the_folder " in line and "no requirement in brief.toml names this test" in line for line in lines["ERROR"]):
        print("WRONG: a test that borrows the design's folder with no requirement was not refused by name")
        failures += 1
    return failures


def prove_every_tool(project: Path) -> int:
    """Where every tool is demanded, a check that would report not run fails, and one whose tools are all found still passes."""
    lines, failures = suite(project, "--every-tool"), 0
    for name in ("absent_tool", "unwritten_tool", "other_version", "mute_program"):
        if not any(f"::test_{name}[drawn]" in line and "was not run, and every tool was demanded" in line for line in lines["ERROR"]):
            print(f"WRONG: with every tool demanded, the case {name} did not fail as not run")
            failures += 1
    if lines["SKIPPED"] or not came_to(lines, "program", "drawn", ("PASSED", "")):
        print("WRONG: with every tool demanded, a check was still skipped, or one whose tools are found did not pass")
        failures += 1
    return failures


def prove_report(project: Path) -> int:
    """The report says what every requirement came to, a value where one was measured and the tools as written and as found."""
    target = project / "report.json"
    suite(project, "--design-report", str(target))
    said = {entry["id"]: entry for entry in json.loads(target.read_text(encoding="utf-8", errors="replace"))["requirements"]}
    tools = {tool["name"]: tool for tool in json.loads(target.read_text(encoding="utf-8", errors="replace"))["tools"]}
    target.unlink()
    expected = {
        "good": (HELD, REFUSED, 4.0), "outside": (NOT_HELD, REFUSED, None), "cannot_fail": (HELD, NOT_REFUSED, 4.0), "absent_tool": (NOT_RUN, NOT_RUN, None),
        "moved": (NOT_HELD, REFUSED, 4.5), "breaks_first": (HELD, NOT_REFUSED, 4.0), "stale_break": (HELD, NOT_RUN, 4.0),
    }
    wrong = [name for name, (drawn, broken, value) in expected.items() if (said[name]["drawn"], said[name]["broken"], said[name]["value"]) != (drawn, broken, value)]
    if wrong or tools["absent"]["found"] is not None or tools["stale"]["written"] != "0.0" or tools["present"]["found"] != tools["present"]["written"]:
        print(f"WRONG: the report misstates what these cases came to, or a tool as found: {wrong}")
        return 1
    return 0


def prove_accepting(project: Path) -> int:
    """A run that accepts appends the values that are new or moved with its reason, leaves the ledger above them as it was, and the next run holds them."""
    ledger = project / "measures.toml"
    before = ledger.read_text(encoding="utf-8", errors="replace")
    lines = suite(project, "--accept", 'The part was measured again, "twice".')
    after = ledger.read_text(encoding="utf-8", errors="replace")
    added = after[len(before):]
    failures = 0
    if not after.startswith(before) or added.count("[[accepted]]") != 2 or 'measure = "moved_mm"\nvalue = 4.5\n' not in added or 'measure = "unaccepted_mm"\nvalue = 4.0\n' not in added:
        print(f"WRONG: an accepting run did not append exactly the moved value and the new one: {added!r}")
        failures += 1
    if 'reason = "The part was measured again, \\"twice\\"."' not in added or "accepted moved_mm = 4.5" not in "\n".join(lines["ALL"]):
        print("WRONG: an accepting run did not write its reason as a string, or did not say what it accepted")
        failures += 1
    again = suite(project)
    if not came_to(again, "moved", "drawn", ("PASSED", "")) or not came_to(again, "unaccepted", "drawn", ("PASSED", "")) or not came_to(again, "outside", "drawn", ("FAILED", "above its limit")):
        print("WRONG: after an accepting run, an accepted value was not held, or a value outside its limits was accepted")
        failures += 1
    for unsaid in ("", "   "):
        refused = subprocess.run([sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", "--accept", unsaid], cwd=project, capture_output=True, text=True, encoding="utf-8", errors="replace", check=False)  # noqa: S603
        if "a value is accepted with a reason" not in refused.stderr + refused.stdout:
            print("WRONG: an accepting run with no reason was not refused")
            failures += 1
    return failures


def prove_unparsed(project: Path) -> int:
    """A ledger that does not parse stops the run before any check, with words that name the audit."""
    failures = 0
    for name in ("brief.toml", "measures.toml", "tools.toml"):
        ledger = project / name
        kept = ledger.read_text(encoding="utf-8", errors="replace")
        ledger.write_text("[[unclosed\n", encoding="utf-8", newline="\n")
        stopped = subprocess.run([sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider"], cwd=project, capture_output=True, text=True, encoding="utf-8", errors="replace", check=False)  # noqa: S603
        ledger.write_text(kept, encoding="utf-8", newline="\n")
        if stopped.returncode == 0 or f"{name} does not parse" not in stopped.stderr + stopped.stdout:
            print(f"WRONG: a {name} that does not parse did not stop the run with words that say so")
            failures += 1
    return failures


def selftest() -> int:
    """Prove each rule of the harness on a project of the selftest's own making."""
    with tempfile.TemporaryDirectory(prefix="design-harness-", ignore_cleanup_errors=True) as scratch:
        project = Path(scratch) / "project"
        for path, text in scratch_files(Path(__file__).read_text(encoding="utf-8", errors="replace"), sys.executable).items():
            (project / path).parent.mkdir(parents=True, exist_ok=True)
            (project / path).write_text(text, encoding="utf-8", newline="\n")
        failures = prove_outcomes(project) + prove_every_tool(project) + prove_report(project) + prove_accepting(project) + prove_unparsed(project)
    if failures:
        print(f"{failures} rule(s) do not work")
        return 1
    print(f"The design harness held {len(CASES)} cases to their rules on the drawn design and the broken one: {ALL_FIRE}.")
    return 0


def speak_utf8() -> None:
    """Make what this run prints UTF-8 whatever the machine's own encoding, so a line that quotes the tree is never one the console cannot carry."""
    for stream in (sys.stdout, sys.stderr):
        if isinstance(stream, io.TextIOWrapper):
            stream.reconfigure(encoding="utf-8", errors="backslashreplace")


def main() -> int:
    """Prove the harness, which is all this file does when it is run as a command, since a suite loads it as a plugin."""
    speak_utf8()
    if "--selftest" in sys.argv:
        return selftest()
    print("The design harness is a plugin the suite loads; run it as a command only with --selftest, which proves it.")
    return 2


if __name__ == "__main__":
    sys.exit(main())
