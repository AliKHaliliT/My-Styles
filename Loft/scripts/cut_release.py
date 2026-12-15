"""Cut the maker's package from a commit, and write the record a named person signs it off with.

A release is two steps, so that what a person approves is what was built. The first, cut, runs
the design's checks as the tools ledger's release table gives them and stops unless every
requirement held on the design as drawn and was refused on its planted break, with every tool
at the version written. It then runs the project's package command into a destination outside
the repository and writes a manifest beside the files, which names the commit, every file with
its digest, the tools with their versions and what each requirement measured. The manifest
carries no clock, so the same commit cut twice with the same tools is the same package, and
the digest of the manifest names the package.

The second, sign, reads the destination again, refuses a package that is not the one its
manifest describes, and writes the release record under docs/releases with the commit, the
package's digest and the name of the person who approved it. The name is that person's to
give. This tool never commits, never pushes and never sends the package anywhere.

    python scripts/cut_release.py cut <destination>
    python scripts/cut_release.py sign <destination> --name <short-kebab-name> --approved-by "<name>"

Run with --selftest to see a release cut and signed in a project of the tool's own making,
and every refusal raised.
"""

import argparse
import hashlib
import importlib.util
import io
import json
import re
import subprocess
import sys
import tempfile
import tomllib
from datetime import date
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent

MANIFEST = "MANIFEST.md"
RELEASES = "docs/releases"
# A record's filename stays within this many characters, the cap the rulebook sets for every record.
NAME_CAP = 72
KEBAB = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
PERSON = re.compile(r"^[^\s<>\[\]{}][^<>\[\]{}\n]*$")
FILE_ROW = re.compile(r"^\| `([^`]+)` \| (\d+) \| ([0-9a-f]{64}) \|$", re.MULTILINE)
CUT_FROM = re.compile(r"^Cut from commit ([0-9a-f]{40}) of (\d{4}-\d{2}-\d{2})\.$", re.MULTILINE)
HELD, REFUSED = "held", "refused"
ALL_FIRE = "every refusal is raised"


class Refusal(Exception):
    """A release the tool will not cut or sign, with the reason."""


def git(root: Path, *args: str) -> str:
    """One git call in the project; empty when git says no."""
    # The arguments are this script's own constants and git is the tool the family runs on.
    done = subprocess.run(["git", *args], cwd=root, capture_output=True, text=True, encoding="utf-8", errors="replace", check=False)  # noqa: S603, S607
    return done.stdout if done.returncode == 0 else ""


def digest(data: bytes) -> str:
    """The SHA-256 of some bytes, in hex."""
    return hashlib.sha256(data).hexdigest()


def release_commands(root: Path) -> dict[str, list[str]]:
    """The two commands the tools ledger's release table gives, the checks and the package."""
    ledger = root / "tools.toml"
    table = tomllib.loads(ledger.read_text(encoding="utf-8", errors="replace")).get("release", {}) if ledger.is_file() else {}
    commands = {key: table.get(key) for key in ("checks", "package")}
    for key, command in commands.items():
        if not isinstance(command, list) or not command or not all(isinstance(part, str) for part in command):
            raise Refusal(f"tools.toml gives no {key} command under its release table, so there is nothing to run")
    return {key: [str(part) for part in command] for key, command in commands.items() if isinstance(command, list)}


def run(root: Path, command: list[str], slots: dict[str, str]) -> int:
    """One command of the release table, python standing for this interpreter and each slot filled, its output left on the console."""
    filled = [sys.executable if position == 0 and part == "python" else slots.get(part, part) for position, part in enumerate(command)]
    # The command is the one the project's own tools ledger gives, run in the project.
    return subprocess.run(filled, cwd=root, check=False).returncode  # noqa: S603


