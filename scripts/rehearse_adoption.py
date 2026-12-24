"""Build a child from each template, shaped the way adoption shapes it, and run the child's gate.

A check proven only in the template is proven where its preconditions are absent: the template
carries no inherited folder, no upstream file, its own records from 0001, files written with bare
line feeds, and no commit older than the rule under test. A project built from it has the opposite
of every one of those, so this script builds one per seat in a temporary repository and requires
its docs audit to pass, its selftest where it has one to report every rule firing, and its tree to
be unchanged afterwards. It then builds a project kept inside another, a client child in a folder
of a server child, and requires the same of each gate where it lives, the server's at the root and
the client's in its folder, because an audit that reads a project kept inside its own holds that
project to a law it never adopted. It builds the host's child a second time as an inquiry stands
before its first conjecture, questions alone, with no claim folder and no edition folder, checked
out with bare line feeds, because a document that names a folder a young project lacks fails
there and never in the template. The family workflow runs it on every change.
"""

import io
import shutil
import subprocess
import sys
import tempfile
from datetime import UTC, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
# Seat folder, audit command, selftest command or None, and the style's name for the child's prose.
SEATS: list[tuple[str, list[str], list[str] | None, str]] = [
    ("ArchtypeCore", [sys.executable, "scripts/audit_docs.py"], [sys.executable, "scripts/audit_docs.py", "--selftest"], "ArchetypeCore"),
    ("Keel", [sys.executable, "scripts/audit_docs.py"], [sys.executable, "scripts/audit_docs.py", "--selftest"], "Keel"),
    ("Helm", ["node", "scripts/audit-docs.mjs"], ["node", "scripts/audit-docs-selftest.mjs"], "Helm"),
    (
        "Quiver",
        [sys.executable, "scripts/audit_inquiry.py"],
        [sys.executable, "scripts/audit_inquiry.py", "--selftest"],
        "Quiver",
    ),
    ("Loft", [sys.executable, "scripts/audit_docs.py"], [sys.executable, "scripts/audit_docs.py", "--selftest"], "Loft"),
]
# What a seat's gate holds beside its docs audit: an audit the child must pass, or None where the tool is no audit,
# then the tool's selftest and the words that selftest closes with.
ALSO: dict[str, list[tuple[list[str] | None, list[str], str]]] = {
    "Loft": [
        ([sys.executable, "scripts/audit_design.py"], [sys.executable, "scripts/audit_design.py", "--selftest"], "every rule fires"),
        (None, [sys.executable, "scripts/cut_release.py", "--selftest"], "every refusal is raised"),
    ],
}
# What a copy of a seat leaves behind: nothing tracked lives in these.
UNTRACKED_CLUTTER = (".git", "node_modules", "__pycache__", ".hypothesis", "dist", ".mypy_cache", ".ruff_cache", ".pytest_cache")
LONG_TITLE = "a-record-whose-title-runs-well-past-the-cap-of-seventy-two-characters"
# A project kept inside another: the seat at the root, the seat kept inside it, and the folder that keeps it.
NESTED = ("ArchtypeCore", "Helm", "web")
# The seat whose child is built a second time, as an inquiry stands before its first conjecture.
FRESH = "Quiver"


def run(args: list[str], cwd: Path) -> subprocess.CompletedProcess[str]:
    """One command in one directory, its output kept for the report."""
    return subprocess.run(args, cwd=cwd, capture_output=True, text=True, encoding="utf-8", errors="replace", check=False, shell=False)


def git(cwd: Path, *args: str) -> str:
    """One git call in the child, which must succeed."""
    done = run(["git", *args], cwd)
    if done.returncode != 0:
        raise RuntimeError(f"git {' '.join(args)} failed in {cwd}: {done.stderr.strip()}")
    return done.stdout.strip()


def record_text(number: str, title: str, today: str) -> str:
    """A decision record of the family's shape."""
    return (
        f"# {number}. {title}\n\nStatus: Accepted\nDate: {today}\n\n"
        "## Context\n\nThe rehearsal needed a record of this project's own.\n\n"
        "## Decision\n\nIt has one.\n\n"
        "## Consequences\n\nThe checks that read the project's own records have something to read.\n"
    )


