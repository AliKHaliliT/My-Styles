"""Audit the family's shared law for drift between the styles.

The styles replicate certain blocks of law by hand: the delivery gate in the
artifact guides (the host's gate is its own by design), the upstream
report in every guide, the rulebook's shared core, and the docs audit the
Python styles carry as one script. Replication without drift detection is the
failure mode this family refuses to tolerate in its derived projects, so the
same standard applies here. The manifest below is also the blueprint. When a
new style joins the family, the blocks that fit its kind are what it must
carry, and adding it to the file lists is what puts it under guard.

The second duty is the carried copies. An arrow living in this repository is
a full adaptation of its style and carries pieces of that style verbatim, so
while the two share this roof the copy tracks the original, and this script
is what holds it there. The gate lives at the host root on purpose, because
no arrow carries this script and no extraction copies it. An instance created
out of this repository freezes at extraction, owes its style nothing
afterward, and holds no bytes that depend on a tracking mechanism. Adapting
to later revisions of the style is the child owner's own refactoring choice.

Anchors cut a block from its file: text from the start anchor (inclusive) to
the end anchor (exclusive), or the whole file when both anchors are None. A
block passes when every copy is one text, whatever ends its lines. Run with
--selftest to see both duties fire on copies planted in a folder of the
proof's own making.

The third duty is the root's own workflow, which no seat's audit reads: every
action it uses from another repository is pinned to a commit with its version
named beside it, the rule each seat's docs audit holds for the seat's own
workflow. Run with --selftest to see that rule fire against a planted tag.

The fourth duty is the family's own tools, each a single file run as a
command on machines whose own text encoding is not UTF-8. A tool names UTF-8
wherever it runs a program and reads its text and wherever it reads a file's
text, says in both places that a byte outside UTF-8 is replaced, and makes its
own output UTF-8 before it prints, so neither a character the machine's
encoding lacks nor a byte that is no UTF-8 stops the reading or the printing.
The rule reads each tool's syntax tree, because the linter's rule for an
unnamed encoding sees a file opened and not a program run and asks nothing
about a byte outside the encoding, and --selftest plants a tool that breaks
each part of it.

The fifth duty is the list of fields the design style carries. The treasury's
study of design holds a chain for each field under a heading of its own, and
the style lists those fields so that a project can find the chain its plan is
copied from. The list is a second copy of the study's headings, so it is held
to them: every field the study heads stands in the list once, beside the file
it stands in, and the list names no field the study lacks.
"""

import ast
import hashlib
import io
import re
import shutil
import subprocess
import sys
import tempfile
from collections.abc import Callable
from functools import partial
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

# A shared block is its name, the files that carry it and the anchors that bound it. A carried block is its name,
# the original, the copy and the anchors. A carried folder is its name, the original folder and the copy's.
type Block = tuple[str, list[str], str | None, str | None]
type Carry = tuple[str, str, str, str | None, str | None]
type CarriedTree = tuple[str, str, str]

BLOCKS: list[Block] = [
    (
        "the delivery gate",
        ["ArchtypeCore/docs/GATE.md", "Keel/docs/GATE.md", "Helm/docs/GATE.md", "Loft/docs/GATE.md"],
        None,
        None,
    ),
    (
        "the upstream report",
        ["ArchtypeCore/docs/REPORTING.md", "Keel/docs/REPORTING.md", "Helm/docs/REPORTING.md", "Quiver/docs/REPORTING.md", "Loft/docs/REPORTING.md"],
        None,
        None,
    ),
    (
        "the adoption document",
        ["ArchtypeCore/docs/ADOPTION.md", "Keel/docs/ADOPTION.md", "Helm/docs/ADOPTION.md", "Quiver/docs/ADOPTION.md", "Loft/docs/ADOPTION.md"],
        None,
        None,
    ),
    (
        "the rules of conduct",
        ["ArchtypeCore/docs/CONDUCT.md", "Keel/docs/CONDUCT.md", "Helm/docs/CONDUCT.md", "Quiver/docs/CONDUCT.md", "Loft/docs/CONDUCT.md"],
        None,
        None,
    ),
    (
        "the rules of landing",
        ["ArchtypeCore/docs/LANDING.md", "Keel/docs/LANDING.md", "Helm/docs/LANDING.md", "Quiver/docs/LANDING.md", "Loft/docs/LANDING.md"],
        None,
        None,
    ),
    (
        "the rulebook's shared core",
        [
            "ArchtypeCore/docs/CONVENTIONS.md",
            "Keel/docs/CONVENTIONS.md",
            "Helm/docs/CONVENTIONS.md",
            "Loft/docs/CONVENTIONS.md",
        ],
        None,
        "## Code-level documentation",
    ),
    (
        "the docs audit",
        ["ArchtypeCore/scripts/audit_docs.py", "Keel/scripts/audit_docs.py", "Loft/scripts/audit_docs.py"],
        None,
        None,
    ),
    (
        "the rules for living documents",
        ["ArchtypeCore/docs/LIVING.md", "Keel/docs/LIVING.md", "Helm/docs/LIVING.md", "Loft/docs/LIVING.md"],
        None,
        None,
    ),
    (
        "the rules for records",
        ["ArchtypeCore/docs/RECORDS.md", "Keel/docs/RECORDS.md", "Helm/docs/RECORDS.md", "Loft/docs/RECORDS.md"],
        None,
        None,
    ),
    (
        "the prose law",
        ["ArchtypeCore/docs/PROSE.md", "Keel/docs/PROSE.md", "Helm/docs/PROSE.md", "Quiver/docs/PROSE.md", "Loft/docs/PROSE.md"],
        None,
        None,
    ),
    (
        "the editions document",
        ["ArchtypeCore/docs/EDITIONS.md", "Keel/docs/EDITIONS.md", "Helm/docs/EDITIONS.md", "Quiver/docs/EDITIONS.md", "Loft/docs/EDITIONS.md"],
        None,
        None,
    ),
    (
        "the write-ups document",
        ["ArchtypeCore/docs/WRITEUPS.md", "Keel/docs/WRITEUPS.md", "Helm/docs/WRITEUPS.md", "Quiver/docs/WRITEUPS.md", "Loft/docs/WRITEUPS.md"],
        None,
        None,
    ),
    (
        "the edition tool",
        ["ArchtypeCore/scripts/cut_edition.py", "Keel/scripts/cut_edition.py", "Quiver/scripts/cut_edition.py", "Loft/scripts/cut_edition.py"],
        None,
        None,
    ),
    (
        "the save tool",
        ["ArchtypeCore/scripts/save_work.py", "Keel/scripts/save_work.py", "Quiver/scripts/save_work.py", "Loft/scripts/save_work.py"],
        None,
        None,
    ),
]