def clean_destination(root: Path, destination: Path) -> None:
    """Refuse a destination inside the repository, or one that already holds something."""
    top = git(root, "rev-parse", "--show-toplevel").strip()
    if destination.resolve().is_relative_to(Path(top).resolve()):
        raise Refusal(f"the destination {destination} is inside the repository; what is built is never tracked, so a package is cut into a folder outside it")
    if destination.exists() and (not destination.is_dir() or any(destination.iterdir())):
        raise Refusal(f"the destination {destination} already holds something; a package is cut into a folder that holds nothing yet")


def checked(root: Path, command: list[str], scratch: Path) -> dict[str, Any]:
    """Run the design's checks and give their report, or refuse where one did not run, did not hold or was not refused on its break."""
    target = scratch / "report.json"
    status = run(root, command, {"{report}": str(target)})
    if status != 0 or not target.is_file():
        raise Refusal(f"the design's checks exited with status {status}; a package is cut only from a commit whose every check ran and held")
    report: dict[str, Any] = json.loads(target.read_text(encoding="utf-8", errors="replace"))
    requirements = report.get("requirements", [])
    failed = [f"{entry.get('id')} is {entry.get('drawn')} as drawn and {entry.get('broken')} on its break" for entry in requirements if entry.get("drawn") != HELD or entry.get("broken") != REFUSED]
    if failed or not requirements:
        raise Refusal("not every requirement held as drawn and was refused on its planted break: " + ("; ".join(failed) or "the report names no requirement"))
    strays = [f"{tool.get('name')} {tool.get('found')} where {tool.get('written')} is written" for tool in report.get("tools", []) if tool.get("found") != tool.get("written")]
    if strays:
        raise Refusal("a tool is not the version the tools ledger writes: " + "; ".join(strays))
    return report


def limits(entry: dict[str, Any]) -> str:
    """The limits of one requirement as a reader says them."""
    low, high = entry.get("at_least"), entry.get("at_most")
    if low is not None and high is not None:
        return f"{low!r} to {high!r}"
    return f"at least {low!r}" if low is not None else f"at most {high!r}"


def manifest(commit: str, day: str, files: dict[str, bytes], report: dict[str, Any]) -> str:
    """The manifest of a package: the commit, every file with its size and digest, the tools and what each requirement measured."""
    rows = [f"| `{name}` | {len(data)} | {digest(data)} |" for name, data in sorted(files.items())]
    tools = [f"| {tool['name']} | {tool['found']} |" for tool in report.get("tools", [])]
    measured = [
        f"| {entry['id']} | {entry['states']} | {entry['value']!r} {entry['unit']} | {limits(entry)} | {entry['does_not_show']} |"
        for entry in report["requirements"]
    ]
    return "\n".join((
        "# Manifest",
        "",
        f"Cut from commit {commit} of {day}.",
        "",
        "Every requirement of the brief held on the design as drawn and was refused on its planted break, with every tool at the version written below.",
        "",
        "## Files",
        "",
        "| File | Bytes | SHA-256 |",
        "| --- | --- | --- |",
        *rows,
        "",
        "## Tools",
        "",
        "| Tool | Version |",
        "| --- | --- |",
        *tools,
        "",
        "## What the checks showed",
        "",
        "| Requirement | It states | Measured | Limits | What a pass does not show |",
        "| --- | --- | --- | --- | --- |",
        *measured,
        "",
    ))


def package_files(destination: Path) -> dict[str, bytes]:
    """Every file of a package but its manifest, by its path inside the destination."""
    return {path.relative_to(destination).as_posix(): path.read_bytes() for path in sorted(destination.rglob("*")) if path.is_file() and path.name != MANIFEST}