def write_superseded_pair(decisions: Path, number: int, today: str) -> None:
    """An own record superseded in the prescribed form, and the superseder linking it from the body.

    The templates' own first records are accepted, so their selftests never meet a first record whose
    only link sits on the Status line, the one line the link-repair clause leaves free. A project's
    first record is often superseded, so the child carries the case and the proof must land in a body.
    """
    old_name = f"{number:04d}-a-record-superseded-in-the-prescribed-form.md"
    new_name = f"{number + 1:04d}-a-record-that-supersedes-an-earlier-one.md"
    old_text = record_text(f"{number:04d}", "A record superseded in the prescribed form", today)
    (decisions / old_name).write_text(
        old_text.replace("Status: Accepted", f"Status: Superseded by [{number + 1:04d}]({new_name})"), encoding="utf-8"
    )
    new_text = record_text(f"{number + 1:04d}", "A record that supersedes an earlier one", today)
    (decisions / new_name).write_text(
        new_text.replace(
            "It has one.", f"It supersedes [{number:04d}, a record superseded in the prescribed form]({old_name})."
        ),
        encoding="utf-8",
    )


def shape_child(child: Path, style: str, pin: str, today: str) -> None:
    """Give the copy the shape adoption gives a project."""
    decisions = child / "docs/decisions"
    inherited = child / "docs/inherited"
    inherited.mkdir()
    numbers: list[int] = []
    for record in sorted(decisions.glob("*.md")):
        numbers.append(int(record.name[:4]))
        record.rename(inherited / record.name)
    # The project's own records continue after the inherited ones, the shape a project that kept
    # its numbers has, so no record numbered 0001 is the project's own.
    own = max(numbers) + 1
    own_record = decisions / f"{own:04d}-adopt-the-style-as-this-project-s-law.md"
    # The adoption's record names the commit the project aligned to, which the docs audit asks of every alignment.
    adoption = record_text(f"{own:04d}", f"Adopt the {style} style as this project's law", today).replace("It has one.", f"The project is aligned to {style} at {pin}.")
    own_record.write_text(adoption, encoding="utf-8")
    # A long-named record committed before the audit arrives; the cap must leave it alone.
    long_record = decisions / f"{own + 1:04d}-{LONG_TITLE}.md"
    long_record.write_text(record_text(f"{own + 1:04d}", "A record from before the cap arrived", today), encoding="utf-8")
    # A record over the em dash budget committed before the audit arrives; the count must leave it alone.
    dashed_record = decisions / f"{own + 2:04d}-a-record-from-before-the-budget-arrived.md"
    dashed_text = record_text(f"{own + 2:04d}", "A record from before the budget arrived", today)
    dashed_record.write_text(dashed_text.replace("It has one.", "It has one \u2014 with three dashes \u2014 from before the count \u2014 arrived."), encoding="utf-8")
    write_superseded_pair(decisions, own + 3, today)
    (child / "docs/UPSTREAM.md").write_text(
        "# Upstream\n\n"
        f"Aligned to {style} at `{pin}`.\n\n"
        "Every entry below is a lead, not a verdict; verify it against the template's own tree before adopting it.\n\n"
        "## Open\n\n"
        f"### {today} A rehearsed entry with every part in place\n\n"
        "Kind: improvement\n"
        f"Pin: {pin}\n\n"
        "**What it is.** An entry the rehearsal writes so the schema check has one to read.\n\n"
        "**How the work surfaced it.** Building this child.\n\n"
        "**Why it is believed better.** It exercises the shape a project's first entry takes.\n\n"
        "**Records checked.** None rules on it.\n",
        encoding="utf-8",
    )
    agents = child / "AGENTS.md"
    lines = agents.read_text(encoding="utf-8", errors="replace").split("\n")
    anchor = next(i for i, line in enumerate(lines) if line.startswith("| [docs/decisions/](docs/decisions/)"))
    lines[anchor + 1:anchor + 1] = [
        f"| [docs/inherited/](docs/inherited/) | {style}'s decision records, carried whole and byte-identical at the pin. Never edited here. |",
        "| [docs/UPSTREAM.md](docs/UPSTREAM.md) | What this project has for its style, each an entry until re-alignment resolves it. |",
    ]
    agents.write_text("\n".join(lines), encoding="utf-8")
    # The map, the README and a design's plan point at records that now live in the inherited folder.
    for rel in ("README.md", "docs/ARCHITECTURE.md", "docs/CHAIN.md"):
        doc = child / rel
        if not doc.exists():
            continue
        text = doc.read_text(encoding="utf-8", errors="replace")
        doc.write_text(text.replace("docs/decisions/0", "docs/inherited/0").replace("](decisions/0", "](inherited/0"), encoding="utf-8")
    state = child / "STATE.md"
    state.write_text(
        state.read_text(encoding="utf-8", errors="replace").replace("- Nothing deferred.", f"- A rehearsed deferral, verified today ({today})", 1),
        encoding="utf-8",
    )