# What each arrow carries verbatim from its style: (name, original, copy, start
# anchor, end anchor), None standing for the file's edge. The guide's shared tail
# begins after the arrow's own commands and runs to the file's end, the index
# having moved above it, and the rule, gate, adoption and reporting documents
# travel whole. The original is canonical; a divergence is fixed by rewriting
# the copy, never the original.
CARRIES: list[Carry] = [
    (
        "agent guide shared tail",
        "Keel/AGENTS.md",
        "Quiver/arrows/coinwise/AGENTS.md",
        "The checks report at two levels",
        None,
    ),
    (
        "rules of the tree",
        "Keel/docs/RULES.md",
        "Quiver/arrows/coinwise/docs/RULES.md",
        None,
        None,
    ),
    (
        "rules of conduct",
        "Keel/docs/CONDUCT.md",
        "Quiver/arrows/coinwise/docs/CONDUCT.md",
        None,
        None,
    ),
    (
        "rules of landing",
        "Keel/docs/LANDING.md",
        "Quiver/arrows/coinwise/docs/LANDING.md",
        None,
        None,
    ),
    (
        "delivery gate",
        "Keel/docs/GATE.md",
        "Quiver/arrows/coinwise/docs/GATE.md",
        None,
        None,
    ),
    (
        "adoption document",
        "Keel/docs/ADOPTION.md",
        "Quiver/arrows/coinwise/docs/ADOPTION.md",
        None,
        None,
    ),
    (
        "upstream report",
        "Keel/docs/REPORTING.md",
        "Quiver/arrows/coinwise/docs/REPORTING.md",
        None,
        None,
    ),
    (
        "rulebook",
        "Keel/docs/CONVENTIONS.md",
        "Quiver/arrows/coinwise/docs/CONVENTIONS.md",
        None,
        None,
    ),
    (
        "rules for living documents",
        "Keel/docs/LIVING.md",
        "Quiver/arrows/coinwise/docs/LIVING.md",
        None,
        None,
    ),
    (
        "rules for records",
        "Keel/docs/RECORDS.md",
        "Quiver/arrows/coinwise/docs/RECORDS.md",
        None,
        None,
    ),
    (
        "prose law",
        "Keel/docs/PROSE.md",
        "Quiver/arrows/coinwise/docs/PROSE.md",
        None,
        None,
    ),
    (
        "baseline",
        "Keel/docs/BASELINE.md",
        "Quiver/arrows/coinwise/docs/BASELINE.md",
        None,
        None,
    ),
    (
        "docs audit",
        "Keel/scripts/audit_docs.py",
        "Quiver/arrows/coinwise/scripts/audit_docs.py",
        None,
        None,
    ),
    (
        ".gitignore",
        "Keel/.gitignore",
        "Quiver/arrows/coinwise/.gitignore",
        None,
        None,
    ),
    (
        ".gitattributes",
        "Keel/.gitattributes",
        "Quiver/arrows/coinwise/.gitattributes",
        None,
        None,
    ),
    (
        ".editorconfig",
        "Keel/.editorconfig",
        "Quiver/arrows/coinwise/.editorconfig",
        None,
        None,
    ),
    (
        "inert workflow",
        "Keel/.github/workflows/ci.yml",
        "Quiver/arrows/coinwise/.github/workflows/ci.yml",
        None,
        None,
    ),
    (
        "editions document",
        "Keel/docs/EDITIONS.md",
        "Quiver/arrows/coinwise/docs/EDITIONS.md",
        None,
        None,
    ),
    (
        "write-ups document",
        "Keel/docs/WRITEUPS.md",
        "Quiver/arrows/coinwise/docs/WRITEUPS.md",
        None,
        None,
    ),
    (
        "edition tool",
        "Keel/scripts/cut_edition.py",
        "Quiver/arrows/coinwise/scripts/cut_edition.py",
        None,
        None,
    ),
    (
        "save tool",
        "Keel/scripts/save_work.py",
        "Quiver/arrows/coinwise/scripts/save_work.py",
        None,
        None,
    ),
    (
        "edition workflow",
        "Keel/edition/overlay/.github/workflows/ci.yml",
        "Quiver/arrows/coinwise/edition/overlay/.github/workflows/ci.yml",
        None,
        None,
    ),
]

# Inherited record folders: the copy is the original folder whole, every record
# byte-identical and nothing else beside them, because an arrow's own decisions
# live in its own decisions folder from 0001 and never mix with the style's.
CARRIED_TREES: list[CarriedTree] = [
    (
        "decision records",
        "Keel/docs/decisions",
        "Quiver/arrows/coinwise/docs/inherited",
    ),
]