def cut(root: Path, destination: Path) -> str:
    """Cut the maker's package from the last commit into the destination and give the digest that names it."""
    if git(root, "status", "--porcelain", "--", ".").strip():
        raise Refusal("the tree holds uncommitted changes; a package answers to one commit, so commit or put the changes away first")
    commit = git(root, "rev-parse", "HEAD").strip()
    if not commit:
        raise Refusal("this project has no commit, in a repository or out of one, and a package is cut from a commit")
    clean_destination(root, destination)
    commands = release_commands(root)
    with tempfile.TemporaryDirectory(prefix="release-") as scratch:
        report = checked(root, commands["checks"], Path(scratch))
    status = run(root, commands["package"], {"{destination}": str(destination)})
    files = package_files(destination) if destination.is_dir() else {}
    if status != 0 or not files:
        raise Refusal(f"the package command exited with status {status} and wrote {len(files)} file(s); a package holds at least one file")
    if git(root, "status", "--porcelain", "--", ".").strip():
        raise Refusal("cutting the package changed the tree; what is built is written into the destination and nowhere else")
    text = manifest(commit, git(root, "show", "-s", "--format=%cs", commit).strip(), files, report)
    (destination / MANIFEST).write_text(text, encoding="utf-8", newline="\n")
    return digest(text.encode("utf-8"))


def read_package(root: Path, destination: Path) -> tuple[str, str, str]:
    """The commit, the manifest's text and the digest of a cut package, or a refusal where it is not the package its manifest describes."""
    listing = destination / MANIFEST
    if not listing.is_file():
        raise Refusal(f"{destination} holds no {MANIFEST}; a package is signed after it is cut")
    data = listing.read_bytes()
    text = data.decode("utf-8", errors="replace")
    cut_from = CUT_FROM.search(text)
    if cut_from is None or git(root, "cat-file", "-t", cut_from.group(1)).strip() != "commit":
        raise Refusal("the manifest names no commit this history holds; a package is signed in the project it was cut from")
    listed = {name: (int(size), said) for name, size, said in FILE_ROW.findall(text)}
    found = {name: (len(data), digest(data)) for name, data in package_files(destination).items()}
    if listed != found:
        changed = sorted(name for name in listed.keys() | found.keys() if listed.get(name) != found.get(name))
        raise Refusal(f"the package is not the one its manifest describes ({', '.join(changed)} differ); cut it again, since what is signed is what was built")
    return cut_from.group(1), text, digest(data)


def record(day: str, title: str, commit: str, package: str, approver: str, sent: str, text: str) -> str:
    """The release record: the four lines a release is held to, then what was sent, what the checks showed and what they do not show."""
    files = [f"- `{name}`, {size} bytes" for name, size, _ in FILE_ROW.findall(text)]
    showed = text.partition("## What the checks showed\n\n")[2].strip().split("\n")
    rows = [[cell.strip() for cell in row.strip("|").split("|")] for row in showed[2:] if row.startswith("|")]
    return "\n".join((
        f"# {title}",
        "",
        f"Date: {day}",
        f"Commit: {commit}",
        f"Package: {package}",
        f"Approved by: {approver}",
        "",
        "## What was sent",
        "",
        sent,
        "",
        *files,
        "",
        "## What the checks showed",
        "",
        "Every requirement of the brief held on the design as drawn and was refused on its planted break, with every tool at the version the tools ledger writes.",
        "",
        "| Requirement | Measured | Limits |",
        "| --- | --- | --- |",
        *(f"| {row[0]} | {row[2]} | {row[3]} |" for row in rows if len(row) == 5),
        "",
        "## What they do not show",
        "",
        *(f"- {row[0]}. {row[4]}" for row in rows if len(row) == 5),
        "",
    ))


def sign(root: Path, destination: Path, name: str, approver: str, sent: str, today: date) -> Path:
    """Write the record of a cut package, signed off by the person named, and give the record's path."""
    if not KEBAB.match(name):
        raise Refusal(f"the name {name!r} is not short kebab case, lowercase words joined by hyphens, which is how a record is named")
    if not PERSON.match(approver.strip()) or not approver.strip():
        raise Refusal("no person is named as approving; a release is signed off by a named person, whose name follows --approved-by")
    commit, text, package = read_package(root, destination)
    target = root / RELEASES / f"{today.isoformat()}-{name}.md"
    if len(target.name) > NAME_CAP:
        raise Refusal(f"the record's filename would run to {len(target.name)} characters, past the cap of {NAME_CAP}; shorten the name")
    if target.exists():
        raise Refusal(f"{target.relative_to(root).as_posix()} already exists; a record is written once and never rewritten")
    title = name.replace("-", " ").capitalize()
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(record(today.isoformat(), title, commit, package, approver.strip(), sent, text), encoding="utf-8", newline="\n")
    return target