def strip_demo_inquiry(child: Path, today: str) -> None:
    """Take the host's demo out, the way a project built from it does before writing its own inquiry.

    The demo's claims pin commits of the template's history, which a project does not have, and
    its arrow, manifest, and review pass are replaceable examples; a fresh inquiry starts with one
    conjecture, no arrow, and no pass, and its living documents stop pointing at the demo.
    """
    shutil.rmtree(child / "arrows")
    shutil.rmtree(child / "docs/arrows")
    shutil.rmtree(child / "docs/reviews")
    shutil.rmtree(child / "docs/screening", ignore_errors=True)
    shutil.rmtree(child / "util_resources/searches", ignore_errors=True)
    for claim in (child / "docs/claims").glob("*.md"):
        claim.unlink()
    (child / "docs/claims/0001-a-rehearsed-conjecture.md").write_text(
        f"# 0001. A rehearsed conjecture\n\nStatus: Conjecture\nDate: {today}\n\n"
        "## Claim\n\nThe rehearsal's first conjecture, which must convince nobody yet.\n\n"
        "## Evidence\n\nNone.\n\n## Threats\n\n- None named.\n",
        encoding="utf-8",
    )
    agents = child / "AGENTS.md"
    kept = [
        line for line in agents.read_text(encoding="utf-8", errors="replace").split("\n")
        if not line.startswith(("| [arrows/coinwise/README.md]", "| [docs/arrows/]", "| [docs/reviews/]", "| [docs/screening/]"))
    ]
    kept = [
        "- Work on an arrow: use that arrow's own commands, stated in its README." if line.startswith("- Work on an arrow:") else line
        for line in kept
    ]
    agents.write_text("\n".join(kept), encoding="utf-8")
    readme = child / "README.md"
    readme.write_text(readme.read_text(encoding="utf-8", errors="replace").replace("([coinwise](arrows/coinwise/))", "(the demo arrow)"), encoding="utf-8")
    (child / "docs/QUESTIONS.md").write_text(
        "# The Questions\n\n"
        "What a rehearsed inquiry is about, bounded to what this child can answer and answered when its one question is.\n\n"
        "## The questions\n\n"
        "### 1. What does a rehearsed inquiry ask?\n\n"
        "- Open. The first conjecture stands in [claim 0001, A rehearsed conjecture](claims/0001-a-rehearsed-conjecture.md), unbacked until an arrow exists.\n",
        encoding="utf-8",
    )
    architecture = child / "docs/ARCHITECTURE.md"
    lines = [
        line.replace("[coinwise](arrows/coinwise.md)", "coinwise")
        for line in architecture.read_text(encoding="utf-8", errors="replace").split("\n")
        if not line.startswith(("- A settled claim", "- A superseded claim", "- An arrow manifest", "- A review pass record"))
    ]
    architecture.write_text("\n".join(lines), encoding="utf-8")


def strip_first_conjecture(child: Path) -> None:
    """Take the one conjecture and the editions out as well, the way an inquiry stands before its first claim.

    Its question says Not yet conjectured, it has no claim folder and no edition folder, since git holds
    no empty one and it publishes nothing yet, and neither the guide's index nor the README names a
    claim folder the tree does not hold.
    """
    shutil.rmtree(child / "docs/claims")
    shutil.rmtree(child / "edition")
    (child / "docs/QUESTIONS.md").write_text(
        "# The Questions\n\n"
        "What a rehearsed inquiry is about, bounded to what this child can answer and answered when its one question is.\n\n"
        "## The questions\n\n"
        "### 1. What does a rehearsed inquiry ask?\n\n"
        "- Not yet conjectured.\n",
        encoding="utf-8",
    )
    agents = child / "AGENTS.md"
    kept = [line for line in agents.read_text(encoding="utf-8", errors="replace").split("\n") if not line.startswith("| [docs/claims/]")]
    agents.write_text("\n".join(kept), encoding="utf-8")
    readme = child / "README.md"
    readme.write_text(readme.read_text(encoding="utf-8", errors="replace").replace("[docs/claims/](docs/claims/)", "the claim folder"), encoding="utf-8")