def cut(text: str, start: str | None, end: str | None) -> str:
    """The block between the anchors, or the whole text when both are None."""
    begin = 0 if start is None else text.index(start)
    stop = len(text) if end is None else text.index(end)
    return text[begin:stop]


def check_blocks(problems: list[str], root: Path, blocks: list[Block]) -> None:
    """Every copy of every shared block is one text."""
    for name, files, start, end in blocks:
        digests: dict[str, list[str]] = {}
        for rel in files:
            path = root / rel
            try:
                block = cut(path.read_text(encoding="utf-8", errors="replace"), start, end)
            except FileNotFoundError:
                problems.append(f"{name}: {rel} is missing")
                continue
            except ValueError:
                problems.append(f"{name}: {rel} lacks the anchor that bounds this block")
                continue
            normalized = block.replace("\r\n", "\n")
            digests.setdefault(hashlib.sha256(normalized.encode()).hexdigest(), []).append(rel)
        if len(digests) > 1:
            copies = "; ".join(", ".join(v) for v in digests.values())
            problems.append(f"{name}: the copies diverge ({copies}); align them, they are one law")


def check_carries(problems: list[str], root: Path, carries: list[Carry]) -> None:
    """Every block an arrow carries from its style matches the original."""
    for name, original, copy, start, end in carries:
        texts: dict[str, str] = {}
        for rel in (original, copy):
            path = root / rel
            try:
                texts[rel] = cut(path.read_text(encoding="utf-8", errors="replace"), start, end).replace("\r\n", "\n")
            except FileNotFoundError:
                problems.append(f"carried {name}: {rel} is missing")
            except ValueError:
                problems.append(f"carried {name}: {rel} lacks the anchor that bounds this block")
        if len(texts) == 2 and texts[original] != texts[copy]:
            problems.append(
                f"carried {name}: {copy} does not match {original};"
                " the original is canonical, rewrite the copy"
            )


def check_carried_trees(problems: list[str], root: Path, trees: list[CarriedTree]) -> None:
    """Every inherited folder is the original folder whole, record for record, and nothing more."""
    for name, original_dir, copy_dir in trees:
        for path in sorted((root / original_dir).glob("*.md")):
            twin = root / copy_dir / path.name
            if not twin.exists():
                problems.append(
                    f"carried {name}: {copy_dir}/{path.name} is missing;"
                    f" the copy must hold every record of {original_dir}"
                )
            elif twin.read_text(encoding="utf-8", errors="replace").replace("\r\n", "\n") != path.read_text(
                encoding="utf-8", errors="replace"
            ).replace("\r\n", "\n"):
                problems.append(
                    f"carried {name}: {copy_dir}/{path.name} does not match its original;"
                    " an inherited record is immutable in the copy"
                )
        originals = {p.name for p in (root / original_dir).glob("*.md")}
        for extra in sorted((root / copy_dir).glob("*.md")):
            if extra.name not in originals:
                problems.append(
                    f"carried {name}: {copy_dir}/{extra.name} is not a record of {original_dir};"
                    " the inherited folder is the original whole, and the copy's own records live in its decisions folder"
                )


# A plant is the files a folder holds and the one finding they raise, or none where the plant is sound. A judge is a
# check held to one row, which the proof writes itself, so no row of the tables above has to stand in for the rule.
type Plant = tuple[dict[str, str], str | None]
type Judge = Callable[[list[str], Path], None]


def raised(files: dict[str, str], judge: Judge) -> list[str]:
    """What a judge finds in a folder of the proof's own making that holds the files given, each with the line endings it was written with."""
    with tempfile.TemporaryDirectory() as scratch:
        for rel, content in files.items():
            (Path(scratch) / rel).parent.mkdir(parents=True, exist_ok=True)
            (Path(scratch) / rel).write_bytes(content.encode())
        problems: list[str] = []
        judge(problems, Path(scratch))
    return problems


def misjudged(plants: list[Plant], judge: Judge) -> int:
    """How many plants a judge read wrongly, which is a sound plant that raised anything or a defect that raised anything but its one finding."""
    failures = 0
    for files, needle in plants:
        problems = raised(files, judge)
        if (needle is None and problems) or (needle is not None and (len(problems) != 1 or needle not in problems[0])):
            print(f"WRONG: the plant {sorted(files)} was to raise {needle!r} and raised {problems[:3]}")
            failures += 1
    return failures