CHECK_STUB = "import json, sys; open(sys.argv[1], 'w', encoding='utf-8').write(json.dumps(REPORT))"
PACKAGE_STUB = "import pathlib, sys; folder = pathlib.Path(sys.argv[1]); folder.mkdir(parents=True, exist_ok=True); (folder / 'part.txt').write_text('a part', encoding='utf-8')"
STUB_REPORT: dict[str, Any] = {
    "requirements": [{"id": "R1", "states": "The part is at most 5 mm long.", "measure": "length_mm", "unit": "mm", "at_least": None, "at_most": 5.0, "value": 4.0, "drawn": HELD, "broken": REFUSED, "does_not_show": "That the built part is that long."}],
    "tools": [{"name": "ruler", "written": "1.0", "found": "1.0"}],
}


def scratch_git(project: Path, *args: str) -> str:
    """One git call in the scratch project, which must succeed."""
    # The arguments are this script's own constants, run in a repository the selftest made.
    done = subprocess.run(["git", *args], cwd=project, capture_output=True, text=True, encoding="utf-8", errors="replace", check=False)  # noqa: S603, S607
    if done.returncode != 0:
        raise RuntimeError(f"git {' '.join(args)} failed in the scratch project: {done.stderr.strip()}")
    return done.stdout.strip()


def scratch_project(project: Path, report: dict[str, Any], check: str = CHECK_STUB, package: str = PACKAGE_STUB) -> None:
    """Build and commit a project whose release table runs two stubs, a check that writes the given report and a package of one file."""
    project.mkdir()
    table = {"checks": ["python", "-c", check.replace("REPORT", repr(report)), "{report}"], "package": ["python", "-c", package, "{destination}"]}
    (project / "tools.toml").write_text("[release]\n" + "".join(f"{key} = {json.dumps(command)}\n" for key, command in table.items()), encoding="utf-8", newline="\n")
    scratch_git(project, "init", "-q", "-b", "main")
    for key, value in (("user.email", "selftest@example.invalid"), ("user.name", "Selftest"), ("core.autocrlf", "false"), ("commit.gpgsign", "false")):
        scratch_git(project, "config", key, value)
    scratch_git(project, "add", "-A")
    scratch_git(project, "commit", "-q", "-m", "The project")


def refused(needle: str, action: Any, *args: Any) -> int:
    """Whether an action is refused with the words expected, counted as a failure where it is not."""
    try:
        action(*args)
    except Refusal as refusal:
        if needle in str(refusal):
            return 0
        print(f"WRONG: a refusal expected to say {needle!r} said {str(refusal)!r}")
        return 1
    print(f"WRONG: nothing refused where a refusal was expected to say {needle!r}")
    return 1


def with_requirement(**changes: Any) -> dict[str, Any]:
    """The stub report with its one requirement changed."""
    return {**STUB_REPORT, "requirements": [{**STUB_REPORT["requirements"][0], **changes}]}