def build_history(child: Path, audits: tuple[str, ...] = ("scripts",), line_feeds: bool = False) -> None:
    """Two commits on main, every audit arriving in the second, then a checkout with Windows line endings, or with bare line feeds where asked.

    The child names no remote, as a project that has not pushed anywhere does, so the audit's
    report of the workflow's unrun check is proven here. A project kept inside the child holds
    its own audit back to the second commit too, or it would arrive with the records it must
    leave alone and judge them.
    """
    git(child, "init", "-q", "-b", "main")
    git(child, "config", "user.email", "rehearsal@example.invalid")
    git(child, "config", "user.name", "Rehearsal")
    git(child, "config", "core.longpaths", "true")
    git(child, "add", "-A", "--", ".", *(f":!{folder}" for folder in audits))
    git(child, "commit", "-q", "-m", "Adopt the style, records and all, before its audit arrives")
    git(child, "add", "-A")
    git(child, "commit", "-q", "-m", "The audit arrives")
    if line_feeds:
        git(child, "config", "core.autocrlf", "false")
        git(child, "config", "core.eol", "lf")
    else:
        git(child, "config", "core.autocrlf", "true")
    git(child, "rm", "-r", "-q", "--cached", ".")
    git(child, "reset", "-q", "--hard")


def rehearse(seat: str, audit: list[str], selftest: list[str] | None, style: str, pin: str, workspace: Path) -> list[str]:
    """Every way the child's gate disagreed with the rehearsal, empty when it agreed."""
    child = workspace / seat
    shutil.copytree(ROOT / seat, child, ignore=shutil.ignore_patterns(*UNTRACKED_CLUTTER))
    today = datetime.now(UTC).date().isoformat()
    if seat == "Quiver":
        strip_demo_inquiry(child, today)
    shape_child(child, style, pin, today)
    build_history(child)
    return gate_findings(seat, child, audit, selftest) + also_findings(seat, child)


def rehearse_fresh(pin: str, workspace: Path) -> list[str]:
    """Every way the gate of an inquiry before its first conjecture disagreed with the rehearsal, empty when it agreed."""
    gates = {seat: (audit, selftest, style) for seat, audit, selftest, style in SEATS}
    audit, selftest, style = gates[FRESH]
    child = workspace / "fresh"
    shutil.copytree(ROOT / FRESH, child, ignore=shutil.ignore_patterns(*UNTRACKED_CLUTTER))
    today = datetime.now(UTC).date().isoformat()
    strip_demo_inquiry(child, today)
    shape_child(child, style, pin, today)
    strip_first_conjecture(child)
    build_history(child, line_feeds=True)
    return gate_findings(f"{FRESH} before its first conjecture", child, audit, selftest)


def also_findings(seat: str, child: Path) -> list[str]:
    """Every way a seat's further audits disagreed with the rehearsal in the child, empty when they agreed or the seat has none."""
    findings: list[str] = []
    for audit, selftest, closing in ALSO.get(seat, []):
        audited = run(audit, child) if audit is not None else None
        if audit is not None and audited is not None and audited.returncode != 0:
            findings.append(f"{seat}: the child's {audit[1]} failed:\n{audited.stdout}{audited.stderr}")
        proven = run(selftest, child)
        if proven.returncode != 0 or closing not in proven.stdout:
            findings.append(f"{seat}: the child's {selftest[1]} did not prove itself:\n{proven.stdout}{proven.stderr}")
        leftovers = git(child, "status", "--porcelain")
        if leftovers:
            findings.append(f"{seat}: {selftest[1]} left the child's tree changed:\n{leftovers}")
    return findings


def gate_findings(label: str, child: Path, audit: list[str], selftest: list[str] | None, unread: str | None = None) -> list[str]:
    """Every way one gate disagreed with the rehearsal in the folder it was run in, empty when it agreed; unread names a folder the audit must say it left alone."""
    findings: list[str] = []
    audited = run(audit, child)
    if "names no remote" not in audited.stdout:
        findings.append(f"{label}: the child's audit did not name the missing remote:\n{audited.stdout}")
    if unread is not None and f"{unread}/ not read" not in audited.stdout:
        findings.append(f"{label}: the child's audit did not name {unread}/ as a project it left alone:\n{audited.stdout}")
    if audited.returncode != 0:
        findings.append(f"{label}: the child's audit failed:\n{audited.stdout}{audited.stderr}")
    if selftest is not None:
        proven = run(selftest, child)
        if proven.returncode != 0 or "every rule fires" not in proven.stdout:
            findings.append(f"{label}: the child's selftest did not prove every rule:\n{proven.stdout}{proven.stderr}")
        leftovers = git(child, "status", "--porcelain")
        if leftovers:
            findings.append(f"{label}: the selftest left the child's tree changed:\n{leftovers}")
    return findings