def prove_blocks() -> int:
    """Copies that agree inside their anchors raise nothing, whatever stands outside the anchors and whatever ends their lines, and a copy that differs inside them, a copy that is missing and a copy without an anchor each raise their finding. A block with no start anchor opens at its file's first character, and a block with no end anchor closes at its last."""
    law = "A preface of one's own.\n\n## Start\n\nThe law.\n\n## End\n\nA close of one's own.\n"
    other = law.replace("one's own", "another's own").replace("\n", "\r\n")
    copies = ["one/LAW.md", "two/LAW.md", "three/LAW.md"]
    same = dict.fromkeys(copies, law)
    diverged = "the copies diverge (one/LAW.md, two/LAW.md; three/LAW.md)"
    unbounded = "two/LAW.md lacks the anchor that bounds this block"
    shapes: list[tuple[str, str | None, str | None, list[Plant]]] = [
        ("a block between two anchors", "## Start", "## End", [
            ({**same, "two/LAW.md": other}, None),
            ({**same, "two/LAW.md": other, "three/LAW.md": law.replace("The law.", "The law, bent.")}, diverged),
            ({"one/LAW.md": law, "three/LAW.md": law}, "two/LAW.md is missing"),
            ({**same, "two/LAW.md": law.replace("## Start", "## Begin")}, unbounded),
            ({**same, "two/LAW.md": law.replace("## End", "## Close")}, unbounded),
        ]),
        ("a block that opens its file", None, "## End", [
            ({**same, "two/LAW.md": law.replace("A close of one's own.", "A close of another's own.")}, None),
            ({**same, "three/LAW.md": "B" + law[1:]}, diverged),
        ]),
        ("a block that closes its file", "## Start", None, [
            ({**same, "two/LAW.md": law.replace("A preface of one's own.", "A preface of another's own.")}, None),
            ({**same, "three/LAW.md": law[:-1] + "!"}, diverged),
        ]),
        ("a block that is its whole file", None, None, [
            ({**same, "two/LAW.md": law.replace("\n", "\r\n")}, None),
            ({**same, "three/LAW.md": "B" + law[1:]}, diverged),
            ({**same, "three/LAW.md": law[:-1] + "!"}, diverged),
        ]),
    ]
    failures = 0
    for name, start, end, plants in shapes:
        named: list[Plant] = [(files, needle if needle is None else f"{name}: {needle}") for files, needle in plants]
        failures += misjudged(named, partial(check_blocks, blocks=[(name, copies, start, end)]))
    return failures


def prove_carries() -> int:
    """A copy that matches its original inside the anchors raises nothing, whatever stands outside them and whatever ends the lines of either, and a copy that differs inside them, either file missing and either file without its anchor each raise their finding. A carry with no anchors is held to its whole file."""
    guide = "The style's own opening.\n\n## Start\n\nThe carried tail.\n"
    opened = guide.replace("The style's own opening.", "The arrow's own opening.")
    tail: Carry = ("planted tail", "style/GUIDE.md", "arrow/GUIDE.md", "## Start", None)
    whole: Carry = ("planted whole", "style/GUIDE.md", "arrow/GUIDE.md", None, None)
    plants: list[Plant] = [
        ({"style/GUIDE.md": guide, "arrow/GUIDE.md": opened.replace("\n", "\r\n")}, None),
        ({"style/GUIDE.md": guide.replace("\n", "\r\n"), "arrow/GUIDE.md": opened}, None),
        ({"style/GUIDE.md": guide, "arrow/GUIDE.md": guide.replace("The carried tail.", "The carried tail, bent.")}, "carried planted tail: arrow/GUIDE.md does not match style/GUIDE.md"),
        ({"style/GUIDE.md": guide}, "carried planted tail: arrow/GUIDE.md is missing"),
        ({"arrow/GUIDE.md": guide}, "carried planted tail: style/GUIDE.md is missing"),
        ({"style/GUIDE.md": guide, "arrow/GUIDE.md": guide.replace("## Start", "## Begin")}, "carried planted tail: arrow/GUIDE.md lacks the anchor that bounds this block"),
        ({"style/GUIDE.md": guide.replace("## Start", "## Begin"), "arrow/GUIDE.md": guide}, "carried planted tail: style/GUIDE.md lacks the anchor that bounds this block"),
    ]
    unanchored: list[Plant] = [
        ({"style/GUIDE.md": guide, "arrow/GUIDE.md": guide.replace("\n", "\r\n")}, None),
        ({"style/GUIDE.md": guide, "arrow/GUIDE.md": opened}, "carried planted whole: arrow/GUIDE.md does not match style/GUIDE.md"),
    ]
    return misjudged(plants, partial(check_carries, carries=[tail])) + misjudged(unanchored, partial(check_carries, carries=[whole]))


def prove_carried_trees() -> int:
    """A copy that holds every record of its original and no other, each the same text whatever ends its lines, raises nothing, and a record the copy lacks, a record it holds changed and a record of its own each raise their finding."""
    record = "# 0001. Planted\n\nStatus: Accepted\n"
    style = {"style/decisions/0001-planted.md": record, "style/decisions/0002-planted.md": record.replace("\n", "\r\n")}
    copy = {"arrow/inherited/0001-planted.md": record.replace("\n", "\r\n"), "arrow/inherited/0002-planted.md": record}
    plants: list[Plant] = [
        ({**style, **copy}, None),
        ({**style, "arrow/inherited/0001-planted.md": record}, "carried planted records: arrow/inherited/0002-planted.md is missing"),
        ({**style, **copy, "arrow/inherited/0001-planted.md": record.replace("Accepted", "Superseded")}, "carried planted records: arrow/inherited/0001-planted.md does not match its original"),
        ({**style, **copy, "arrow/inherited/0003-planted.md": record}, "carried planted records: arrow/inherited/0003-planted.md is not a record of style/decisions"),
    ]
    return misjudged(plants, partial(check_carried_trees, trees=[("planted records", "style/decisions", "arrow/inherited")]))


# An action a workflow uses from another repository names the commit it runs, forty hex characters,
# with its version in the comment beside it, because a tag is a name that moves. A local action,
# a path beginning with ./, and a container image, docker://, name no ref in another repository.
USES_LINE = re.compile(r"^\s*-?\s*uses:\s*(\S+)(.*)$")
PINNED_USES = re.compile(r"^[^@]+@[0-9a-f]{40}$")
VERSION_COMMENT = re.compile(r"^\s+#\s*v?\d")


def workflow_files(root: Path) -> list[Path]:
    """Every workflow file in the tree's .github/workflows folder, in name order."""
    folder = root / ".github/workflows"
    if not folder.is_dir():
        return []
    return sorted(path for path in folder.iterdir() if path.suffix in (".yml", ".yaml") and path.is_file())