def prove_cut(scratch: Path) -> int:
    """A legal cut is the same package twice, and every refusal of a cut is raised."""
    project = scratch / "legal"
    scratch_project(project, STUB_REPORT)
    failures = 0
    first, again = cut(project, scratch / "first"), cut(project, scratch / "again")
    if first != again or not (scratch / "first" / MANIFEST).is_file():
        print("WRONG: one commit cut twice gave two packages, or a cut wrote no manifest")
        failures += 1
    failures += refused("already holds something", cut, project, scratch / "first")
    failures += refused("inside the repository", cut, project, project / "out")
    (project / "stray.txt").write_text("uncommitted", encoding="utf-8")
    failures += refused("uncommitted changes", cut, project, scratch / "dirty")
    cases = (
        ("unheld", with_requirement(drawn="not held"), CHECK_STUB, PACKAGE_STUB, "R1 is not held as drawn"),
        ("unrun", with_requirement(drawn="not run", broken="not run"), CHECK_STUB, PACKAGE_STUB, "R1 is not run as drawn"),
        ("unbroken", with_requirement(broken="not refused"), CHECK_STUB, PACKAGE_STUB, "not refused on its break"),
        ("empty", {**STUB_REPORT, "requirements": []}, CHECK_STUB, PACKAGE_STUB, "the report names no requirement"),
        ("stray", {**STUB_REPORT, "tools": [{"name": "ruler", "written": "1.0", "found": "2.0"}]}, CHECK_STUB, PACKAGE_STUB, "ruler 2.0 where 1.0 is written"),
        ("failing", STUB_REPORT, CHECK_STUB + "; sys.exit(1)", PACKAGE_STUB, "the design's checks exited with status 1"),
        ("silent", STUB_REPORT, "pass", PACKAGE_STUB, "the design's checks exited with status 0"),
        ("hollow", STUB_REPORT, CHECK_STUB, "pass", "wrote 0 file(s)"),
        ("littering", STUB_REPORT, CHECK_STUB, PACKAGE_STUB + "; pathlib.Path('built.txt').write_text('left behind', encoding='utf-8')", "cutting the package changed the tree"),
    )
    for name, report, check, package, needle in cases:
        scratch_project(scratch / name, report, check, package)
        failures += refused(needle, cut, scratch / name, scratch / f"{name}-out")
    # A project whose tools ledger gives one command and not the other, or none, has nothing to cut with.
    for name, kept in (("uncheck", "package"), ("unpackage", "checks"), ("tableless", "")):
        scratch_project(scratch / name, STUB_REPORT)
        ledger = scratch / name / "tools.toml"
        ledger.write_text("[release]\n" + "".join(line + "\n" for line in ledger.read_text(encoding="utf-8", errors="replace").split("\n") if line.startswith(kept) and kept), encoding="utf-8", newline="\n")
        scratch_git(scratch / name, "commit", "-q", "-a", "-m", "A ledger with a command gone")
        failures += refused(f"gives no {'checks' if kept != 'checks' else 'package'} command", cut, scratch / name, scratch / f"{name}-out")
    # A folder that is no repository, and a repository with no commit in it, each hold no commit to cut from.
    (scratch / "bare").mkdir()
    failures += refused("has no commit", cut, scratch / "bare", scratch / "bare-out")
    scratch_git(scratch / "bare", "init", "-q", "-b", "main")
    return failures + refused("has no commit", cut, scratch / "bare", scratch / "bare-out")


def prove_sign(scratch: Path) -> int:
    """A legal signing writes a record the design audit accepts, and every refusal of a signing is raised."""
    project, destination, today = scratch / "signed", scratch / "signed-out", date(2026, 1, 2)
    scratch_project(project, STUB_REPORT)
    package = cut(project, destination)
    failures = refused("not short kebab case", sign, project, destination, "First Article", "A Person", "Sent.", today)
    for unnamed in ("", "   ", "<name>"):
        failures += refused("no person is named", sign, project, destination, "first-article", unnamed, "Sent.", today)
    failures += refused("past the cap", sign, project, destination, "a-name-" + "that-runs-on-" * 6 + "end", "A Person", "Sent.", today)
    failures += refused("holds no MANIFEST.md", sign, project, scratch / "absent", "first-article", "A Person", "Sent.", today)
    written = sign(project, destination, "first-article", "A Person", "Sent.", today)
    text = written.read_text(encoding="utf-8", errors="replace")
    spec = importlib.util.spec_from_file_location("audit_design", Path(__file__).with_name("audit_design.py"))
    if spec is None or spec.loader is None:
        raise RuntimeError("the design audit is not beside the release tool, so the record cannot be read back by it")
    audit = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(audit)
    problems: list[str] = []
    audit.check_releases(problems, project)
    if problems or f"Package: {package}" not in text or "Approved by: A Person" not in text or "- R1. That the built part is that long." not in text:
        print(f"WRONG: a legal signing wrote a record the design audit refuses or that lacks its lines: {problems[:2]}")
        failures += 1
    failures += refused("already exists", sign, project, destination, "first-article", "A Person", "Sent.", today)
    (destination / "part.txt").write_text("another part", encoding="utf-8")
    failures += refused("part.txt differ", sign, project, destination, "second-article", "A Person", "Sent.", today)
    (destination / "part.txt").write_text("a part", encoding="utf-8")
    (destination / "extra.txt").write_text("slipped in", encoding="utf-8")
    failures += refused("extra.txt differ", sign, project, destination, "second-article", "A Person", "Sent.", today)
    (destination / "extra.txt").unlink()
    (destination / "part.txt").unlink()
    failures += refused("part.txt differ", sign, project, destination, "second-article", "A Person", "Sent.", today)
    # The package put back as it was cut, and signed in a project whose history never held its commit. That
    # project's ledger differs by one value, so its commit is another one whatever second it was made in.
    (destination / "part.txt").write_text("a part", encoding="utf-8")
    other = scratch / "elsewhere"
    scratch_project(other, with_requirement(value=3.0))
    return failures + refused("names no commit this history holds", sign, other, destination, "first-article", "A Person", "Sent.", today)