def kept_job(workflow: str, folder: str) -> str:
    """The job whoever adopts a project kept in a folder adds to the outer workflow, running that project's commands there behind the outer workflow's own checkout."""
    checkout = next((line.strip() for line in workflow.split("\n") if "uses: actions/checkout@" in line), "")
    return (
        f"\n  kept:\n    name: The project kept in {folder}\n    runs-on: ubuntu-latest\n    defaults:\n      run:\n        working-directory: {folder}\n"
        f"    steps:\n      {checkout}\n      - run: npm ci\n      - run: npm run docs\n      - run: npm run lint\n      - run: npm test\n"
    )


def rehearse_nested(pin: str, workspace: Path) -> list[str]:
    """Every way a project kept inside another disagreed with the rehearsal, each gate run where it lives.

    The client child stands whole in a folder of the server child, its records in its own inherited
    folder and its own decisions beside them, and the server's map draws the folder as one room.
    The server's audit must leave the folder alone and say so, and the client's own gate must pass
    inside it.
    """
    outer, inner, folder = NESTED
    gates = {seat: (audit, selftest, style) for seat, audit, selftest, style in SEATS}
    child = workspace / "nested"
    today = datetime.now(UTC).date().isoformat()
    shutil.copytree(ROOT / outer, child, ignore=shutil.ignore_patterns(*UNTRACKED_CLUTTER))
    shape_child(child, gates[outer][2], pin, today)
    shutil.copytree(ROOT / inner, child / folder, ignore=shutil.ignore_patterns(*UNTRACKED_CLUTTER))
    shape_child(child / folder, gates[inner][2], pin, today)
    architecture = child / "docs/ARCHITECTURE.md"
    architecture.write_text(
        architecture.read_text(encoding="utf-8", errors="replace")
        + f"\n```text\nmy_project/\n└── {folder}/    # The client, a project of its own under its own guide\n```\n",
        encoding="utf-8",
    )
    workflow = child / ".github/workflows/ci.yml"
    workflow.write_text(workflow.read_text(encoding="utf-8", errors="replace").rstrip("\n") + "\n" + kept_job(workflow.read_text(encoding="utf-8", errors="replace"), folder), encoding="utf-8")
    build_history(child, ("scripts", f"{folder}/scripts"))
    findings = gate_findings(f"{outer} with {inner} kept inside it", child, gates[outer][0], gates[outer][1], folder)
    return findings + gate_findings(f"{inner} kept inside {outer}", child / folder, gates[inner][0], gates[inner][1])


def speak_utf8() -> None:
    """Make what this run prints UTF-8 whatever the machine's own encoding, so a line that quotes the tree is never one the console cannot carry."""
    for stream in (sys.stdout, sys.stderr):
        if isinstance(stream, io.TextIOWrapper):
            stream.reconfigure(encoding="utf-8", errors="backslashreplace")


def main() -> int:
    """Rehearse every seat and report."""
    speak_utf8()
    pin = run(["git", "rev-parse", "--short=12", "HEAD"], ROOT).stdout.strip() or "000000000000"
    findings: list[str] = []
    with tempfile.TemporaryDirectory(prefix="rehearse-", ignore_cleanup_errors=True) as scratch:
        workspace = Path(scratch)
        for seat, audit, selftest, style in SEATS:
            seat_findings = rehearse(seat, audit, selftest, style, pin, workspace)
            findings.extend(seat_findings)
            verdict = "did not pass" if seat_findings else "passed"
            print(f"rehearsed {seat} as a child: its gate {verdict}")
        fresh_findings = rehearse_fresh(pin, workspace)
        findings.extend(fresh_findings)
        verdict = "did not pass" if fresh_findings else "passed"
        print(f"rehearsed {FRESH} before its first conjecture: its gate {verdict}")
        nested_findings = rehearse_nested(pin, workspace)
        findings.extend(nested_findings)
        verdict = "did not pass" if nested_findings else "passed"
        print(f"rehearsed {NESTED[1]} kept inside {NESTED[0]}: both gates {verdict}")
    for finding in findings:
        print(finding)
    if findings:
        print(f"\n{len(findings)} finding(s). A check is green here and red where a project would run it.")
        return 1
    print("Every seat's gate passes in a project shaped by adoption.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