def check_action_pins(problems: list[str], root: Path) -> None:
    """Every action a workflow uses from another repository is pinned to a commit, with its version named beside it."""
    for path in workflow_files(root):
        rel = path.relative_to(root).as_posix()
        for number, line in enumerate(path.read_text(encoding="utf-8", errors="replace").split("\n"), 1):
            match = USES_LINE.match(line)
            if match is None:
                continue
            reference, tail = match.group(1).strip("'\""), match.group(2)
            if reference.startswith(("./", "docker://")):
                continue
            if not PINNED_USES.match(reference):
                problems.append(
                    f"{rel}:{number}: {reference} is pinned by a name that can move; an action from another repository"
                    " names the commit it runs, forty hex characters, with its version in a comment beside it"
                )
            elif not VERSION_COMMENT.match(tail):
                problems.append(f"{rel}:{number}: {reference} names its commit and not its version; the comment beside the pin says which release the commit is")


def prove_action_pins() -> int:
    """A pin with its version raises nothing in each form a version comment takes, and neither does a local action, a container image, a file that is no workflow, a folder named like one or a tree without workflows; a tag, a tag under a step's name, a pin without its version, a pin one character too long and a tag in a workflow named .yaml each raise their one finding."""
    head = "on: push\njobs:\n  planted:\n    runs-on: ubuntu-latest\n    steps:\n"
    pin = "3d3c42e5aac5ba805825da76410c181273ba90b1"
    flow = ".github/workflows/planted.yml"
    plants: list[Plant] = [
        ({flow: f"{head}      - uses: actions/checkout@{pin} # v7\n"}, None),
        ({flow: f"{head}      - uses: actions/checkout@{pin} #v7\n"}, None),
        ({flow: f"{head}      - uses: actions/checkout@{pin} # 7.0.1\n"}, None),
        ({flow: f"{head}      - uses: ./.github/actions/local\n      - uses: docker://alpine:3\n"}, None),
        ({".github/workflows/NOTES.md": "      - uses: actions/checkout@v7\n"}, None),
        ({".github/workflows/kept.yml/inner.txt": "      - uses: actions/checkout@v7\n"}, None),
        ({"README.md": "A tree with no workflows.\n"}, None),
        ({flow: f"{head}      - uses: actions/checkout@v7\n"}, f"{flow}:6: actions/checkout@v7 is pinned by a name that can move"),
        ({flow: f"{head}      - name: Checkout\n        uses: actions/checkout@v7\n"}, f"{flow}:7: actions/checkout@v7 is pinned by a name that can move"),
        ({flow: f"{head}      - uses: actions/checkout@{pin}\n"}, f"{flow}:6: actions/checkout@{pin} names its commit and not its version"),
        ({flow: f"{head}      - uses: actions/checkout@{pin}0 # v7\n"}, f"{flow}:6: actions/checkout@{pin}0 is pinned by a name that can move"),
        ({".github/workflows/planted.yaml": f"{head}      - uses: actions/checkout@v7\n"}, ".github/workflows/planted.yaml:6: actions/checkout@v7 is pinned by a name that can move"),
    ]
    return misjudged(plants, check_action_pins)


def seat_folders(root: Path) -> list[str]:
    """Every top-level folder that is a seat, which is one carrying an agent guide at its top."""
    return sorted(p.name for p in root.iterdir() if p.is_dir() and (p / "AGENTS.md").is_file())


def check_landing(problems: list[str], root: Path) -> None:
    """The landing page links every seat folder and the treasury, so a style cannot arrive unannounced."""
    readme = root / "README.md"
    if not readme.exists():
        problems.append("README.md: the family has no landing page")
        return
    page = readme.read_text(encoding="utf-8", errors="replace")
    for name in [*seat_folders(root), "treasury"]:
        if f"]({name}/)" not in page:
            problems.append(f"README.md: does not link {name}/; the landing page names every seat folder and the treasury")


def prove_landing() -> int:
    """A seat folder the landing page does not link is reported, and the page as it stands raises nothing."""
    planted = ROOT / "Planted"
    planted.mkdir()
    (planted / "AGENTS.md").write_text("# Planted Agent Guide\n", encoding="utf-8")
    try:
        problems: list[str] = []
        check_landing(problems, ROOT)
        if not any("does not link Planted/" in p for p in problems):
            print("WRONG: a seat folder the landing page does not link raised nothing")
            return 1
    finally:
        shutil.rmtree(planted)
    standing: list[str] = []
    check_landing(standing, ROOT)
    if standing:
        print(f"WRONG: the landing page as it stands raised {standing[:2]}")
        return 1
    return 0


# The family's own tools. Each is one file run as a command, and the copies the seats carry are held to
# these originals by the lists above, so a tool is read once here.
TOOLS = [
    "scripts/audit_family.py",
    "scripts/audit_treasury.py",
    "scripts/rehearse_adoption.py",
    "scripts/take_chain.py",
    "scripts/break_points.py",
    "Keel/scripts/audit_docs.py",
    "Keel/scripts/cut_edition.py",
    "Keel/scripts/save_work.py",
    "Quiver/scripts/audit_inquiry.py",
    "Loft/scripts/audit_design.py",
    "Loft/scripts/design_harness.py",
    "Loft/scripts/cut_release.py",
]
# The calls that run a program, and the keywords that make one read and write text or say how it does.
RUNNERS = ("run", "Popen", "check_output", "check_call", "call")
TEXT_MODE = {"text", "universal_newlines", "encoding", "errors"}