def selftest() -> int:
    """Cut and sign a release in projects of the tool's own making, and see every refusal raised."""
    with tempfile.TemporaryDirectory(prefix="release-selftest-", ignore_cleanup_errors=True) as scratch:
        failures = prove_cut(Path(scratch)) + prove_sign(Path(scratch))
    if failures:
        print(f"{failures} refusal(s) do not work")
        return 1
    print(f"A release was cut twice to one package and signed, and {ALL_FIRE}.")
    return 0


def speak_utf8() -> None:
    """Make what this run prints UTF-8 whatever the machine's own encoding, so a line that quotes the tree is never one the console cannot carry."""
    for stream in (sys.stdout, sys.stderr):
        if isinstance(stream, io.TextIOWrapper):
            stream.reconfigure(encoding="utf-8", errors="backslashreplace")


def build_parser() -> argparse.ArgumentParser:
    """The command line of the release tool, its two steps and the proof."""
    parser = argparse.ArgumentParser(description="Cut the maker's package from the last commit, then write the record a named person signs it off with.")
    parser.add_argument("--selftest", action="store_true", help="cut and sign a release in a project of the tool's own making, and raise every refusal")
    steps = parser.add_subparsers(dest="step")
    cutting = steps.add_parser("cut", help="run the design's checks and cut the package into a destination outside the repository")
    cutting.add_argument("destination", type=Path)
    signing = steps.add_parser("sign", help="write the release record of a cut package, signed off by a named person")
    signing.add_argument("destination", type=Path)
    signing.add_argument("--name", required=True, help="the record's short kebab-case name")
    signing.add_argument("--approved-by", required=True, help="the name of the person who approved the release, given by that person")
    signing.add_argument("--sent", default="The package the release tool cut from the commit above, as its manifest lists it.", help="one sentence on what was sent and to whom")
    return parser


def main() -> int:
    """Cut a package, sign one, or prove the tool."""
    speak_utf8()
    arguments = build_parser().parse_args()
    if arguments.selftest:
        return selftest()
    try:
        if arguments.step == "cut":
            print(f"Cut into {arguments.destination} from commit {git(ROOT, 'rev-parse', 'HEAD').strip()[:12]}; the package is {cut(ROOT, arguments.destination)}.")
            print("A person reads the package and its manifest, and the release is theirs to approve. Sign it with the sign step, naming them.")
        elif arguments.step == "sign":
            written = sign(ROOT, arguments.destination, arguments.name, arguments.approved_by, arguments.sent, date.today())
            print(f"Wrote {written.relative_to(ROOT).as_posix()}. Register its folder in the guide's index where it is the first, and commit it on its own.")
        else:
            build_parser().print_help()
            return 2
    except Refusal as refusal:
        print(f"REFUSED: {refusal}")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