def speak_utf8() -> None:
    """Make what this run prints UTF-8 whatever the machine's own encoding, so a line that quotes the tree is never one the console cannot carry."""
    for stream in (sys.stdout, sys.stderr):
        if isinstance(stream, io.TextIOWrapper):
            stream.reconfigure(encoding="utf-8", errors="backslashreplace")


def function_named(tree: ast.Module, name: str) -> ast.FunctionDef | None:
    """The function of that name at the top of a module, or nothing."""
    return next((node for node in tree.body if isinstance(node, ast.FunctionDef) and node.name == name), None)


def runs_a_program(node: ast.AST) -> bool:
    """Whether a node is a call of the subprocess module that runs a program."""
    if not (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr in RUNNERS):
        return False
    return isinstance(node.func.value, ast.Name) and node.func.value.id == "subprocess"


def unnamed_readers(tree: ast.Module) -> list[int]:
    """The line of every call that runs a program in text mode without saying that it reads UTF-8 and replaces a byte outside it."""
    lines = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Call) and runs_a_program(node):
            said = {keyword.arg: keyword.value.value for keyword in node.keywords if isinstance(keyword.value, ast.Constant)}
            if TEXT_MODE & {keyword.arg for keyword in node.keywords} and (said.get("encoding"), said.get("errors")) != ("utf-8", "replace"):
                lines.append(node.lineno)
    return lines


def strict_readers(tree: ast.Module) -> list[int]:
    """The line of every call that reads a file's text without saying that it reads UTF-8 and replaces a byte outside it."""
    lines = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr == "read_text":
            said = {keyword.arg: keyword.value.value for keyword in node.keywords if isinstance(keyword.value, ast.Constant)}
            if (said.get("encoding"), said.get("errors")) != ("utf-8", "replace"):
                lines.append(node.lineno)
    return lines


def speaks_first(entry: ast.FunctionDef) -> bool:
    """Whether a tool's entry calls speak_utf8 before any other statement, its docstring apart."""
    body = entry.body[1:] if ast.get_docstring(entry) is not None else entry.body
    if not body or not isinstance(body[0], ast.Expr) or not isinstance(body[0].value, ast.Call):
        return False
    called = body[0].value.func
    return isinstance(called, ast.Name) and called.id == "speak_utf8"


def check_tools(problems: list[str], root: Path, tools: list[str]) -> None:
    """Every tool names UTF-8 and replace where it runs a program and reads its text and where it reads a file's text, and makes its output UTF-8 before it prints, by this file's own function."""
    own = function_named(ast.parse(Path(__file__).read_text(encoding="utf-8", errors="replace")), "speak_utf8")
    for rel in tools:
        path = root / rel
        if not path.is_file():
            problems.append(f"{rel}: named as a tool of the family, and missing")
            continue
        tree = ast.parse(path.read_text(encoding="utf-8", errors="replace"))
        problems.extend(
            f"{rel}:{line}: runs a program and reads its text in the machine's own encoding or stops on a byte outside UTF-8; name both on the call, encoding utf-8 and errors replace"
            for line in unnamed_readers(tree)
        )
        problems.extend(
            f"{rel}:{line}: reads a file's text in the machine's own encoding or stops on a byte outside UTF-8; name both on the call, encoding utf-8 and errors replace"
            for line in strict_readers(tree)
        )
        speaker, entry = function_named(tree, "speak_utf8"), function_named(tree, "main")
        if speaker is None or own is None or ast.dump(speaker) != ast.dump(own):
            problems.append(f"{rel}: its speak_utf8 is not the family audit's own, statement for statement; copy that function over it, since every tool prints UTF-8 by the one text")
        if entry is None or not speaks_first(entry):
            problems.append(f"{rel}: main does not call speak_utf8 before anything else, so a line it prints can be one the machine's encoding lacks")


def prove_tools() -> int:
    """A legal tool raises nothing, and a reader of a program or of a file that does not say UTF-8 and replace, a speak_utf8 that is changed or gone, an entry that is missing, empty or opens with anything but that call, and a tool that is missing each raise their finding."""
    source = Path(__file__).read_text(encoding="utf-8", errors="replace")
    own = function_named(ast.parse(source), "speak_utf8")
    speaker = (ast.get_source_segment(source, own) if own is not None else None) or ""
    reader = 'capture_output=True, text=True, encoding="utf-8", errors="replace", check=False'
    # A file's reader says its two words in the other order, so a plant of a program's reader never moves it.
    held = 'errors="replace", encoding="utf-8"'
    legal = (
        f"import io\nimport subprocess\nimport sys\nfrom pathlib import Path\n\n\n{speaker}\n\n\n"
        f'def kept() -> str:\n    """Read."""\n    return Path("x").read_text({held})\n\n\n'
        'def main() -> int:\n    """Run."""\n    speak_utf8()\n'
        f'    return subprocess.run(["git", "status"], {reader}).returncode\n'
    )
    unnamed = "runs a program and reads its text in the machine's own encoding or stops on a byte outside UTF-8"
    strict = "reads a file's text in the machine's own encoding or stops on a byte outside UTF-8"
    foreign = "its speak_utf8 is not the family audit's own"
    late = "main does not call speak_utf8 before anything else"
    plants: list[tuple[str, str | None]] = [
        (legal, None),
        (legal.replace('    """Run."""\n', ""), None),
        (legal.replace("    speak_utf8()\n    return", '    speak_utf8()\n    other.run(["x"], text=True)\n    return'), None),
        (legal.replace(reader, "capture_output=True, universal_newlines=True, check=False"), unnamed),
        (legal.replace(reader, 'capture_output=True, encoding="utf-8", check=False'), unnamed),
        (legal.replace(reader, 'capture_output=True, errors="replace", check=False'), unnamed),
        (legal.replace('encoding="utf-8", errors="replace"', 'encoding="latin-1", errors="replace"'), unnamed),
        (legal.replace('encoding="utf-8", errors="replace"', 'encoding="utf-8", errors="strict"'), unnamed),
        (legal.replace('errors="backslashreplace"', 'errors="strict"'), foreign),
        (legal.replace("def speak_utf8", "def speak_plainly"), foreign),
        (legal.replace("    speak_utf8()\n", ""), late),
        (legal.replace("    speak_utf8()\n", '    print("first")\n    speak_utf8()\n'), late),
    ]
    plants += [(legal.replace(f"read_text({held})", f"read_text({said})"), strict) for said in ("", 'encoding="utf-8"', 'errors="replace"', 'errors="replace", encoding="latin-1"', 'errors="strict", encoding="utf-8"', 'errors="ignore", encoding="utf-8"')]
    plants.append((legal.replace('Path("x").read_text', "other.read_text"), None))
    # A main that is missing, that holds its docstring alone, or that opens with anything but the call itself, does not speak first.
    plants += [(legal.replace("def main() -> int:", "def other() -> int:"), late), (legal[: legal.index("    speak_utf8()\n")], late)]
    plants += [(legal.replace("    speak_utf8()\n", opening), late) for opening in ("    if sys.argv:\n        speak_utf8()\n", "    speak_utf8\n", "    other.speak_utf8()\n")]
    # A reader whose words are no constants says neither word. A call of the subprocess module that runs no program is not judged, and neither is a runner that some other object carries.
    plants.append((legal.replace(f"read_text({held})", "read_text(errors=MODE, encoding=NAME)"), strict))
    plants += [(legal.replace("    speak_utf8()\n    return", f"    speak_utf8()\n    {call}\n    return"), None) for call in ('subprocess.list2cmdline(["x"], text=True)', 'other.inner.run(["x"], text=True)')]
    # The names are written out here, so a name dropped from the rule's own list is a plant that stops firing.
    plants += [(legal.replace("subprocess.run(", f"subprocess.{runner}(").replace(reader, "text=True"), unnamed) for runner in ("run", "Popen", "check_output", "check_call", "call")]
    failures = 0
    with tempfile.TemporaryDirectory() as scratch:
        for text, needle in plants:
            (Path(scratch) / "PLANTED.py").write_text(text, encoding="utf-8")
            problems: list[str] = []
            check_tools(problems, Path(scratch), ["PLANTED.py"])
            if needle is None and problems:
                print(f"WRONG: a legal tool raised {problems[:2]}")
                failures += 1
            if needle is not None and not any(needle in p for p in problems):
                print(f"WRONG: a planted tool did not raise {needle!r}")
                failures += 1
        absent: list[str] = []
        check_tools(absent, Path(scratch), ["ABSENT.py"])
        if not any("named as a tool of the family, and missing" in p for p in absent):
            print("WRONG: a tool the list names and the tree lacks raised nothing")
            failures += 1
    return failures


# The study whose chain files head one field each, the files of it that are no chain file, and the list the design
# style carries. A row of the list is a field and the chain file it stands in, linked by that file's name.
FIELD_STUDY = "treasury/0007-design-as-code"
NOT_CHAINS = ("01-", "02-", "12-", "HOW-TO-USE")
FIELD_LIST = "Loft/docs/FIELDS.md"
FIELD_HEADING = re.compile(r"^## (.+)$", re.MULTILINE)
FIELD_ROW = re.compile(r"^\| (?P<field>.+?) \| \[(?P<file>[^\]]+)\]\([^)]+/(?P<linked>[^/)]+)\) \|$", re.MULTILINE)


def check_fields(problems: list[str], root: Path) -> None:
    """The list of fields the design style carries names every field the study heads, once, beside the file it stands in, and no field the study lacks."""
    study, listing = root / FIELD_STUDY, root / FIELD_LIST
    if not listing.is_file():
        problems.append(f"{FIELD_LIST}: missing; the design style lists the fields the treasury holds a chain for")
        return
    headed = {
        heading.strip(): path.name
        for path in sorted(study.glob("*.md")) if not path.name.startswith(NOT_CHAINS)
        for heading in FIELD_HEADING.findall(path.read_text(encoding="utf-8", errors="replace"))
    }
    listed: dict[str, str] = {}
    for row in FIELD_ROW.finditer(listing.read_text(encoding="utf-8", errors="replace")):
        field = row["field"].replace("\\|", "|")
        if field in listed:
            problems.append(f"{FIELD_LIST}: lists {field} twice; a field stands in the list once")
        if row["file"] != row["linked"]:
            problems.append(f"{FIELD_LIST}: shows {row['file']} for {field} and links {row['linked']}; a row names the one file its link opens")
        listed[field] = row["file"]
    problems.extend(f"{FIELD_LIST}: does not list {field}, which {FIELD_STUDY}/{file} heads; write the list again with scripts/take_chain.py --fields" for field, file in headed.items() if field not in listed)
    problems.extend(f"{FIELD_LIST}: lists {field}, which no chain file of {FIELD_STUDY} heads" for field in listed if field not in headed)
    problems.extend(f"{FIELD_LIST}: sends {field} to {file}, and the study heads it in {headed[field]}" for field, file in listed.items() if field in headed and headed[field] != file)


def prove_fields() -> int:
    """A list that matches its study raises nothing, and a field missing, a field the study lacks, a field sent to another file, a field listed twice and a row whose link opens another file each raise their finding."""
    url = "https://example.invalid/study"
    rows = {"A field": "03-first.md", "Another | field": "04-second.md"}
    legal = "# The Fields\n\n| Field | Chain file |\n| --- | --- |\n" + "".join(f"| {field.replace('|', chr(92) + '|')} | [{file}]({url}/{file}) |\n" for field, file in rows.items())
    first = "| A field | [03-first.md](https://example.invalid/study/03-first.md) |\n"
    plants: list[tuple[str, str | None]] = [
        (legal, None),
        (legal.replace(first, ""), "does not list A field"),
        (legal + f"| A third field | [04-second.md]({url}/04-second.md) |\n", "lists A third field, which no chain file"),
        (legal.replace(first, first.replace("03-first.md", "04-second.md")), "sends A field to 04-second.md"),
        (legal + first, "lists A field twice"),
        (legal.replace(first, first.replace("[03-first.md]", "[04-second.md]")), "shows 04-second.md for A field and links 03-first.md"),
    ]
    failures = 0
    with tempfile.TemporaryDirectory() as scratch:
        root = Path(scratch)
        (root / FIELD_STUDY).mkdir(parents=True)
        (root / FIELD_LIST).parent.mkdir(parents=True)
        # A heading a level below a field's own is no field, so the list owes it no row.
        (root / FIELD_STUDY / "03-first.md").write_text("# Study. First\n\n## A field\n\nText.\n\n### A heading below it\n\nText.\n", encoding="utf-8")
        (root / FIELD_STUDY / "04-second.md").write_text("# Study. Second\n\n## Another | field\n\nText.\n", encoding="utf-8")
        # A heading in a file of the study that is no chain file is no field, so the list owes it no row.
        (root / FIELD_STUDY / "02-findings.md").write_text("# Study. Findings\n\n## What was found\n", encoding="utf-8")
        for text, needle in plants:
            (root / FIELD_LIST).write_text(text, encoding="utf-8")
            problems: list[str] = []
            check_fields(problems, root)
            if needle is None and problems:
                print(f"WRONG: a list that matches its study raised {problems[:2]}")
                failures += 1
            if needle is not None and not any(needle in p for p in problems):
                print(f"WRONG: a planted list did not raise {needle!r}; it raised {problems[:2]}")
                failures += 1
        (root / FIELD_LIST).unlink()
        absent: list[str] = []
        check_fields(absent, root)
        if not any("missing; the design style lists the fields" in p for p in absent):
            print("WRONG: a design style with no list of fields raised nothing")
            failures += 1
    return failures


def prove_red_exit() -> int:
    """A copy of this audit over a folder of the proof's own making names what each of its seven checks finds there and ends with a failing status, which is all a workflow reads of a run."""
    tree_name, tree_original, tree_copy = CARRIED_TREES[0]
    needles = (
        f"{BLOCKS[0][0]}: {BLOCKS[0][1][0]} is missing",
        f"carried {CARRIES[0][0]}: {CARRIES[0][1]} is missing",
        f"carried {tree_name}: {tree_copy}/0001-planted.md is missing",
        "actions/checkout@v4 is pinned by a name that can move",
        "README.md: the family has no landing page",
        f"{next(tool for tool in TOOLS if Path(tool).name != Path(__file__).name)}: named as a tool of the family, and missing",
        f"{FIELD_LIST}: missing",
    )
    planted = {
        f"scripts/{Path(__file__).name}": Path(__file__).read_bytes(),
        f"{tree_original}/0001-planted.md": b"# 0001. Planted\n",
        ".github/workflows/planted.yml": b"jobs:\n  planted:\n    steps:\n      - uses: actions/checkout@v4\n",
    }
    with tempfile.TemporaryDirectory() as scratch:
        for rel, data in planted.items():
            (Path(scratch) / rel).parent.mkdir(parents=True, exist_ok=True)
            (Path(scratch) / rel).write_bytes(data)
        # The interpreter is this one and the script is this file's own copy.
        done = subprocess.run([sys.executable, f"scripts/{Path(__file__).name}"], cwd=scratch, capture_output=True, text=True, encoding="utf-8", errors="replace", check=False)
    missed = [needle for needle in needles if needle not in done.stdout]
    if done.returncode == 1 and "Traceback" not in done.stderr and not missed and "problem(s). The family's shared law has drifted." in done.stdout:
        return 0
    print(f"WRONG: over a folder of the proof's own making, the run ended with status {done.returncode}, did not say {missed} and said {(done.stderr or done.stdout).strip()[-160:]!r}")
    return 1


def selftest() -> int:
    """Each of the seven rules fires on its planted defects, and a run that finds something ends with a failing status."""
    failures = prove_blocks() + prove_carries() + prove_carried_trees() + prove_action_pins() + prove_landing() + prove_tools() + prove_fields() + prove_red_exit()
    if failures:
        print(f"{failures} rule(s) did not fire.")
        return 1
    print("The family audit's rules fire on every planted defect.")
    return 0


def main() -> int:
    """Compare every copy of every shared block, hold the root's workflow to its pins, its landing page to its seats, its tools to UTF-8 and the design style's list of fields to the study, and report each divergence."""
    speak_utf8()
    if "--selftest" in sys.argv:
        return selftest()
    problems: list[str] = []
    check_blocks(problems, ROOT, BLOCKS)
    check_carries(problems, ROOT, CARRIES)
    check_carried_trees(problems, ROOT, CARRIED_TREES)
    check_action_pins(problems, ROOT)
    check_landing(problems, ROOT)
    check_tools(problems, ROOT, TOOLS)
    check_fields(problems, ROOT)

    for problem in problems:
        print(problem)
    if problems:
        print(f"\n{len(problems)} problem(s). The family's shared law has drifted.")
        return 1
    print("The family's shared law is one text and every carried copy matches its original.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
