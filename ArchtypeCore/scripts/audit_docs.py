"""Audit the tree against its own documentation and layout conventions.

A living document rots when a sentence that was true at writing stops being true after
reality moves through a path that never touches the file. The mechanical kinds of rot are
checked here, along with the shapes the rulebook fixes: budgets, the index contract over the
whole docs zone, names, the STATE schema, the version floor claims, the Python layout
conventions, the room every directory and root file has in the map or the baseline, the
coverage of the import graph the Dependency Rule contract runs over, the immutability of
records, the title beside every citation of one, the decidable half of the docstring
convention, and the commit every action a workflow uses is pinned to. Decision records are exempt from
the freshness rules because they describe the past, which does not rot; what is held about
them is that nobody rewrites the past.

Run with --selftest first on any change to this file, because a check that never fires and a
check that cannot fire look identical.
"""

import ast
import fnmatch
import importlib.machinery
import importlib.util
import io
import os
import posixpath
import re
import shutil
import subprocess
import sys
import tempfile
import tomllib
from collections.abc import Callable, Generator
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager, redirect_stdout
from datetime import date, datetime, timedelta
from functools import wraps
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

LIVING = [
    "AGENTS.md",
    "README.md",
    "STATE.md",
    "docs/ARCHITECTURE.md",
    "docs/BASELINE.md",
    "docs/CONVENTIONS.md",
    "docs/INVARIANTS.md",
    "docs/LIVING.md",
    "docs/PROSE.md",
    "docs/RECORDS.md",
]

# An entry older than this is expired and must be re-verified before anything relies on it.
HORIZON_DAYS = 90
# In-flight work that has not moved in this long is either finished or stalled, and Now is
# for neither; the shorter horizon is what makes the sweep mechanical where it can be.
NOW_HORIZON_DAYS = 30
# Now is for in-flight work only; past this many entries the section is accreting, not tracking.
NOW_CAP = 5
# A bounded document fails past this many words of prose, counted outside its tables and fenced blocks, because that
# is what a reader takes in whole; a register, the state file, the invariants ledger and a child's upstream file, grows
# by rows and is not measured, and README.md answers to the baseline's schema instead.
BUDGET_WORDS = 2000
UNBUDGETED = {"README.md", "STATE.md", "docs/INVARIANTS.md", "docs/UPSTREAM.md"}

BACKTICK = re.compile(r"`([^`\n]+)`")
LINK = re.compile(r"\[[^\]]*\]\(([^)\s]+)\)")
RECORD_NAME = re.compile(r"^\d{4}-[a-z0-9-]+\.md$")
DATED_RECORD_NAME = re.compile(r"^\d{4}-\d{2}-\d{2}-[a-z0-9-]+\.md$")
# The numbered record folders: decisions/, this project's own, and inherited/, the template's
# own carried whole in a project built from it, keeping the template's numbers so the two
# sequences never meet. A template has no inherited folder.
NUMBERED_RECORD_FOLDERS = ("decisions", "inherited")
# The upstream file a project built from the template carries: one Open section, entries dated by
# heading with a kind, a pin, and four labeled parts, expiring on the same horizon as STATE.
UPSTREAM_ENTRY = re.compile(r"^### (\d{4}-\d{2}-\d{2}) (.+)$", re.MULTILINE)
UPSTREAM_KIND = re.compile(r"^Kind: (improvement|defect)$", re.MULTILINE)
UPSTREAM_PIN = re.compile(r"^Pin: ([0-9a-f]{7,40})$", re.MULTILINE)
UPSTREAM_PARTS = ("**What it is", "**How the work surfaced it", "**Records checked")
UPSTREAM_WHY = ("**Why it is believed better", "**What was worked around")
UPSTREAM_ALIGNED = re.compile(r"^Aligned to .+ at (?:`?(?P<pin>[0-9a-f]{7,40})`?|the host's own commit)\.?$", re.MULTILINE)
# The leaks a tool can decide in an entry written to leave the repository: a URL, a web host, an email,
# a drive path and an absolute path under the usual roots. A name is review's. An email's host ends in a
# label of letters, as every top-level domain does, so a package written with its version, a name joined
# to dotted numbers by an at sign, is not read as one.
UPSTREAM_ADDRESS = re.compile(
    r"[a-z][a-z0-9+.-]*://|\bwww\.|[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)*\.[A-Za-z]{2,}(?![A-Za-z0-9-])"
    r"|(?<![A-Za-z0-9])[A-Za-z]:[\\/]|(?<![\w./-])/(?:home|Users|root|mnt|media|Volumes|private|run|srv|opt|var|tmp|etc)/"
)
FENCE = re.compile(r"```[^\n]*\n(.*?)```", re.DOTALL)
DOTTED_MODULE = re.compile(r"[a-z_][a-z0-9_]*(?:\.[a-z_][a-z0-9_]*)+")
TREE_FILE = re.compile(r"[A-Za-z0-9_\-]+(?:\.[A-Za-z0-9_\-]+)+")
SKIP_DIRS = {".git", "node_modules", "__pycache__", ".ruff_cache", ".venv", "dist", "build"}
# Only a claim with the trailing plus is a floor claim; a bare version mention could be
# talking about anything, and a check may never imply more than it decides.
FLOOR_CLAIM = re.compile(r"Python (\d+\.\d+)\+")
# A record's changed lines are read from the diff by hunk: after a hunk header every line that
# opens with a minus or a plus is a removed or an added line, whatever its content begins with,
# so a bullet edited inside a record counts like any other line; the +++ and --- file headers
# arrive before the first hunk and are never read as lines. Changed lines are judged in pairs: a
# Status line may move, and a link target may move to one that resolves, because a path points
# at the present while the record's words describe the past.
LINK_TARGET = re.compile(r"\]\(([^)\s]+)\)")
NUMPY_SECTION = re.compile(
    r"^[ \t]*(Parameters|Returns|Raises|Attributes|Yields|Warns|Notes|Usage|Examples|See Also|References)[ \t]*\n[ \t]*-{3,}[ \t]*$",
    re.MULTILINE,
)
TRIO = ("Parameters", "Returns", "Raises")
# This sentence dates the immutability rule's arrival in the tree's own history, so it is what
# the check searches for, never the function's name, which a child's past may already carry.
# Changing what the check covers changes this sentence, and the anchor moves forward with it.
IMMUTABILITY_SCOPE = "records held immutable on every line beyond their Status line and a link target repaired to resolve: every file below a subfolder of docs/"
# A queued, deferred, or blocked entry that stands unchanged for two horizons is a decision
# record trying to be born, and the file cannot show it, because a date is the entry's
# last-verified stamp rather than its birthday; so the age is read from history, from the first
# commit that carried the entry's text, and like every history-reading check this one binds
# from the arrival of its own scope sentence, counting no entry's age from before it.
STATE_AGE_SCOPE = "entries of Next, Deferred, and Blocked held to two horizons of unchanged text"
# An entry closes with its last-verified date, the one date the horizon reads and the one the age check strips to find
# the entry's text in history, so an entry dated anywhere else would read a stale date or look new at every re-dating.
STATE_TEXT = re.compile(r"\s*\((\d{4}-\d{2}-\d{2})\)\s*$")
# The schema's four sections in their order, each with the one line it holds alone when it holds no entry.
STATE_SECTIONS = {"Now": "- Nothing in flight.", "Next": "- Nothing queued.", "Deferred": "- Nothing deferred.", "Blocked": "- Nothing blocked."}
# A record's filename stays within this many characters, because the folders it lives under are
# deep and a Windows clone has a path limit; like every history-reading check, the cap binds from
# the arrival of its own scope sentence, so a record added in a commit before that arrival is
# never judged. Before means an earlier commit, never an earlier date, because two commits on
# one day are ordered by the history and not by the calendar.
RECORD_NAME_SCOPE = "record filenames held to seventy-two characters"
NAME_CAP = 72
# A link into a numbered record folder is a citation, and a citation carries the record's title
# in its paragraph, so the sentence stands without the click and cannot drift from what it cites.
RECORD_LINK = re.compile(r"(?:decisions|inherited|claims)/(\d{4})-[a-z0-9-]+\.md$")
# A record the inherited folder gains at a re-alignment is cited by a record of the project's
# own, the re-alignment's, which says what the rule did to the tree; reading a record is not
# applying it, and a rule with no check reaches the tree only through the hand that says what it
# did with it. The check decides the citation and review decides its honesty. Like every
# history-reading check it binds from the arrival of its own scope sentence, and the folder's
# first arrival, the adoption, is exempt, because the adoption record stands for it whole.
DISPOSITION_SCOPE = "records the inherited folder gained held to a citing record of the project's own"
INHERITED_CITATION = re.compile(r"inherited/(\d{4})-[a-z0-9-]+\.md")
# An arrow carried inside its style's repository is aligned at the host's own commit, its
# inherited folder moving with every landing under the family audit, so no re-alignment gains it
# a record and the disposition check does not apply there.
HOST_OWN_COMMIT = "at the host's own commit"
# A tracked file carries at most this many em dashes, because the plague arrives as clusters and a
# cluster is countable; the count runs here rather than in the workflow alone, so a tree with no
# remote is held to it. A file holding a NUL byte is binary and is not read for it.
EM_DASH_BUDGET = 2
EM_DASH = "\u2014".encode()
# A record over the budget admits no edit that could bring it under, so the count over records
# binds from the arrival of its own scope sentence like every history-reading check, and a record
# born before that arrival is never judged; every other tracked file can be edited and is held
# whatever its age. The inherited folder is counted where it was written.
EM_DASH_SCOPE = "records held to the em dash budget of two per file"
# Characters that change how text reads without being seen, the bidirectional controls, the zero-width
# spaces and joiners, the invisible operators and the byte-order mark; a tracked text file carries none.
INVISIBLE = re.compile("[\u200b-\u200f\u202a-\u202e\u2060-\u2064\u2066-\u2069\ufeff]")
# The vocabulary the prose law bans, advised and never gated, because an honest domain term
# reads the same as a tell; the workflow's list, moved here so a tree with no remote hears it.
VOCABULARY = re.compile(
    r"paradigm shift|game.changer|ever-evolving|cutting.edge|\bdelve|\btapestry\b|\bsupercharge|\btransformative\b"
    r"|\bmultifaceted\b|\bmeticulous\b|\bparamount\b|\bembark\b|it.s worth noting|at the end of the day"
    r"|in today.s world|let.s dive|going forward|a testament to|marks a pivotal|plays a vital role|experts agree"
    r"|studies show|widely regarded as"
    r"|\bTODO\b|\bFIXME\b|\bTBD\b|as an ai\b|as a language model|i hope this helps|certainly!",
    re.IGNORECASE,
)
# What the two advisories skip: the workflows, the prose law that lists the tells, and this
# script, which carries the list; a record is skipped by its depth under docs/.
VOCABULARY_SKIP = (".github/", "docs/PROSE.md", "scripts/audit_docs.py")
# A record cited by its number alone says nothing about whose sequence it belongs to, and in a project
# built from the style the same number names an inherited record and one of the project's own. A citation
# names its owner, the style's or this project's own, or stands inside a titled link, which the citation
# check holds; the files the vocabulary advisory skips are quoting ground here too.
BARE_CITATION = re.compile(r"(?<!\[)(?<!'s )(?<!inherited )(?<!own )\b(?:decision|record)s? (0\d{3})\b")
# A line that names the same record with its owner clears a bare mention on that line, so a form kept
# byte for byte, a serialized string compared as written, keeps its bytes and the comment beside it answers.
OWNED_CITATION = re.compile(r"(?:'s |inherited |own )(?:decision|record)s? (0\d{3})\b")
# A project kept inside this one, a folder below the root that carries a guide of its own, is governed by
# its own style and read by its own audit, so the checks that walk every tracked file stop at its folder.
# A guide with no audit beside it fails, because a file this audit leaves alone must be one another audit
# reads. The style's own folders hold documents and overlays and never a project, as the edition tool
# reads them.
GUIDE = "AGENTS.md"
NESTED_AUDITS = ("scripts/audit_docs.py", "scripts/audit-docs.mjs", "scripts/audit_inquiry.py")
STYLE_FOLDERS = ("docs/", "edition/")
# The invariants ledger's header row, the words a rung may be, and the shape of a holder: a tracked
# path in backticks with an optional quoted needle the file must contain, or the word review, which
# pairs only with the review rung. Every review row is advised on every run, so a claim nothing
# decides cannot hide behind a green; whether a row is honest stays with review.
INVARIANTS_HEADER = "| Claim | Held by | Rung |"
RUNGS = ("impossible", "generated cases", "listed cases", "advised", "review")
HOLDER = re.compile(r'^`([^`]+)`(?: "([^"]+)")?$')
# The audits are skipped as quoting ground, because they carry the banned-word list the vocabulary advisory reads.
CODESPELL_SKIP = ".git,node_modules,.hypothesis,__pycache__,dist,package-lock.json,*.svg,*.png,*.ico,*.woff,*.woff2,*.map,decisions,claims,reviews,inherited,mockServiceWorker.js,audit_docs.py,audit-docs.mjs,audit_inquiry.py"
# The spelling pass hands the tool the files git tracks by name, because a walk of the folder also reads
# whatever lies beside the tree, a saved log or a retained output, however large. One call takes paths up to
# this many characters, which stays under the shortest command line a system the family runs on allows.
SPELLING_BATCH = 7000
IGNORE_FILE = ".codespellignore"
# The dictionaries codespell reads: its two defaults and the British spellings read as misspellings of the
# American ones, because one variety holds across a tree.
CODESPELL_BUILTIN = "clear,rare,en-GB_to_en-US"
# A prose paragraph that names this many references or more is an enumeration wearing prose, a
# list or a table with its rows run together; measured over the family and over a project built
# from it, everything at this count was a schema stated as prose or a set of bindings, and
# everything argued sat well below it. Whether a given paragraph is one of those stays with
# review, so the count advises and never gates.
DENSE_PARAGRAPH = 8
REFERENCE = re.compile(r"`[^`\n]+`|\[[^\]]*\]\([^)\s]+\)")
NOT_PROSE = ("#", "- ", "* ", "|", ">")


# Questions about committed history have one answer for the life of a process, because nothing
# here commits: a plant writes a file or adds it to the index and history stays as it was. So
# these subcommands are asked once and remembered, and the selftest's runs stop repeating the
# same walks. A question that reads the working tree, the index or the refs, ls-files, diff,
# check-attr, for-each-ref, has one answer for the life of one run, because a run changes none
# of them and the plants change exactly them between runs; so it is remembered from the moment
# a run starts to the moment it ends and never across runs. A write, add, rm or branch, is not
# asked here. The proofs make each one through `refusal`, which remembers nothing and keeps what
# git said.
HISTORY_COMMANDS = ("log", "show", "rev-list", "rev-parse", "ls-tree")
HISTORY_ANSWERS: dict[tuple[str, ...], str] = {}
RUN_ANSWERS: dict[tuple[str, ...], str] | None = None


def memory_for(command: str) -> dict[tuple[str, ...], str] | None:
    """Where an answer to this subcommand is kept, the process's memory for history and the run's for the rest."""
    return HISTORY_ANSWERS if command in HISTORY_COMMANDS else RUN_ANSWERS


@contextmanager
def run_memory() -> Generator[None]:
    """The run's memory of the tree, open from here to the end of the block unless already open, and gone after."""
    global RUN_ANSWERS
    opened = RUN_ANSWERS is None
    if opened:
        RUN_ANSWERS = {}
    try:
        yield
    finally:
        if opened:
            RUN_ANSWERS = None


def git(*args: str, stdin: str = "") -> str:
    """One git call against the repository this file lives in; empty when git says no, and remembered for as long as the answer holds."""
    memory = memory_for(args[0]) if args else None
    key = (*args, stdin)
    if memory is not None and key in memory:
        return memory[key]
    # The arguments are this script's own constants and git is the tool the family runs on.
    done = subprocess.run(["git", *args], cwd=ROOT, input=stdin or None, capture_output=True, text=True, encoding="utf-8", errors="replace", check=False)  # noqa: S603, S607
    answer = done.stdout if done.returncode == 0 else ""
    if memory is not None:
        memory[key] = answer
    return answer


def tracked_files() -> list[str]:
    """Every tracked path, posix and relative to the root, so untracked local clutter never fires a check."""
    return [p for p in git("ls-files", "-z").split("\0") if p]


def nested_roots() -> list[str]:
    """The projects kept inside this one, each a folder below the root that carries a guide of its own, the outermost alone."""
    guides = [path for path in tracked_files() if path.endswith(f"/{GUIDE}") and not path.startswith(STYLE_FOLDERS)]
    roots = sorted(path[: -len(f"/{GUIDE}")] for path in guides)
    return [root for root in roots if not any(root.startswith(f"{other}/") for other in roots)]


def own_files() -> list[str]:
    """Every tracked path the prose checks read, the tree without the projects kept inside it, each of which its own audit reads."""
    nests = tuple(f"{root}/" for root in nested_roots())
    return [path for path in tracked_files() if not path.startswith(nests)]


def declared_generated() -> set[str]:
    """Every tracked path the attributes file declares linguist-generated, written by a machine and kept as it was written, so the prose law does not read it."""
    tracked = tracked_files()
    if not tracked:
        return set()
    fields = git("check-attr", "linguist-generated", "-z", "--stdin", stdin="\0".join(tracked)).split("\0")
    return {fields[i] for i in range(0, len(fields) - 2, 3) if fields[i + 2] in ("set", "true")}


def drawn_entries(text: str) -> set[str]:
    """Every name drawn in a document's tree diagrams, directories without their trailing slash."""
    names: set[str] = set()
    for fence in FENCE.finditer(text):
        block = fence.group(1)
        if "──" not in block:
            continue
        for raw in block.splitlines():
            entry = raw.split("#", 1)[0].strip(" │├└─\t").rstrip("/")
            if entry:
                names.add(entry)
    return names


def repo_relative(token: str) -> str:
    """A backticked token as a path from the root, a leading ./ or / dropped and nothing else touched.

    Stripping the characters . and / one by one also ate the dot of a dot-rooted path, so nothing
    under .github/ or any other dot folder was ever judged.
    """
    return token[2:] if token.startswith("./") else token.lstrip("/")


# A file no tree holds, which git is asked about in place of a folder named with its slash. A path asked with its
# slash has nothing after the slash, and git takes a blank line of an ignore file that carries carriage returns
# for a pattern that matches exactly that, so in such a checkout every folder named with its slash read as
# ignored. A file in the folder has a name after the slash, which a blank line does not match, and a pattern
# that covers the folder covers the file in it. The name carries no dot, so a pattern for an extension leaves it
# alone.
ASKED_FILE = "asked-of-the-ignore-file-and-never-written"


def asked(rel: str) -> str:
    """The path git is asked about for a token, the token itself or, for a folder named with its slash, a file in that folder."""
    return rel + ASKED_FILE if rel.endswith("/") else rel


def ignored(token: str) -> bool:
    """Whether git ignores the path a token names, a folder named with its slash being judged by a file in it, which a pattern for the folder covers and a blank line never does.

    An ignored path is by declaration not part of the tree, so a living document naming one claims
    nothing the tree can be held to, whatever happens to exist on the machine the audit runs on.
    """
    # The token comes from a tracked document and git is the tool the family runs on. A path git refuses to
    # judge, one beyond a symbolic link, is judged by the nearest ancestor git answers for, because the ignore
    # file that covers the link covers everything reached through it.
    rel = repo_relative(token)
    while rel:
        done = subprocess.run(["git", "check-ignore", "-q", "--", asked(rel)], cwd=ROOT, capture_output=True, check=False)  # noqa: S603, S607
        if done.returncode in (0, 1):
            return done.returncode == 0
        rel = rel.rstrip("/").rpartition("/")[0]
    return False


def looks_like_path(token: str) -> bool:
    """Whether a backticked token is claiming to be a repository path."""
    if "/" not in token or " " in token:
        return False
    if any(ch in token for ch in "<>*{}$|\\=\"'"):
        return False
    if "://" in token or token.startswith(("http", "-", "@")):
        return False
    # Only claims rooted in something that exists at the repository root are checked;
    # a first segment the root does not know is prose, not a path (media types, examples).
    first = repo_relative(token).split("/")[0]
    return (ROOT / first).exists()


def repo_basenames() -> set[str]:
    """Every file basename in the tree, for verifying names drawn in tree diagrams."""
    names: set[str] = set()
    for p in ROOT.rglob("*"):
        if any(part in SKIP_DIRS for part in p.parts):
            continue
        if p.is_file():
            names.add(p.name)
    return names


def python_roots() -> list[Path]:
    """The package trees whose layout conventions the audit holds, found by shape."""
    if (ROOT / "app").is_dir():
        return [ROOT / "app"]
    src = ROOT / "src"
    if src.is_dir():
        return [p for p in src.iterdir() if p.is_dir() and not p.name.startswith(".")]
    return []


def first_commit(needle: str, path: str) -> str | None:
    """The first commit whose diff of the path carries the needle, or None."""
    found = git("log", "--reverse", "--format=%H", "-S", needle, "--", path).split("\n")[0].strip()
    return found or None


def commit_date(commit: str) -> date:
    """The committer date of one commit."""
    return date.fromisoformat(git("show", "-s", "--format=%cs", commit).strip())


def is_before(commit: str, other: str) -> bool:
    """Whether the first commit is a proper ancestor of the second, which is what before means in a history, read off one listing of the second's ancestors."""
    return bool(other) and commit != other and commit in git("rev-list", other).split()


def added_commits(prefix: str) -> dict[str, str]:
    """The commit that first added each tracked file under the prefix, from one walk of history."""
    commits: dict[str, str] = {}
    current: str | None = None
    # Names in the log are relative to the repository top, while this audit may run from a folder
    # below it, so the folder prefix is stripped before the names are compared.
    top_prefix = git("rev-parse", "--show-prefix").strip()
    log = git("log", "--reverse", "--no-renames", "--diff-filter=A", "--format=@@%H", "--name-only", "--", prefix)
    for line in log.split("\n"):
        if line.startswith("@@"):
            current = line[2:].strip()
        elif line and current is not None:
            commits.setdefault(line.removeprefix(top_prefix), current)
    return commits


def check_record_names(problems: list[str]) -> None:
    """Records written after the cap arrived keep their filenames within it; carried folders are exempt."""
    docs = ROOT / "docs"
    if not docs.is_dir():
        return
    arrival = first_commit(RECORD_NAME_SCOPE, "scripts/audit_docs.py")
    added = added_commits("docs")
    for path in sorted(docs.rglob("*.md")):
        rel = path.relative_to(ROOT).as_posix()
        if rel.count("/") < 2 or rel.startswith("docs/inherited/"):
            continue
        if len(path.name) <= NAME_CAP:
            continue
        born = added.get(rel)
        judged = born is None or (arrival is not None and not is_before(born, arrival))
        if judged:
            problems.append(
                f"{rel}: filename is {len(path.name)} characters, the cap is {NAME_CAP}; "
                "a title is short, and the folders above it are not"
            )


def aligned_at_host() -> bool:
    """Whether the upstream file aligns this tree at the host's own commit, as an arrow carried inside its style's repository is."""
    upstream = ROOT / "docs/UPSTREAM.md"
    return upstream.exists() and HOST_OWN_COMMIT in upstream.read_text(encoding="utf-8", errors="replace")


def check_dispositions(problems: list[str]) -> None:
    """Every record the inherited folder gained after adoption is cited by a record of the project's own."""
    inherited = ROOT / "docs/inherited"
    if not inherited.is_dir() or aligned_at_host() or not git("ls-tree", "-r", "--name-only", "HEAD", "--", "docs/inherited").strip():
        return
    cited: set[str] = set()
    for record in (ROOT / "docs/decisions").glob("*.md"):
        cited.update(INHERITED_CITATION.findall(record.read_text(encoding="utf-8", errors="replace")))
    uncited = [p for p in sorted(inherited.glob("*.md")) if RECORD_NAME.match(p.name) and p.name[:4] not in cited]
    if not uncited:
        return
    arrival = first_commit(DISPOSITION_SCOPE, "scripts/audit_docs.py")
    added = added_commits("docs/inherited")
    adoption = git("log", "--reverse", "--format=%H", "--diff-filter=A", "--", "docs/inherited").split("\n")[0].strip()
    for path in uncited:
        born = added.get(f"docs/inherited/{path.name}")
        if born == adoption or (born is not None and (arrival is None or is_before(born, arrival))):
            continue
        problems.append(
            f"docs/inherited/{path.name}: gained by a re-alignment and cited by no record of this project's own;"
            " the re-alignment's record names each record the folder gained with what it bound and what changed,"
            " or that it bound nothing and why"
        )


def record_body(text: str) -> str:
    """A record's text beyond its heading and its Status line, the two lines a copy under another number changes."""
    lines = text.replace("\r\n", "\n").strip().split("\n")
    return "\n".join(line for line in lines[1:] if not line.startswith("Status: ")).strip()


def check_template_copies(problems: list[str]) -> None:
    """No record of the project's own is an inherited record's body under another number."""
    inherited = ROOT / "docs/inherited"
    decisions = ROOT / "docs/decisions"
    if not inherited.is_dir() or not decisions.is_dir():
        return
    bodies = {record_body(p.read_text(encoding="utf-8", errors="replace")): p.name for p in inherited.glob("*.md")}
    for own in sorted(decisions.glob("*.md")):
        twin = bodies.get(record_body(own.read_text(encoding="utf-8", errors="replace")))
        if twin is not None:
            problems.append(
                f"docs/decisions/{own.name}: is the template's record docs/inherited/{twin} under this project's number;"
                " docs/decisions/ holds the project's own decisions and nothing else, so delete it, the inherited folder carries it"
            )


def is_record(rel: str) -> bool:
    """Whether a tracked path is a record, a file below a subfolder of docs/, which immutability keeps from being edited."""
    return rel.startswith("docs/") and rel.count("/") >= 2


def judged_for_dashes(rel: str, born: str | None, arrival: str | None) -> bool:
    """Whether a file's count is judged, which every editable file's is and a record's only when born in the commit that brought the scope or after it."""
    if not is_record(rel):
        return True
    return born is None or (arrival is not None and not is_before(born, arrival))


def check_em_dashes(problems: list[str]) -> None:
    """Every tracked text file stays within the em dash budget, a record from the rule's arrival on, since a record admits no edit that could bring it under."""
    over: list[tuple[str, int]] = []
    declared = declared_generated()
    for rel in own_files():
        path = ROOT / rel
        if rel.startswith("docs/inherited/") or rel in declared or not path.is_file():
            continue
        data = path.read_bytes()
        if b"\0" not in data and data.count(EM_DASH) > EM_DASH_BUDGET:
            over.append((rel, data.count(EM_DASH)))
    if not over:
        return
    arrival = first_commit(EM_DASH_SCOPE, "scripts/audit_docs.py")
    added = added_commits("docs")
    for rel, count in over:
        if judged_for_dashes(rel, added.get(rel), arrival):
            problems.append(
                f"{rel} carries {count} em dashes; the budget is {EM_DASH_BUDGET} per file, and a file a machine wrote"
                " and the tree keeps as written is declared linguist-generated in .gitattributes"
            )


def check_invisible(problems: list[str]) -> None:
    """No tracked text file carries an invisible character, because what a reader cannot see still changes what a compiler, a reviewer or a model reads; a generated file is kept as written."""
    declared = declared_generated()
    for rel in own_files():
        path = ROOT / rel
        if rel.startswith("docs/inherited/") or rel in declared or not path.is_file():
            continue
        data = path.read_bytes()
        if b"\0" in data:
            continue
        text = data.decode("utf-8", errors="replace")
        hit = INVISIBLE.search(text)
        if hit:
            line = text.count("\n", 0, hit.start()) + 1
            problems.append(f"{rel}:{line}: carries U+{ord(hit.group()):04X}, an invisible character; a tracked file carries nothing a reader cannot see")


# The words of the finding for a tracked text file that holds a byte outside UTF-8, which the proof of the rule reads back.
FOREIGN_BYTE = (
    "holds a byte that is no UTF-8; a tracked text file is UTF-8, so save the file again as UTF-8, or declare it"
    " linguist-generated in .gitattributes where a machine wrote it and the tree keeps it as written"
)


def foreign_line(data: bytes) -> int:
    """The line of the first byte outside UTF-8 in a file's bytes, or zero when every byte is UTF-8."""
    try:
        data.decode("utf-8")
    except UnicodeDecodeError as error:
        return data.count(b"\n", 0, error.start) + 1
    return 0


def check_encoding(problems: list[str]) -> None:
    """Every tracked text file is UTF-8, because every check reads a file's text as UTF-8 and a byte outside it reaches each reader as something its writer never wrote; a generated file is kept as written."""
    declared = declared_generated()
    for rel in own_files():
        path = ROOT / rel
        if rel.startswith("docs/inherited/") or rel in declared or not path.is_file():
            continue
        data = path.read_bytes()
        if b"\0" in data:
            continue
        line = foreign_line(data)
        if line:
            problems.append(f"{rel}:{line}: {FOREIGN_BYTE}")


def invariant_rows(text: str) -> list[tuple[int, list[str]]] | None:
    """Every row of the ledger's table after its header, as the line number and its cells, or None without the header."""
    lines = text.split("\n")
    if INVARIANTS_HEADER not in lines:
        return None
    start = lines.index(INVARIANTS_HEADER)
    rows: list[tuple[int, list[str]]] = []
    for index in range(start + 2, len(lines)):
        if not lines[index].startswith("|"):
            break
        rows.append((index + 1, [cell.strip() for cell in lines[index].strip().strip("|").split("|")]))
    return rows


def check_holder(problems: list[str], where: str, holder: str, tracked: set[str]) -> None:
    """A holder is a tracked path that contains its needle, where one is given."""
    match = HOLDER.match(holder)
    if match is None:
        problems.append(f"{where}: a holder is a tracked path in backticks, with a quoted needle where the file holds more than one thing, or the word review")
    elif match.group(1) not in tracked:
        problems.append(f"{where}: holder {match.group(1)} is not a tracked file")
    elif match.group(2) is not None and match.group(2) not in (ROOT / match.group(1)).read_text(encoding="utf-8", errors="replace"):
        problems.append(f"{where}: holder {match.group(1)} does not contain {match.group(2)!r}")


def check_invariant_row(problems: list[str], advice: list[str], where: str, cells: list[str], tracked: set[str]) -> None:
    """One row holds three cells, a rung from the list, review paired with review, and a holder in the tree."""
    if len(cells) != 3 or not all(cells):
        problems.append(f"{where}: a row is a claim, a holder, and a rung, three cells and none empty")
        return
    claim, holder, rung = cells
    if rung not in RUNGS:
        problems.append(f"{where}: rung {rung!r} is not one of {', '.join(RUNGS)}")
    if holder == "review":
        advice.append(f"{where}: held by review alone, so nothing decides it; {claim}")
        if rung != "review":
            problems.append(f"{where}: a holder of review pairs only with the rung review")
        return
    if rung == "review":
        problems.append(f"{where}: the rung review pairs only with a holder of review")
    check_holder(problems, where, holder, tracked)


def check_invariants(problems: list[str], advice: list[str]) -> None:
    """Every row of the invariants ledger names a holder in the tree and a rung from the list, and every review row is advised."""
    ledger = ROOT / "docs/INVARIANTS.md"
    if not ledger.exists():
        return
    rows = invariant_rows(ledger.read_text(encoding="utf-8", errors="replace"))
    if rows is None:
        problems.append(f"docs/INVARIANTS.md: no table under the header {INVARIANTS_HEADER}")
        return
    tracked = set(tracked_files())
    for line, cells in rows:
        check_invariant_row(problems, advice, f"docs/INVARIANTS.md:{line}", cells, tracked)


def check_record_links(problems: list[str]) -> None:
    """Every relative link in a record of the project's own resolves; the inherited folder is checked where it was written."""
    docs = ROOT / "docs"
    if not docs.is_dir():
        return
    for path in sorted(docs.rglob("*.md")):
        rel = path.relative_to(ROOT).as_posix()
        if rel.count("/") < 2 or rel.startswith("docs/inherited/"):
            continue
        check_links(problems, rel, path, path.read_text(encoding="utf-8", errors="replace"))


SPLICE = re.compile(r"(?:^|(?<=[.!?] )|(?<=\*\* ))([^.!?:*]{0,400}?): (?=[a-z])")


def landing_base() -> str | None:
    """The ref a record counts as landed against: main, or the remote's main where the checkout has no local one."""
    for ref in ("main", "origin/main"):
        if git("rev-parse", "--verify", "--quiet", ref).strip():
            return ref
    return None


def unlanded_records() -> list[str]:
    """Records of the project's own that main does not hold yet: new or changed in the working tree, or in commits main lacks."""
    prefix = git("rev-parse", "--show-prefix").strip()
    paths = set(git("diff", "--name-only", "--relative", "HEAD").split("\n"))
    paths |= set(git("ls-files", "--others", "--exclude-standard").split("\n"))
    base = landing_base()
    if base is not None:
        for top in git("log", "--name-only", "--format=", f"{base}..HEAD").split("\n"):
            if top.startswith(prefix):
                paths.add(top[len(prefix):])
    return sorted(p for p in paths if p and is_record(p) and not p.startswith("docs/inherited/") and (ROOT / p).is_file())


def prose_blocks(text: str) -> list[list[tuple[int, str]]]:
    """The prose of a record as blocks of numbered lines, a block ending at a blank line, a heading, a table row, a fence or a list marker."""
    blocks: list[list[tuple[int, str]]] = []
    fence = False
    for number, line in enumerate(text.splitlines(), 1):
        if line.startswith("```"):
            fence = not fence
        elif fence or not line.strip() or line.startswith(("#", "|", "Status:", "Date:")):
            blocks.append([])
        elif line.startswith(("- ", "* ")) or not blocks:
            blocks.append([(number, line)])
        else:
            blocks[-1].append((number, line))
    return [block for block in blocks if block]


def splice_candidates(text: str) -> list[tuple[int, str]]:
    """Each colon in a record's prose that closes a clause of three words or more and opens a lowercase one, with the colon's line and its clause.

    A block's lines are joined before matching, because a wrapped line can carry the colon while the
    line above carries the clause, and a rule that read one line at a time passed exactly that shape.
    A list marker is not a word, so the marker the block splitter starts a block at is dropped before
    the clause is counted, and a two-word label behind it stays a label.
    """
    found: list[tuple[int, str]] = []
    for block in prose_blocks(text):
        starts: list[int] = []
        joined = ""
        for _, line in block:
            starts.append(len(joined))
            joined += BACKTICK.sub(" ", line[2:] if line.startswith(("- ", "* ")) else line) + " "
        for match in SPLICE.finditer(joined):
            if len(match.group(1).split()) >= 3:
                colon = match.end() - 2
                number = block[max(i for i, start in enumerate(starts) if start <= colon)][0]
                found.append((number, match.group(1).strip()[-40:]))
    return found


def advise_splices(advice: list[str]) -> None:
    """A colon opening a lowercase clause in a record main does not hold yet, advised and never gated.

    A list colon and a spliced one look alike to a machine, so the verdict is the writer's, and the
    advisory falls silent once the record has landed, because a defect found in a merged record stays.
    """
    for rel in unlanded_records():
        for number, clause in splice_candidates((ROOT / rel).read_text(encoding="utf-8", errors="replace")):
            advice.append(
                f"{rel}:{number}: the colon after {clause!r} opens a lowercase clause;"
                " a list, a quote or a label keeps its colon, and a spliced clause becomes two sentences"
            )


def advise_vocabulary(advice: list[str]) -> None:
    """The prose law's banned vocabulary in living prose and code, advised because an honest term reads like a tell; a declared generated file is a machine's words and is left alone."""
    generated = declared_generated()
    for rel in own_files():
        path = ROOT / rel
        if rel in generated or rel.startswith(VOCABULARY_SKIP) or (rel.startswith("docs/") and rel.count("/") >= 2) or not path.is_file():
            continue
        data = path.read_bytes()
        if b"\0" in data:
            continue
        for number, line in enumerate(data.decode("utf-8", errors="replace").splitlines(), 1):
            hit = VOCABULARY.search(line)
            if hit:
                advice.append(f"{rel}:{number}: inflated vocabulary or weasel attribution, {hit.group(0)!r}; the verdict is review's")


def check_bare_citations(problems: list[str]) -> None:
    """No living document or tracked configuration cites a record by its number alone; a declared generated file is left alone."""
    generated = declared_generated()
    for rel in own_files():
        path = ROOT / rel
        if rel in generated or rel.startswith(VOCABULARY_SKIP) or (rel.startswith("docs/") and rel.count("/") >= 2) or not path.is_file():
            continue
        data = path.read_bytes()
        if b"\0" in data:
            continue
        for number, line in enumerate(data.decode("utf-8", errors="replace").splitlines(), 1):
            owned = set(OWNED_CITATION.findall(line))
            problems.extend(
                f"{rel}:{number}: cites record {hit.group(1)} by bare number; name whose record it is, the style's or this project's own, and its title"
                for hit in BARE_CITATION.finditer(line)
                if hit.group(1) not in owned
            )


# A workflow's comment, from a number sign at the line's start or after a space to the line's end, which names
# nothing a runner reads, and the words of the finding for a folder no workflow names.
WORKFLOW_COMMENT = re.compile(r"(?:^|\s)#.*$")
UNNAMED = "no workflow at the repository's root names this folder by its whole path outside a comment"


def workflow_texts(top: Path) -> list[str]:
    """The text of every workflow in the folder at a repository's top, the one place a hosted runner reads them, in name order."""
    folder = top / ".github/workflows"
    if not folder.is_dir():
        return []
    return [path.read_text(encoding="utf-8", errors="replace") for path in sorted(folder.iterdir()) if path.suffix in (".yml", ".yaml") and path.is_file()]


def names_folder(workflow: str, folder: str) -> bool:
    """Whether a workflow names a folder outside a comment, as a whole path and never as a piece of a longer name."""
    named = re.compile(rf"(?<![\w.-]){re.escape(folder)}(?![\w.-])")
    return any(named.search(WORKFLOW_COMMENT.sub("", line)) for line in workflow.split("\n"))


def unnamed_folders(folders: list[str]) -> list[str]:
    """The folders no workflow at the repository's top names, each a project whose gate then runs nowhere."""
    top = git("rev-parse", "--show-toplevel").strip()
    workflows = workflow_texts(Path(top)) if folders and top else []
    return [folder for folder in folders if not any(names_folder(workflow, folder) for workflow in workflows)]


def check_nested(problems: list[str]) -> None:
    """Every project kept inside this one carries a docs audit of its own and is named by a workflow of the repository, so its files are read and its gate runs somewhere."""
    tracked = set(tracked_files())
    roots = nested_roots()
    problems.extend(
        f"{root}/: carries a guide of its own and no docs audit, so no audit reads it; adopt a style in the folder, whose audit comes with it, or remove the guide, which returns the folder to this project"
        for root in roots
        if not any(f"{root}/{audit}" in tracked for audit in NESTED_AUDITS)
    )
    problems.extend(f"{root}/: {UNNAMED}, so the gate of the project kept in it runs nowhere; add steps to a workflow at the repository's root that run its guide's commands in this folder" for root in unnamed_folders(roots))


# A suite replaces a collaborator only at a declared seam, by a hand-written fake, so nothing tracked under tests/
# patches a module's internals. The check stood in the workflow, which runs only where the tree is a repository's
# root and the repository names a remote, and stands here so every run of the gate's Docs command holds it.
SEAMS = re.compile(r"monkeypatch|unittest\.mock|mock\.patch|MonkeyPatch")


def check_seams(problems: list[str]) -> None:
    """No tracked file in a folder named tests, the root's or one an engine carries, replaces a collaborator by patching a module, because a test bound to an implementation voids the substitution a seam provides."""
    for rel in own_files():
        path = ROOT / rel
        if "tests" not in rel.split("/")[:-1] or not path.is_file():
            continue
        data = path.read_bytes()
        if b"\0" in data:
            continue
        for number, line in enumerate(data.decode("utf-8", errors="replace").splitlines(), 1):
            hit = SEAMS.search(line)
            if hit:
                problems.append(f"{rel}:{number}: patches a module with {hit.group(0)!r}; module mocking is banned, so substitute only at a declared seam")


def spelling_paths(tracked: set[str]) -> list[str]:
    """The tracked paths the spelling pass reads, in order: a file that stands in the tree, no part of its path hidden or named in the skip list, since the tool applies both rules on a walk and neither to a file it is handed."""
    skip = CODESPELL_SKIP.split(",")
    return sorted(
        path for path in tracked
        if (ROOT / path).is_file() and not any(part.startswith(".") or any(fnmatch.fnmatch(part, glob) for glob in skip) for part in path.split("/"))
    )


def spelling_batches(paths: list[str], limit: int) -> list[list[str]]:
    """The paths in their order, cut into runs whose names together stay within the limit, a path longer than the limit standing alone."""
    batches: list[list[str]] = []
    size = 0
    for path in paths:
        if not batches or size + len(path) + 1 > limit:
            batches.append([])
            size = 0
        batches[-1].append(path)
        size += len(path) + 1
    return batches


def advise_spelling(advice: list[str], limit: int = SPELLING_BATCH) -> None:
    """Misspellings in the files git tracks and no other, advised where codespell is installed and named as not run elsewhere; the tool is handed those files by name, a bounded run at a time, so nothing beside the tree is read.

    The pass spawns a process for each run of paths, so it runs once per audit command rather than with the
    checks the proofs repeat forty times, and its proof calls it directly. A limit past the pass's own is
    refused, because a run that long is one the pass never makes and one a system may refuse to start.
    """
    if limit > SPELLING_BATCH:
        raise ValueError(f"a run of {limit} characters is longer than the {SPELLING_BATCH} the spelling pass allows itself")
    tool = shutil.which("codespell")
    if tool is None:
        return
    # The tool is a development dependency of the seat, and the arguments are this script's own constants,
    # the project's own list of terms, which lives beside the check and is never recopied, and paths git tracks.
    own_terms = ["--ignore-words", IGNORE_FILE] if (ROOT / IGNORE_FILE).is_file() else []
    for batch in spelling_batches(spelling_paths(set(own_files()) - declared_generated()), limit):
        done = subprocess.run([tool, "--builtin", CODESPELL_BUILTIN, *own_terms, *batch], cwd=ROOT, capture_output=True, text=True, encoding="utf-8", errors="replace", check=False)  # noqa: S603
        advice.extend(
            f"{line.strip()}; correct it, or name a real term of the domain in {IGNORE_FILE}, one word per line"
            for line in done.stdout.splitlines()
            if line.strip()
        )


def local_main() -> bool:
    """Whether the tree has a local branch named main, which the stale-branch check reads against."""
    return bool(git("rev-parse", "--verify", "--quiet", "refs/heads/main").strip())


def check_stale_branches(problems: list[str]) -> None:
    """No local branch beside main and the ones checked out is already merged into main, or a landed branch outlives its landing."""
    if not local_main():
        return
    for line in git("for-each-ref", "--format=%(refname:short)%09%(worktreepath)", "refs/heads/").splitlines():
        name, _, worktree = line.partition("\t")
        if not name or name == "main" or worktree:
            continue
        if git("rev-list", "--count", f"main..{name}").strip() == "0":
            problems.append(
                f"branch {name} is already merged into main and still exists;"
                " a landed branch is deleted in the push that moves main, and a local one goes with it"
            )


def declared_names() -> str:
    """The project file and every source file as one text, where a dotted name may be declared rather than claimed.

    Dotted names declared in pyproject.toml or in the code itself (entry-point groups,
    contract layers) are not module claims, and their own readers verify the real ones.
    """
    pyproject = ROOT / "pyproject.toml"
    declared = pyproject.read_text(encoding="utf-8", errors="replace") if pyproject.exists() else ""
    for source in ROOT.rglob("*.py"):
        if not any(part in SKIP_DIRS for part in source.parts):
            declared += source.read_text(encoding="utf-8", errors="replace")
    return declared


def missing_module(token: str) -> bool:
    """Whether a dotted name under one of the Python roots names no module or package on disk."""
    for root in python_roots():
        if token.split(".")[0] != root.name:
            continue
        module_path = root.parent.joinpath(*token.split("."))
        if not (module_path.is_dir() or module_path.with_suffix(".py").exists()):
            return True
    return False


def prose_words(text: str) -> int:
    """The words of a document outside its tables and fenced blocks, the measure its budget is held to."""
    words = 0
    fenced = False
    for line in text.split("\n"):
        if line.startswith("```"):
            fenced = not fenced
            continue
        if fenced or line.startswith("|"):
            continue
        words += len(line.split())
    return words


def check_budget(problems: list[str], rel: str, text: str) -> None:
    """A bounded document stays within the word budget; a register and the README are not measured."""
    if rel in UNBUDGETED:
        return
    words = prose_words(text)
    if words > BUDGET_WORDS:
        problems.append(f"{rel}: {words} words of prose against the {BUDGET_WORDS}-word budget; split by fission")


def check_backticked_claims(problems: list[str], rel: str, text: str, declared: str) -> None:
    """Every backticked path exists and every backticked module under a root is on disk."""
    for match in BACKTICK.finditer(text):
        token = match.group(1).strip()
        if looks_like_path(token) and not (ROOT / repo_relative(token).rstrip("/")).exists() and not ignored(token):
            line = text.count("\n", 0, match.start()) + 1
            problems.append(f"{rel}:{line}: names `{token}`, which does not exist")
        elif DOTTED_MODULE.fullmatch(token) and token not in declared and missing_module(token):
            line = text.count("\n", 0, match.start()) + 1
            problems.append(f"{rel}:{line}: names the module `{token}`, which does not exist")


def check_tree_diagrams(problems: list[str], rel: str, text: str, basenames: set[str]) -> None:
    """Every file a tree diagram draws exists somewhere in the repository."""
    for fence in FENCE.finditer(text):
        block = fence.group(1)
        if "──" not in block:
            continue
        block_line = text.count("\n", 0, fence.start()) + 1
        for offset, raw in enumerate(block.splitlines()):
            entry = raw.split("#", 1)[0].strip(" │├└─\t").rstrip("/")
            if entry and TREE_FILE.fullmatch(entry) and entry not in basenames:
                problems.append(
                    f"{rel}:{block_line + offset + 1}: the tree names {entry}, "
                    f"which exists nowhere in this repository"
                )


def check_links(problems: list[str], rel: str, doc: Path, text: str) -> None:
    """Every relative link in the prose resolves.

    Links inside inline code spans are schema examples, not claims; the spans are blanked
    with same-length padding so reported line numbers stay true.
    """
    prose = BACKTICK.sub(lambda m: " " * len(m.group(0)), text)
    for match in LINK.finditer(prose):
        target = match.group(1)
        if target.startswith(("http://", "https://", "#", "mailto:")):
            continue
        resolved = (doc.parent / target.split("#", 1)[0]).resolve()
        if not resolved.exists():
            line = prose.count("\n", 0, match.start()) + 1
            problems.append(f"{rel}:{line}: links to {target}, which does not resolve")


def prose_paragraphs(text: str) -> list[tuple[int, str]]:
    """Every prose paragraph with the line it starts on; fences, headings, list items, table rows, and quotes are not prose."""
    paragraphs: list[tuple[int, str]] = []
    buffer: list[str] = []
    start = 0
    in_fence = False
    for number, line in enumerate(text.split("\n"), 1):
        if line.startswith("```"):
            in_fence = not in_fence
            continue
        if in_fence or not line.strip() or line.lstrip().startswith(NOT_PROSE) or re.match(r"^\s*\d+\.\s", line):
            if buffer:
                paragraphs.append((start, " ".join(buffer)))
                buffer = []
            continue
        start = start if buffer else number
        buffer.append(line.strip())
    if buffer:
        paragraphs.append((start, " ".join(buffer)))
    return paragraphs


def advise_dense_paragraphs(advice: list[str], rel: str, text: str) -> None:
    """A prose paragraph naming eight or more references is advised to become a list or a table; the facts stay, the shape changes."""
    for line, paragraph in prose_paragraphs(text):
        count = len(REFERENCE.findall(paragraph))
        if count >= DENSE_PARAGRAPH:
            advice.append(
                f"{rel}:{line}: this paragraph names {count} references; a list or a table shows them, a paragraph argues, "
                "and every fact it holds survives the move"
            )


def unlisted_documents() -> list[str]:
    """Every flat document under docs/ that the list of living documents does not name, a living document all the same, enumerated so that one added there is held without being listed."""
    return [f"docs/{f.name}" for f in sorted((ROOT / "docs").glob("*.md")) if f"docs/{f.name}" not in LIVING]


def advise_forms(advice: list[str]) -> None:
    """The form advisory over every living document, the spine and the flat documents under docs/."""
    for rel in [*LIVING, *unlisted_documents()]:
        path = ROOT / rel
        if path.exists():
            advise_dense_paragraphs(advice, rel, path.read_text(encoding="utf-8", errors="replace"))


def record_title(record: Path) -> str | None:
    """The title a record's heading states, after its number, or None where the heading is not in the form."""
    first = record.read_text(encoding="utf-8", errors="replace").split("\n", 1)[0].strip()
    if not first.startswith("# ") or ". " not in first:
        return None
    return first.split(". ", 1)[1].strip()


def check_record_citations(problems: list[str], rel: str, doc: Path, text: str) -> None:
    """Every link to a record carries the record's title in the same paragraph, so the sentence stands without the click."""
    for paragraph in re.split(r"\n\s*\n", text):
        for match in LINK.finditer(paragraph):
            target = match.group(1).split("#", 1)[0]
            record = doc.parent / target
            if not RECORD_LINK.search(target) or not record.exists():
                continue
            title = record_title(record)
            if title is None or title in paragraph:
                continue
            line = text.count("\n", 0, text.find(match.group(0))) + 1
            problems.append(f"{rel}:{line}: cites {record.name[:4]} without its title; a citation carries the number and the title, {title}")


def standing_days(raw: str, binding: str, today: date) -> int:
    """How long a queued entry has stood unchanged, counted from the binding commit or the entry's own, whichever is later."""
    born = first_commit(STATE_TEXT.sub("", raw).strip(), "STATE.md")
    start = None if born is None else commit_date(binding if is_before(born, binding) else born)
    return (today - start).days if start is not None else 0


def state_sections(problems: list[str], text: str) -> dict[str, list[tuple[int, str]]]:
    """Each section's lines with their numbers, every line above the sections but the title reported where it stands."""
    held: dict[str, list[tuple[int, str]]] = {}
    section: str | None = None
    titled = False
    for line_no, raw in enumerate(text.split("\n"), 1):
        if not raw.strip():
            continue
        if raw.startswith("## "):
            section = raw[3:].strip()
            held.setdefault(section, [])
        elif section is not None:
            held[section].append((line_no, raw))
        elif raw.startswith("# ") and not titled:
            titled = True
        else:
            problems.append(f"STATE.md:{line_no}: stands above the sections, where the schema holds the title alone")
    return held


def check_state_line(problems: list[str], section: str, line: tuple[int, str], alone: bool) -> None:
    """One line of a section, an entry closed by its date or the section's empty line standing alone."""
    line_no, raw = line
    empty = STATE_SECTIONS[section]
    if raw == empty:
        if not alone:
            problems.append(f"STATE.md:{line_no}: says {empty} beside other lines in {section}")
    elif not raw.startswith("- "):
        problems.append(f"STATE.md:{line_no}: is not an entry; a section holds one-line entries or its empty line alone")
    elif not STATE_TEXT.search(raw):
        problems.append(f"STATE.md:{line_no}: entry does not end with its last-verified date")


def check_state_lines(problems: list[str], held: dict[str, list[tuple[int, str]]]) -> None:
    """Every section of the schema holds entries closed by their dates, or its empty line alone."""
    for section, empty in STATE_SECTIONS.items():
        lines = held.get(section)
        if lines is None:
            continue
        if not lines:
            problems.append(f"STATE.md: {section} holds neither an entry nor its empty line, {empty}")
        for line in lines:
            check_state_line(problems, section, line, len(lines) == 1)


def check_state_entries(problems: list[str], held: dict[str, list[tuple[int, str]]], today: date) -> None:
    """Every entry is within its section's horizon, and no queued entry has stood for two of them."""
    binding = first_commit(STATE_AGE_SCOPE, "scripts/audit_docs.py")
    for section, lines in held.items():
        horizon = NOW_HORIZON_DAYS if section == "Now" else HORIZON_DAYS
        for line_no, raw in lines:
            stamp = STATE_TEXT.search(raw)
            if not stamp:
                continue
            age = (today - datetime.strptime(stamp.group(1), "%Y-%m-%d").date()).days
            if age > horizon:
                problems.append(
                    f"STATE.md:{line_no}: entry last verified {stamp.group(1)}, {age} days ago against the "
                    f"{horizon}-day horizon of {section}; re-verify it against reality, then re-date or remove it"
                )
            if section == "Now" or binding is None:
                continue
            standing = standing_days(raw, binding, today)
            if standing > HORIZON_DAYS * 2:
                problems.append(
                    f"STATE.md:{line_no}: entry has stood unchanged in {section} for {standing} days, two horizons; "
                    "promote it to Now, write it as a decision record, or drop it"
                )


def check_state(problems: list[str], today: date) -> None:
    """The STATE schema over the tree's state file, where it has one."""
    state = ROOT / "STATE.md"
    if state.exists():
        check_state_text(problems, state.read_text(encoding="utf-8", errors="replace"), today)


def check_state_text(problems: list[str], text: str, today: date) -> None:
    """A title over the four sections in order, each holding dated entries within their horizons or its empty line alone, and a capped Now."""
    sections = re.findall(r"^## (.+)$", text, re.MULTILINE)
    if sections != list(STATE_SECTIONS):
        problems.append(f"STATE.md: sections are {sections}, not the four the schema fixes")
    held = state_sections(problems, text)
    check_state_lines(problems, held)
    check_state_entries(problems, held, today)
    now = held.get("Now", [])
    if len(now) > NOW_CAP:
        problems.append(
            f"STATE.md: Now holds {len(now)} entries against the cap of {NOW_CAP}; "
            f"sweep finished work into git's memory"
        )


def check_documents(problems: list[str]) -> None:
    """Paths, links, budgets, and the STATE horizon across the living documents."""
    today = date.today()
    basenames = repo_basenames()
    declared = declared_names()
    for rel in LIVING:
        doc = ROOT / rel
        if not doc.exists():
            continue
        text = doc.read_text(encoding="utf-8", errors="replace")
        check_budget(problems, rel, text)
        check_backticked_claims(problems, rel, text, declared)
        check_tree_diagrams(problems, rel, text, basenames)
        check_links(problems, rel, doc, text)
        check_record_citations(problems, rel, doc, text)
    # A flat document under docs/ that the list does not name is a living document as well. Its budget and its
    # citations are held where the docs folder is walked, and its paths, its trees and its links are held here.
    for rel in unlisted_documents():
        doc = ROOT / rel
        text = doc.read_text(encoding="utf-8", errors="replace")
        check_backticked_claims(problems, rel, text, declared)
        check_tree_diagrams(problems, rel, text, basenames)
        check_links(problems, rel, doc, text)
    check_state(problems, today)


def index_rows(agents: str) -> str:
    """The documentation index table alone, because registration means a row there."""
    if "## Documentation index" not in agents:
        return ""
    return agents.split("## Documentation index", 1)[1].split("\n## ", 1)[0]


def with_index_row(agents: bytes, row: bytes) -> bytes:
    """The guide with a row planted inside its index table, before the decisions row."""
    anchor = b"| [docs/decisions/](docs/decisions/)"
    return agents.replace(anchor, row + anchor, 1)


def check_top_level_docs(problems: list[str], docs: Path, agents: str) -> None:
    """Every flat document under docs/ is registered by a row in the index, UPPERCASE, and within budget where it is bounded."""
    rows = index_rows(agents)
    for f in sorted(docs.glob("*.md")):
        if f"(docs/{f.name})" not in rows:
            problems.append(f"docs/{f.name}: not registered in the AGENTS.md index")
        if not f.stem.replace("-", "").isupper():
            problems.append(f"docs/{f.name}: organic documents are UPPERCASE markdown")
        if f"docs/{f.name}" not in LIVING:
            check_budget(problems, f"docs/{f.name}", f.read_text(encoding="utf-8", errors="replace"))
        if f"docs/{f.name}" not in LIVING:
            check_record_citations(problems, f"docs/{f.name}", f, f.read_text(encoding="utf-8", errors="replace"))


def check_record_numbers(problems: list[str], docs: Path) -> None:
    """Records in each numbered folder carry the record name and no two share a number.

    Numbers are unique within a folder and never compared across the two, which is the
    point of the split; a duplicate in the inherited folder means the copy is no longer
    the template's folder.
    """
    for folder_name in NUMBERED_RECORD_FOLDERS:
        records = docs / folder_name
        if not records.is_dir():
            continue
        advice = (
            "renumber the newer record" if folder_name == "decisions"
            else "recopy the folder whole from the template"
        )
        numbers: dict[str, str] = {}
        for f in sorted(records.glob("*.md")):
            if not RECORD_NAME.match(f.name):
                problems.append(f"docs/{folder_name}/{f.name}: records are named NNNN-short-kebab-title.md")
                continue
            num = f.name[:4]
            if num in numbers:
                problems.append(
                    f"docs/{folder_name}/: {numbers[num]} and {f.name} share the number {num}; {advice}"
                )
            numbers[num] = f.name


def check_below_top_level(problems: list[str], agents: str) -> None:
    """Below the top level, docs/ holds registered record folders of dated records and nothing else.

    The numbered folders and dated folders such as briefings or progress reports are each
    registered by their own row. A living document belongs at the top as a flat UPPERCASE
    file, where the naming and budget rules can see it, so anything else below a subfolder fails.
    """
    for path in tracked_files():
        if not path.startswith("docs/") or path.startswith("docs/decisions/"):
            continue
        if path.count("/") == 1:
            if not path.endswith(".md"):
                problems.append(f"{path}: docs/ holds markdown documents only; assets live where the baseline sends them")
            continue
        folder = "/".join(path.split("/")[:2])
        if f"({folder}/)" not in index_rows(agents):
            problems.append(f"{path}: {folder}/ has no row in the AGENTS.md index; a subfolder of docs/ is a registered record folder or it does not exist")
        if folder != "docs/inherited" and not DATED_RECORD_NAME.match(path.rsplit("/", 1)[-1]):
            problems.append(
                f"{path}: a file below a docs/ subfolder is a dated record named YYYY-MM-DD-short-kebab-title.md; "
                f"a living document is a flat UPPERCASE file at the top of docs/"
            )


def check_docs_zone(problems: list[str]) -> None:
    """The index contract, budgets, and naming for everything under docs/."""
    docs = ROOT / "docs"
    if not docs.is_dir():
        return
    agents = (ROOT / "AGENTS.md").read_text(encoding="utf-8", errors="replace") if (ROOT / "AGENTS.md").exists() else ""
    check_top_level_docs(problems, docs, agents)
    check_record_numbers(problems, docs)
    check_below_top_level(problems, agents)


def check_upstream(problems: list[str]) -> None:
    """The upstream file's schema and horizon, where a project carries one."""
    path = ROOT / "docs/UPSTREAM.md"
    if not path.exists():
        return
    text = path.read_text(encoding="utf-8", errors="replace")
    if not UPSTREAM_ALIGNED.search(text):
        problems.append("docs/UPSTREAM.md: no Aligned line naming the template and the commit the project is aligned to")
    if "## Open" not in text:
        problems.append("docs/UPSTREAM.md: no ## Open section")
        return
    body = text.split("## Open", 1)[1]
    entries = list(UPSTREAM_ENTRY.finditer(body))
    if not entries and "Nothing open." not in body:
        problems.append("docs/UPSTREAM.md: Open holds entries or the words Nothing open.")
    if entries and "Nothing open." in body:
        problems.append("docs/UPSTREAM.md: says Nothing open. beside open entries")
    today = date.today()
    file_pin = aligned_pin(text)
    check_alignment(problems, file_pin, today)
    for index, entry in enumerate(entries):
        end = entries[index + 1].start() if index + 1 < len(entries) else len(body)
        check_upstream_entry(problems, entry, body[entry.end():end], today, file_pin)


def aligned_pin(text: str) -> str:
    """The commit an upstream file is aligned to, empty where its line names none, as an arrow aligned at its host's own commit does."""
    found = UPSTREAM_ALIGNED.search(text)
    return (found.group("pin") or "") if found else ""


def same_commit(one: str, other: str) -> bool:
    """Whether two abbreviations can name one commit, the shorter being the start of the longer, as an empty one is of any."""
    return one.startswith(other) or other.startswith(one)


# This sentence dates the alignment rule's arrival in the tree's own history, as the scopes above date theirs, so a
# project is held from the commit that brought it the rule and never for a day before it.
ALIGNMENT_SCOPE = "an alignment held to a record of the project's own, to the horizon and to the files the style carries verbatim"
# The entry of the state file's Deferred section that postpones a re-alignment, which names the commit and gives a reason.
POSTPONED = re.compile(r"^- Re-alignment past `?(?P<pin>[0-9a-f]{7,40})`? is postponed, because \w")
# A row of the guide's index that marks its document as one the style carries verbatim, and what else a project
# carries so, the audit, the edition tool and the folder of the style's records.
FROZEN_ROW = re.compile(r"^\| \[[^\]]+\]\((?P<path>[^)]+)\) \|.*Frozen; do not edit\.", re.MULTILINE)
FROZEN_TOOLS = ("scripts/audit_docs.py", "scripts/cut_edition.py", "docs/inherited")
# The words of the findings, which the proof of the rule reads back.
UNRECORDED = "no record under docs/decisions/ names that commit; an adoption or a re-alignment is written as a record of the project's own that names the commit it aligned to"
DRIFTED = "a file the style carries verbatim changes only when the project re-aligns"
REALIGNING = "a re-alignment names its new template commit on the first line of docs/UPSTREAM.md in the same change, so if this change is a re-alignment, name the commit there, and if it is not,"
CARRY = "carry it as an open entry in docs/UPSTREAM.md that names the file, until a re-alignment resolves it"
OVERDUE = "re-align to the template, or postpone in writing with an entry under Deferred in STATE.md that opens"
ANSWERED = "a postponement names the commit the project is aligned to, so delete the entry where a re-alignment has answered it, or name the aligned commit in it"
UPSTREAMLESS = "missing, while this project's last commit carries the style's records under docs/inherited/; a project built from a style keeps its upstream file, whose first line names the commit it is aligned to, so put the file back with git checkout <commit> -- docs/UPSTREAM.md, where <commit> is the newest that git log --diff-filter=AM -- docs/UPSTREAM.md lists"


def aligned_since(pin: str) -> str | None:
    """The commit in which the aligned commit first stood on the upstream file's aligned line, whatever its spelling there, or None while no commit holds it."""
    found = git("log", "--reverse", "--format=%H", "-G", f"^Aligned to .* at `*{pin[:7]}", "--", "docs/UPSTREAM.md").split("\n")[0].strip()
    return found or None


def alignment_base(pin: str) -> str | None:
    """The commit an alignment is held from, the one that brought the aligned commit or the one that brought this rule, whichever is later, or None while history holds one of them not yet."""
    born = aligned_since(pin) if pin else None
    binding = first_commit(ALIGNMENT_SCOPE, "scripts/audit_docs.py")
    if born is None or binding is None:
        return None
    return binding if is_before(born, binding) else born


def postpones(text: str, pin: str) -> bool:
    """Whether a state file's Deferred section postpones the re-alignment past a commit, in the form the rule gives and with a reason."""
    section = ""
    for raw in text.split("\n"):
        if raw.startswith("## "):
            section = raw[3:].strip()
        elif section == "Deferred" and (found := POSTPONED.search(raw)) and same_commit(found.group("pin"), pin):
            return True
    return False


def check_alignment_record(problems: list[str], pin: str) -> None:
    """A record of the project's own names the commit the project is aligned to, so no alignment is made or moved without one."""
    decisions = ROOT / "docs/decisions"
    if not any(pin[:7] in record.read_text(encoding="utf-8", errors="replace") for record in sorted(decisions.glob("*.md"))):
        problems.append(f"docs/UPSTREAM.md: aligned at {pin}, and {UNRECORDED}")


def check_alignment_freeze(problems: list[str], base: str) -> None:
    """The files the style carries verbatim stand as the alignment left them, each document the guide's index marked frozen at that commit, beside the audit, the edition tool and the inherited folder, but for a change an open entry of the upstream file names, which is how a project carries a repair its template has not landed."""
    frozen = [*FROZEN_ROW.findall(git("show", f"{base}:./AGENTS.md")), *FROZEN_TOOLS]
    held = f"this project's commit {base[:12]}, from which its alignment is held; {DRIFTED}, and {REALIGNING}"
    carried = (ROOT / "docs/UPSTREAM.md").read_text(encoding="utf-8", errors="replace").partition("## Open")[2]
    for row in git("diff", "--relative", "--no-renames", "--name-status", base, "--", *frozen).split("\n"):
        status, _, path = row.partition("\t")
        if not path or path in carried:
            continue
        if status == "A":
            problems.append(f"{path}: was not there at {held} remove the file, or {CARRY}")
        else:
            problems.append(f"{path}: differs from what it was at {held} put the file back with git checkout {base[:12]} -- {path}, or {CARRY}")


def check_alignment_age(problems: list[str], pin: str, base: str, today: date) -> None:
    """Past the horizon a project re-aligns, or its state file postpones the re-alignment in writing; the age is read from history, where no hand can re-date it."""
    state = ROOT / "STATE.md"
    age = (today - commit_date(base)).days
    if age <= HORIZON_DAYS or (state.exists() and postpones(state.read_text(encoding="utf-8", errors="replace"), pin)):
        return
    problems.append(f'docs/UPSTREAM.md: aligned at {pin} for {age} days, past the {HORIZON_DAYS}-day horizon; {OVERDUE} "- Re-alignment past `{pin}` is postponed, because" and goes on to the reason, closing with the date as every entry does')


def stale_postponements(text: str, pin: str) -> list[tuple[int, str]]:
    """Each line of a state file that postpones a re-alignment past another commit than the aligned one, by its number and the commit it names."""
    return [(number, found.group("pin")) for number, raw in enumerate(text.split("\n"), 1) if (found := POSTPONED.search(raw)) and not same_commit(found.group("pin"), pin)]


def check_alignment_postponed(problems: list[str], pin: str) -> None:
    """A postponement names the commit the project is aligned to, so one a re-alignment has answered does not outlive it."""
    state = ROOT / "STATE.md"
    if state.exists():
        problems.extend(f"STATE.md:{number}: postpones the re-alignment past {named}, and the project is aligned at {pin}; {ANSWERED}" for number, named in stale_postponements(state.read_text(encoding="utf-8", errors="replace"), pin))


def check_upstream_kept(problems: list[str]) -> None:
    """A project whose last commit carries its style's records carries the upstream file too, so no hold on its alignment is dropped by deleting the file that states it."""
    if not (ROOT / "docs/UPSTREAM.md").exists() and git("ls-tree", "-r", "--name-only", "HEAD", "--", "docs/inherited").strip():
        problems.append(f"docs/UPSTREAM.md: {UPSTREAMLESS}")


def check_alignment(problems: list[str], pin: str, today: date) -> None:
    """An aligned project is held to its alignment from the commit that made it, by a record of its own that names the commit, by the files the style carries verbatim standing as that commit left them, by the horizon, and by a postponement that names no other commit."""
    base = alignment_base(pin)
    if base is None:
        return
    check_alignment_record(problems, pin)
    check_alignment_freeze(problems, base)
    check_alignment_age(problems, pin, base, today)
    check_alignment_postponed(problems, pin)


def check_upstream_entry(problems: list[str], entry: re.Match[str], chunk: str, today: date, file_pin: str) -> None:
    """One upstream entry carries its kind, the pin its file is aligned to, its four parts, a date within the horizon, and no address a tool can see."""
    label = f"docs/UPSTREAM.md: entry {entry.group(1)} {entry.group(2)[:40]}"
    if not UPSTREAM_KIND.search(chunk):
        problems.append(f"{label}: no Kind line reading improvement or defect")
    pinned = UPSTREAM_PIN.search(chunk)
    if not pinned:
        problems.append(f"{label}: no Pin line naming the template commit")
    elif not same_commit(pinned.group(1), file_pin):
        problems.append(
            f"{label}: pinned at {pinned.group(1)} while the file is aligned at {file_pin}; delete the entry if the template now carries"
            f" or refuses it, or re-verify it against {file_pin} and set its Pin line to that commit"
        )
    problems.extend(f"{label}: part {part}** missing" for part in UPSTREAM_PARTS if part not in chunk)
    if not any(why in chunk for why in UPSTREAM_WHY):
        problems.append(f"{label}: neither Why it is believed better nor What was worked around")
    hit = UPSTREAM_ADDRESS.search(entry.group(2) + "\n" + chunk)
    if hit:
        problems.append(f"{label}: carries {hit.group(0)!r}, an address, a URL, an email or an absolute path; an entry names none, because it is written to leave the repository")
    age = (today - datetime.strptime(entry.group(1), "%Y-%m-%d").date()).days
    if age > HORIZON_DAYS:
        problems.append(
            f"{label}: past the {HORIZON_DAYS}-day horizon; re-verify against the template and re-date,"
            " or make it the project's own decision and delete it"
        )


def check_rooms(problems: list[str]) -> None:
    """Every tracked directory near the root, and every root file, has a room in the map or the baseline.

    The tree is read one level deep at the root and one level below each Python root, which is
    the depth the form draws; deeper structure is the code's own and the layout check holds it.
    A directory is housed when its name is drawn in the map's tree, or the baseline names it.
    """
    arch = ROOT / "docs/ARCHITECTURE.md"
    if not arch.exists():
        return
    named = drawn_entries(arch.read_text(encoding="utf-8", errors="replace"))
    baseline = ROOT / "docs/BASELINE.md"
    if baseline.exists():
        for match in BACKTICK.finditer(baseline.read_text(encoding="utf-8", errors="replace")):
            token = match.group(1).removeprefix("./")
            named.update(seg for seg in token.split("/") if seg)
    roots = {r.relative_to(ROOT).as_posix() for r in python_roots()}
    directories: set[str] = set()
    files: set[str] = set()
    for path in tracked_files():
        parts = path.split("/")
        if len(parts) == 1:
            files.add(parts[0])
            continue
        directories.add(parts[0])
        for depth in (1, 2):
            if "/".join(parts[:depth]) in roots and len(parts) > depth + 1:
                directories.add("/".join(parts[: depth + 1]))
    problems.extend(
        f"{directory}/: exists in the tree but has no room in docs/ARCHITECTURE.md or the baseline; draw it or fold it"
        for directory in sorted(directories)
        if directory.split("/")[-1] not in named
    )
    problems.extend(
        f"{name}: sits at the root but neither the map nor the baseline names it; give it a room or remove it"
        for name in sorted(files - {"AGENTS.md", "README.md", "STATE.md", "LICENSE"})
        if name not in named
    )


WORKING_TREE_DIRS = (".worktrees/", ".claude/worktrees/")


def check_ignored_working_trees(problems: list[str]) -> None:
    """The ignore file names every directory a second working tree may occupy."""
    ignore = ROOT / ".gitignore"
    lines = [line.strip() for line in ignore.read_text(encoding="utf-8", errors="replace").splitlines()] if ignore.exists() else []
    missing = [directory for directory in WORKING_TREE_DIRS if directory not in lines]
    if missing:
        problems.append(
            ".gitignore: a second working tree's directory is ignored before it is created;"
            f" the Working trees section names {' and '.join(WORKING_TREE_DIRS)}, missing {', '.join(missing)}"
        )


# An action a workflow uses from another repository names the commit it runs, forty hex characters,
# with its version in the comment beside it, because a tag is a name that moves. A local action,
# a path beginning with ./, and a container image, docker://, name no ref in another repository.
USES_LINE = re.compile(r"^\s*-?\s*uses:\s*(\S+)(.*)$")
PINNED_USES = re.compile(r"^[^@]+@[0-9a-f]{40}$")
VERSION_COMMENT = re.compile(r"^\s+#\s*v?\d")


# Where a tree keeps workflows: its own, and the one its editions carry to the public, which runs there under the same law.
WORKFLOW_FOLDERS = (".github/workflows", "edition/overlay/.github/workflows")


def workflow_files(root: Path) -> list[Path]:
    """Every workflow file the tree holds, its own and the one its editions carry, each folder in name order."""
    found: list[Path] = []
    for folder in (root / name for name in WORKFLOW_FOLDERS):
        if folder.is_dir():
            found.extend(sorted(path for path in folder.iterdir() if path.suffix in (".yml", ".yaml") and path.is_file()))
    return found


def check_action_pins(problems: list[str]) -> None:
    """Every action a workflow uses from another repository is pinned to a commit, with its version named beside it."""
    for path in workflow_files(ROOT):
        rel = path.relative_to(ROOT).as_posix()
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


def check_import_graph(problems: list[str]) -> None:
    """The import graph the Dependency Rule contract runs over covers every module on disk.

    A contract reporting KEPT over a partial graph implies more than it decided, so the
    modules grimp sees under the contract's roots are held to the modules on disk.
    """
    pyproject = ROOT / "pyproject.toml"
    if not pyproject.exists():
        return
    roots = tomllib.loads(pyproject.read_text(encoding="utf-8", errors="replace")).get("tool", {}).get("importlinter", {}).get("root_packages", [])
    if not roots:
        return
    seen = graph_modules(problems, roots)
    if seen is None:
        return
    on_disk = modules_on_disk(problems, roots)
    unseen = sorted(on_disk - seen)
    if unseen:
        problems.append(
            f"the import graph covers {len(on_disk) - len(unseen)} of {len(on_disk)} modules under the contract roots, "
            f"so the Dependency Rule contract decides less than it reports; unseen: {', '.join(unseen[:5])};"
            " a bare grouping directory below a door is invisible to the graph reader, so it is named as an"
            " import-linter root of its own, as the layers are"
        )


def graph_modules(problems: list[str], roots: list[str]) -> set[str] | None:
    """The modules the import graph sees under the roots, or None with the reason it could not be built."""
    try:
        import grimp
    except ImportError:
        problems.append("the import graph library is not installed, so the contract's coverage cannot be verified; install the dev group")
        return None
    for base in (ROOT / "src", ROOT):
        if base.is_dir() and str(base) not in sys.path:
            sys.path.insert(0, str(base))
    try:
        graph = grimp.build_graph(*roots, include_external_packages=False)
    except Exception as error:  # noqa: BLE001  # whatever stops the graph stops the contract too, and is reported as such
        problems.append(f"the import graph could not be built ({error}); install the project before auditing")
        return None
    return set(graph.modules)


def root_home(root: str) -> Path | None:
    """The directory a root's dotted path descends from: src/ or the tree's top where the root lives here, else the import path entry holding its top package, found without importing it."""
    parts = root.split(".")
    for base in (ROOT / "src", ROOT):
        if base.joinpath(*parts).is_dir():
            return base
    spec = importlib.machinery.PathFinder.find_spec(parts[0])
    if spec is None or not spec.submodule_search_locations:
        return None
    for location in spec.submodule_search_locations:
        base = Path(location).parent
        if base.joinpath(*parts).is_dir():
            return base
    return None


def modules_on_disk(problems: list[str], roots: list[str]) -> set[str]:
    """Every module under the contract roots as it sits on disk, in the tree or on the import path, dotted the way the graph names it."""
    on_disk: set[str] = set()
    for root in roots:
        home = root_home(root)
        if home is None:
            problems.append(f"{root}: named as an import-linter root, yet no directory in the tree or on the import path matches it")
            continue
        for module in home.joinpath(*root.split(".")).rglob("*.py"):
            if "__pycache__" in module.parts:
                continue
            parts = list(module.relative_to(home).with_suffix("").parts)
            on_disk.add(".".join(parts[:-1] if parts[-1] == "__init__" else parts))
    return on_disk


def check_record_immutability(problems: list[str]) -> None:
    """A record changes only on its Status line or at a link target that resolves, in the working tree and in every commit since this scope arrived.

    The rule binds from the commit that brought its current scope sentence into the tree, found
    in git's own history, so an adopting project is held from its adoption forward, never
    re-litigates a past it did not write under the rule, and is never caught by a widened scope
    reaching behind its own arrival. A shallow clone cannot show that history, so it fails rather
    than quietly checking less.
    """
    if not (ROOT / "docs").is_dir():
        return
    if git("rev-parse", "--is-shallow-repository").strip() == "true":
        problems.append("the clone is shallow, so record history cannot be checked; fetch the full history")
        return
    for where, diff in record_diffs():
        flag_illegal_edits(problems, where, diff)


def record_diffs() -> list[tuple[str, str]]:
    """The diff of docs/ in the working tree and in every commit since the immutability scope arrived.

    Every subfolder of docs/ is a record folder, so the diff is read over docs/ and only
    files below a subfolder count; the flat living documents at the top change freely.
    """
    arrivals = git("log", "--reverse", "--format=%H", "-S", IMMUTABILITY_SCOPE, "--", "scripts/audit_docs.py").split()
    diffs = [("the working tree", git("diff", "HEAD", "--unified=0", "--diff-filter=M", "--", "docs"))]
    if arrivals:
        diffs.append((arrivals[0][:12], git("show", arrivals[0], "--format=", "--unified=0", "-M", "--diff-filter=M", "--", "docs")))
        # One walk prints every later commit's patch behind its own marker line, instead of one
        # process per commit, so the cost stays flat as the history grows; a merge shows what its
        # resolution changed, as show does.
        log = git("log", "-p", "--cc", "--format=%x01%H", "--unified=0", "-M", "--diff-filter=M", f"{arrivals[0]}..HEAD", "--", "docs")
        for chunk in log.split("\x01")[1:]:
            sha, _, patch = chunk.partition("\n")
            diffs.append((sha.strip()[:12], patch))
    return diffs


def record_of(header: str) -> str:
    """The record a diff header names, or nothing when the file is a flat living document at the top of docs/."""
    path = header[6:]
    below = path.split("docs/", 1)[1] if "docs/" in path else ""
    return path if "/" in below else ""


def record_hunks(diff: str) -> list[tuple[str, list[str], list[str]]]:
    """Every hunk that changes a record, as the record's path with its removed and its added lines, a list marker counting like any first character."""
    hunks: list[tuple[str, list[str], list[str]]] = []
    current = ""
    hunk: tuple[str, list[str], list[str]] | None = None
    for line in diff.splitlines():
        if line.startswith("diff --"):
            hunk = None
        elif line.startswith("+++ b/"):
            current = record_of(line)
        elif line.startswith("@@"):
            hunk = (current, [], []) if current else None
            if hunk is not None:
                hunks.append(hunk)
        elif hunk is not None and line[:1] in ("-", "+"):
            (hunk[1] if line[0] == "-" else hunk[2]).append(line[1:])
    return [h for h in hunks if h[1] or h[2]]


def target_resolves(where: str, record: str, target: str) -> bool:
    """Whether a link target written in the record resolves, in the working tree or in the commit named by where."""
    path = posixpath.normpath(posixpath.join(posixpath.dirname(record), target.split("#", 1)[0]))
    if where == "the working tree":
        return (Path(git("rev-parse", "--show-toplevel").strip()) / path).exists()
    return bool(git("ls-tree", "--full-tree", where, "--", path).strip())


def legal_pair(where: str, record: str, old: str, new: str) -> bool:
    """A changed line is legal when only its Status moved, or only its link targets moved and each new target resolves."""
    if old.startswith("Status: ") and new.startswith("Status: "):
        return True
    if LINK_TARGET.sub("]()", old) != LINK_TARGET.sub("]()", new):
        return False
    return all(target_resolves(where, record, target) for target in LINK_TARGET.findall(new))


def flag_illegal_edits(problems: list[str], where: str, diff: str) -> None:
    """Every record the diff changes beyond its Status line or a link target that resolves, reported once each."""
    flagged: set[str] = set()
    for record, minus, plus in record_hunks(diff):
        legal = len(minus) == len(plus) and all(legal_pair(where, record, old, new) for old, new in zip(minus, plus, strict=True))
        if not legal and record not in flagged:
            flagged.add(record)
            problems.append(
                f"{record}: edited beyond its Status line in {where}; a record is immutable, so supersede it instead,"
                " or repair a link target to one that resolves"
            )


def section_entries(body: str) -> list[str]:
    """The names a NumPy section lists, read from the lines at its own indent; None. lists nothing."""
    lines = [line for line in body.split("\n") if line.strip()]
    if not lines:
        return []
    base = min(len(line) - len(line.lstrip()) for line in lines)
    names: list[str] = []
    for line in lines:
        if len(line) - len(line.lstrip()) != base:
            continue
        head = line.strip().split(" :", 1)[0].split(":", 1)[0].strip()
        if head and head != "None.":
            names.append(head.lstrip("*"))
    return names


def check_rhythm(problems: list[str], rel: str, lines: list[str], node: ast.FunctionDef | ast.AsyncFunctionDef | ast.ClassDef, doc: str) -> None:
    """The house docstring rhythm, held byte by byte where a rule can see it.

    The exemplars open with a blank line after the header, a lone triple quote, and a blank
    line; they close with a blank line, a lone triple quote, and a blank line before the body;
    every section header stands after two blank lines; and every parameter entry is typed as
    name : type. Each of those is a shape, so each is decided here rather than reviewed.
    """
    opening = node.body[0]
    start, end = opening.lineno, opening.end_lineno or opening.lineno
    where = f"{rel}:{start}: {node.name}"
    if lines[start - 1].strip() != '"""' or lines[end - 1].strip() != '"""':
        problems.append(f"{where}'s docstring opens and closes with a triple quote alone on its line")
        return
    if start < 2 or lines[start - 2].strip():
        problems.append(f"{where}'s docstring follows a blank line after the header")
    if lines[start].strip():
        problems.append(f"{where}'s docstring opens with a blank line after the triple quote")
    if lines[end - 2].strip():
        problems.append(f"{where}'s docstring closes with a blank line before the triple quote")
    if len(node.body) > 1 and end < len(lines) and lines[end].strip():
        problems.append(f"{where}'s docstring is followed by a blank line before the body")
    body = doc.split("\n")
    for i, raw in enumerate(body):
        if NUMPY_SECTION.match(raw + "\n" + (body[i + 1] if i + 1 < len(body) else "")) and (i < 2 or body[i - 1].strip() or body[i - 2].strip()):
            problems.append(f"{where}'s {raw.strip()} section stands after two blank lines")


def check_docstrings(problems: list[str]) -> None:
    """The decidable half of the docstring convention: rhythm, the trio together, and names that match the code.

    Whether a docstring says something true, and which classes warrant a Usage block, stay
    with review; what is held here is the house rhythm of blank lines and lone triple quotes,
    that a function documenting any of Parameters, Returns, or Raises documents all three,
    that Parameters names exactly the signature with every entry typed, that Raises names
    exactly the exceptions the body raises by name outside a try that may catch them, and
    that an Attributes section names only attributes the class declares.
    """
    for root in python_roots():
        for source in sorted(root.rglob("*.py")):
            if "__pycache__" in source.parts:
                continue
            check_source_docstrings(problems, source.relative_to(ROOT).as_posix(), source.read_text(encoding="utf-8", errors="replace"))


def check_source_docstrings(problems: list[str], rel: str, text: str) -> None:
    """The docstring convention over one source file: no module docstring, and every documented node in shape."""
    lines = text.split("\n")
    tree = ast.parse(text)
    # A module carries no docstring in this dialect; its name and its room in the map say
    # what it is, and only a script run as a command, which lives outside these roots,
    # opens with one.
    if ast.get_docstring(tree) is not None:
        problems.append(f"{rel}:1: a module carries no docstring; its name and its room in the map say what it is, and only a script opens with one")
    for node in ast.walk(tree):
        if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            continue
        doc = ast.get_docstring(node, clean=False)
        if not doc:
            continue
        check_rhythm(problems, rel, lines, node, doc)
        sections = docstring_sections(doc)
        if isinstance(node, ast.ClassDef):
            check_attributes(problems, rel, node, sections)
            continue
        check_trio(problems, rel, node, sections)
        if "Parameters" in sections:
            check_parameters(problems, rel, node, sections["Parameters"])
        if "Raises" in sections:
            check_raises(problems, rel, node, sections["Raises"])


def docstring_sections(doc: str) -> dict[str, str]:
    """Each NumPy section of a docstring by name, with the text that runs to the next header."""
    marks = list(NUMPY_SECTION.finditer(doc))
    return {
        m.group(1): doc[m.end(): marks[i + 1].start() if i + 1 < len(marks) else len(doc)]
        for i, m in enumerate(marks)
    }


def check_attributes(problems: list[str], rel: str, node: ast.ClassDef, sections: dict[str, str]) -> None:
    """A class's Attributes section names only attributes the class declares."""
    if "Attributes" not in sections:
        return
    declared = {t.target.id for t in node.body if isinstance(t, ast.AnnAssign) and isinstance(t.target, ast.Name)}
    stray = [n for n in section_entries(sections["Attributes"]) if n not in declared]
    if stray:
        problems.append(f"{rel}:{node.lineno}: {node.name} documents attributes {stray} that the class does not declare")


def check_trio(problems: list[str], rel: str, node: ast.FunctionDef | ast.AsyncFunctionDef, sections: dict[str, str]) -> None:
    """A function documenting any of Parameters, Returns, or Raises documents all three."""
    present = [s for s in TRIO if s in sections]
    if present and len(present) != len(TRIO):
        problems.append(
            f"{rel}:{node.lineno}: {node.name} documents {present} alone; a full docstring carries "
            f"Parameters, Returns, and Raises together, None. where a section is empty"
        )


def check_parameters(problems: list[str], rel: str, node: ast.FunctionDef | ast.AsyncFunctionDef, section: str) -> None:
    """The Parameters section names exactly the signature, in order, with every entry typed."""
    arguments = node.args
    ordered = [*arguments.posonlyargs, *arguments.args, arguments.vararg, *arguments.kwonlyargs, arguments.kwarg]
    signature = [a.arg for a in ordered if a is not None and a.arg not in ("self", "cls")]
    documented = section_entries(section)
    if documented != signature:
        problems.append(f"{rel}:{node.lineno}: {node.name} documents parameters {documented} but its signature has {signature}")
    entries = [line for line in section.split("\n") if line.strip()]
    base = min((len(line) - len(line.lstrip()) for line in entries), default=0)
    untyped = [
        line.strip() for line in entries
        if len(line) - len(line.lstrip()) == base and line.strip() != "None." and " : " not in line
    ]
    if untyped:
        problems.append(f"{rel}:{node.lineno}: {node.name} lists parameters without a type ({', '.join(untyped)}); an entry reads name : type")


def raised_class(statement: ast.Raise) -> str | None:
    """The class a raise statement names, or None for a bare re-raise or a raise of a value the rule cannot read."""
    expression = statement.exc
    if isinstance(expression, ast.Call):
        expression = expression.func
    if isinstance(expression, ast.Attribute):
        name = expression.attr
    elif isinstance(expression, ast.Name):
        name = expression.id
    else:
        return None
    return name if name[:1].isupper() else None


def raised_names(node: ast.FunctionDef | ast.AsyncFunctionDef) -> tuple[set[str], set[str], bool]:
    """The classes a body raises by name outside a try that may catch them, those inside one, and whether a raise the rule cannot read exists.

    A nested function or class raises for itself, a handler's raise escapes the try it belongs
    to, and a try without a handler catches nothing.
    """
    direct: set[str] = set()
    guarded: set[str] = set()
    opaque = False
    pending: list[tuple[ast.AST, bool]] = [(child, False) for child in ast.iter_child_nodes(node)]
    while pending:
        current, inside = pending.pop()
        if isinstance(current, (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda, ast.ClassDef)):
            continue
        if isinstance(current, ast.Raise):
            name = raised_class(current)
            if name is None:
                opaque = True
            elif inside:
                guarded.add(name)
            else:
                direct.add(name)
        elif isinstance(current, (ast.Try, ast.TryStar)) and current.handlers:
            pending.extend((statement, True) for statement in current.body)
            pending.extend((child, inside) for child in [*current.handlers, *current.orelse, *current.finalbody])
        else:
            pending.extend((child, inside) for child in ast.iter_child_nodes(current))
    return direct, guarded, opaque


def check_raises(problems: list[str], rel: str, node: ast.FunctionDef | ast.AsyncFunctionDef, section: str) -> None:
    """The Raises section names exactly the exceptions the body raises by name outside a try that may catch them.

    A raise inside such a try is neither demanded nor forbidden, and a raise the rule cannot
    read, a bare re-raise or a raise of a variable, leaves the section to review.
    """
    documented = section_entries(section)
    direct, guarded, opaque = raised_names(node)
    unlisted = sorted(direct - set(documented))
    unraised = [] if opaque else sorted(set(documented) - direct - guarded)
    if unlisted or unraised:
        problems.append(f"{rel}:{node.lineno}: {node.name} lists {documented} under Raises but its body raises {sorted(direct)} by name")


def check_layout(problems: list[str]) -> list[Path]:
    """Folder purity and door-only __init__ files, the Python layout conventions, over a tree that exists.

    The audit says which roots it held, and fails when the tree's shape leaves it nothing to
    hold, because a run that examined nothing must not look like one that found nothing.
    """
    roots = python_roots()
    src = ROOT / "src"
    if src.is_dir():
        loose = sorted(p.name for p in src.iterdir() if p.suffix == ".py")
        if loose:
            problems.append(f"src/: holds loose modules ({', '.join(loose)}); the form is one package directory under src/")
        if len(roots) != 1:
            problems.append(f"src/: holds {len(roots)} package directories; the form is exactly one, so the layout has one tree to hold")
    elif not roots:
        problems.append("no app/ or src/ package tree exists for the layout conventions to hold, so this audit decides nothing about layout")
    for root in roots:
        for directory in [root, *[p for p in root.rglob("*") if p.is_dir()]]:
            if directory.name == "__pycache__" or directory == root:
                continue
            check_purity(problems, directory)
            check_door(problems, directory / "__init__.py")
    return roots


def check_purity(problems: list[str], directory: Path) -> None:
    """A directory below a root holds subpackages or modules, never both."""
    subpackages = [
        p for p in directory.iterdir()
        if p.is_dir() and p.name != "__pycache__" and any(p.rglob("*.py"))
    ]
    modules = [p for p in directory.iterdir() if p.suffix == ".py" and p.name != "__init__.py"]
    if subpackages and modules:
        rel = directory.relative_to(ROOT)
        problems.append(f"{rel}: holds both subpackages and modules; a directory holds one or the other")


def check_door(problems: list[str], init: Path) -> None:
    """An __init__.py below a root is a door: imports and a docstring, nothing else."""
    if not init.exists():
        return
    tree = ast.parse(init.read_text(encoding="utf-8", errors="replace"))
    for node in tree.body:
        if isinstance(node, (ast.Import, ast.ImportFrom)):
            continue
        if isinstance(node, ast.Expr) and isinstance(node.value, ast.Constant):
            continue
        rel = init.relative_to(ROOT)
        problems.append(f"{rel}: an __init__.py is a door and only re-exports")
        break


def declared_python() -> str | None:
    """The version ruff's target-version pins, which is the tree's one number."""
    pyproject = ROOT / "pyproject.toml"
    if not pyproject.exists():
        return None
    match = re.search(r'target-version = "py(\d)(\d+)"', pyproject.read_text(encoding="utf-8", errors="replace"))
    return f"{match.group(1)}.{match.group(2)}" if match else None


def check_version_story(problems: list[str]) -> None:
    """Every floor claim in living prose names the version the tree declares."""
    declared = declared_python()
    if declared is None:
        return
    for rel in [*LIVING, *unlisted_documents()]:
        path = ROOT / rel
        if not path.exists():
            continue
        problems.extend(
            f"{rel}: claims Python {claimed}+ while the tree declares {declared};"
            " the version story is one number"
            for claimed in FLOOR_CLAIM.findall(path.read_text(encoding="utf-8", errors="replace"))
            if claimed != declared
        )


# What a check needs before it can run. A check whose need is absent is reported as not run,
# with the need named, so a clean verdict never hides a check the tree gave nothing to check.
CHECK_NEEDS = (
    ("check_state", "STATE.md"),
    ("check_upstream", "docs/UPSTREAM.md"),
    ("check_invariants", "docs/INVARIANTS.md"),
    ("check_dispositions", "docs/inherited"),
    ("check_template_copies", "docs/inherited"),
    ("check_rooms", "docs/ARCHITECTURE.md"),
    ("check_docs_zone", "docs"),
    ("check_record_links", "docs"),
    ("check_action_pins", ".github/workflows"),
    ("check_seams", "tests"),
)


def unrun_checks() -> list[str]:
    """Every check the tree gave nothing to run, each named with what it needs."""
    unrun = [f"{name} did not run: {need} is absent from this tree" for name, need in CHECK_NEEDS if not (ROOT / need).exists()]
    if (ROOT / "docs/inherited").exists() and aligned_at_host():
        unrun.append(
            "check_dispositions did not run: docs/UPSTREAM.md aligns this arrow at the host's own commit,"
            " so the family audit holds its inherited folder and no re-alignment gains it a record"
        )
    if not python_roots():
        unrun.append("check_layout and check_docstrings did not run: no package root is on disk")
    pyproject = ROOT / "pyproject.toml"
    roots = tomllib.loads(pyproject.read_text(encoding="utf-8", errors="replace")).get("tool", {}).get("importlinter", {}).get("root_packages", []) if pyproject.exists() else []
    if not roots:
        unrun.append("check_import_graph did not run: pyproject.toml names no importlinter root_packages")
    if shutil.which("codespell") is None:
        unrun.append("advise_spelling did not run: codespell is not on PATH; the development dependencies carry it, or pipx install codespell")
    if not local_main():
        unrun.append("check_stale_branches did not run: no local branch named main")
    if not git("remote").strip():
        unrun.append(
            "the workflow did not run: this repository names no remote, so its landed-branches step,"
            " the one check beyond the gate's commands it carries, ran nowhere"
        )
    if declared_python() is None:
        unrun.append("check_version_story did not run: pyproject.toml pins no ruff target-version")
    return unrun


# The advisories among the audit's checks, which write to the advice and never to the findings.
ADVISORIES: tuple[Callable[[list[str]], None], ...] = (advise_forms, advise_vocabulary, advise_splices)
# The whole audit, each check in the order a run makes it. A proof names the checks its plants are judged by from
# this list and from nowhere else, so no proof can judge a plant by a check the whole audit does not run.
CHECKS: tuple[Callable[..., object], ...] = (
    *ADVISORIES,
    check_documents,
    check_invariants,
    check_record_links,
    check_docs_zone,
    check_record_names,
    check_upstream_kept,
    check_upstream,
    check_dispositions,
    check_template_copies,
    check_em_dashes,
    check_invisible,
    check_encoding,
    check_bare_citations,
    check_nested,
    check_seams,
    check_rooms,
    check_ignored_working_trees,
    check_action_pins,
    check_stale_branches,
    check_layout,
    check_import_graph,
    check_record_immutability,
    check_docstrings,
    check_version_story,
)
# The checks named by the proof that is running. It is empty outside a proof and inside a proof that names none,
# and a run then makes the whole audit.
NAMED: tuple[Callable[..., object], ...] = ()


def checks_of(named: tuple[Callable[..., object], ...]) -> tuple[Callable[..., object], ...]:
    """The checks one run makes, the audit's whole list where none is named and the named ones alone, in the list's order, where a proof names its own."""
    return tuple(check for check in CHECKS if not named or check in named)


def run() -> tuple[list[str], list[str], list[Path]]:
    """Every disagreement between the tree and its conventions, every piece of advice, and the package roots the layout was held over; the whole audit answers, or the named checks alone inside a proof that names its own."""
    with run_memory():
        return audit_once(checks_of(NAMED))


def audit_once(checks: tuple[Callable[..., object], ...]) -> tuple[list[str], list[str], list[Path]]:
    """One pass of the checks given over the tree as it stands, with the run's memory of it open."""
    problems: list[str] = []
    advice: list[str] = []
    held: list[Path] = []
    for check in checks:
        if check in ADVISORIES:
            check(advice)
        elif check is check_invariants:
            check_invariants(problems, advice)
        elif check is check_layout:
            held = check_layout(problems)
        else:
            check(problems)
    return problems, advice, held


# Plants, each an untracked file the glob-reading checks see, and the finding it must raise.
FILE_PLANTS = [
    ("docs/lowercase-planted.md", "# Planted\n", "organic documents are UPPERCASE markdown"),
    ("docs/PLANTED.md", "# Planted\n", "docs/PLANTED.md: not registered in the AGENTS.md index"),
    ("docs/PLANTED.md", "# Planted\n\n" + "word " * 2001 + "\n", f"docs/PLANTED.md: 2003 words of prose against the {BUDGET_WORDS}-word budget"),
    ("docs/decisions/bad-name-planted.md", "# Bad\n", "records are named NNNN-short-kebab-title.md"),
    (
        "docs/decisions/0093-planted-with-a-title-so-long-that-it-runs-past-the-seventy-two-character-cap.md",
        "# 0093. Planted\n\nStatus: Accepted\nDate: 2026-01-01\n",
        f"the cap is {NAME_CAP}",
    ),
    (".github/workflows/PLANTED.yml", "on: push\njobs:\n  planted:\n    runs-on: ubuntu-latest\n    steps:\n      - uses: actions/checkout@v7\n", ".github/workflows/PLANTED.yml:6: actions/checkout@v7 is pinned by a name that can move"),
    (".github/workflows/PLANTED.yml", "on: push\njobs:\n  planted:\n    runs-on: ubuntu-latest\n    steps:\n      - uses: actions/checkout@3d3c42e5aac5ba805825da76410c181273ba90b1\n", ".github/workflows/PLANTED.yml:6: actions/checkout@3d3c42e5aac5ba805825da76410c181273ba90b1 names its commit and not its version"),
    ("edition/overlay/.github/workflows/PLANTED.yml", "on: push\njobs:\n  planted:\n    runs-on: ubuntu-latest\n    steps:\n      - uses: actions/checkout@v7\n", "edition/overlay/.github/workflows/PLANTED.yml:6: actions/checkout@v7 is pinned by a name that can move"),
]

# Plants appended to a living document, whose bytes are restored afterwards.
APPEND_PLANTS = [
    ("AGENTS.md", "\nNames `docs/GHOST-PLANTED.md` in passing.\n", "names `docs/GHOST-PLANTED.md`, which does not exist"),
    ("AGENTS.md", "\nNames `.github/workflows/GHOST-PLANTED.yml` in passing.\n", "names `.github/workflows/GHOST-PLANTED.yml`, which does not exist"),
    ("AGENTS.md", "\nLinks [nowhere](docs/NOWHERE-PLANTED.md) in passing.\n", "links to docs/NOWHERE-PLANTED.md, which does not resolve"),
    (
        "docs/ARCHITECTURE.md",
        "\n```text\nplanted/\n└── ghost_planted_file.py\n```\n",
        "the tree names ghost_planted_file.py, which exists nowhere in this repository",
    ),
    ("docs/BASELINE.md", "word " * 2001 + "\n", f"words of prose against the {BUDGET_WORDS}-word budget; split by fission"),
]

# Plants the tracked-tree checks can see; each is intent-to-added for one run.
TRACKED_PLANTS = [
    ("stray-planted/note.txt", "nobody gave this a room\n", "stray-planted/: exists in the tree but has no room"),
    ("ROGUE-PLANTED.txt", "nobody named this\n", "ROGUE-PLANTED.txt: sits at the root but neither the map nor the baseline names it"),
    ("docs/planted.png", "not a document\n", "docs/planted.png: docs/ holds markdown documents only"),
    ("docs/planted-folder/GUIDE.md", "# Guide\n", "docs/planted-folder/ has no row in the AGENTS.md index"),
    ("docs/planted-folder/GUIDE.md", "# Guide\n", "a file below a docs/ subfolder is a dated record named YYYY-MM-DD-short-kebab-title.md"),
    ("docs/PLANTED-DASHES.md", "\u2014 \u2014 \u2014\n", "docs/PLANTED-DASHES.md carries 3 em dashes; the budget is 2 per file"),
    ("docs/PLANTED-INVISIBLE.md", "a\u200bb\n", "docs/PLANTED-INVISIBLE.md:1: carries U+200B, an invisible character"),
    ("docs/PLANTED-CITED.md", "# Planted\n\nSee decision 0001 in passing.\n", "docs/PLANTED-CITED.md:3: cites record 0001 by bare number"),
    ("tests/planted_seam.py", "from unittest.mock import patch\n", "tests/planted_seam.py:1: patches a module with 'unittest.mock'; module mocking is banned"),
    ("tests/planted_fixture.py", "def planted(monkeypatch) -> None:\n    monkeypatch.setattr('os.sep', '/')\n", "tests/planted_fixture.py:1: patches a module with 'monkeypatch'"),
    ("tests/planted_patch.py", "@mock.patch('os.sep')\ndef planted() -> None: ...\n", "tests/planted_patch.py:1: patches a module with 'mock.patch'"),
    ("tests/planted_class.py", "from pytest import MonkeyPatch\n", "tests/planted_class.py:1: patches a module with 'MonkeyPatch'"),
    ("engines/planted/tests/planted_engine_seam.py", "from unittest.mock import patch\n", "engines/planted/tests/planted_engine_seam.py:1: patches a module with 'unittest.mock'"),
]

# A source file carrying one defect per docstring rule, planted under the first package root.
DOCSTRING_PLANT = (
    '"""A module docstring where none belongs."""\n\n\n'
    "def only_parameters(a: int, b: int) -> int:\n\n"
    '    """\n\n    Adds.\n\n\n    Parameters\n    ----------\n    a : int\n        One.\n\n    b\n        Two.\n\n    c : int\n        Three.\n\n    """\n\n'
    "    return a + b\n\n\n"
    "def bad_rhythm(a: int) -> int:\n"
    '    """Adds one.\n\n    Returns\n    -------\n    int\n    """\n'
    "    return a + 1\n\n\n"
    "def crowded_header(a: int) -> int:\n"
    '    """\n\n    Adds one.\n\n    """\n\n'
    "    return a + 1\n\n\n"
    "def crowded_opening(a: int) -> int:\n\n"
    '    """\n    Adds one.\n\n    """\n\n'
    "    return a + 1\n\n\n"
    "def crowded_closing(a: int) -> int:\n\n"
    '    """\n\n    Adds one.\n    """\n\n'
    "    return a + 1\n\n\n"
    "def crowded_body(a: int) -> int:\n\n"
    '    """\n\n    Adds one.\n\n    """\n'
    "    return a + 1\n\n\n"
    "def crowded_quote(a: int) -> int:\n\n"
    '    """\n\n    Adds one."""\n\n'
    "    return a + 1\n\n\n"
    "class Holder:\n\n"
    '    """\n\n    Holds.\n\n    Attributes\n    ----------\n    seen : int\n        Declared.\n\n    ghost : int\n        Not declared.\n\n    """\n\n'
    "    seen: int = 0\n\n\n"
    "def lists_unraised(a: int) -> int:\n\n"
    '    """\n\n    Adds one.\n\n\n    Parameters\n    ----------\n    a : int\n        One.\n\n\n    Returns\n    -------\n    int\n        The sum.\n\n\n    Raises\n    ------\n    ValueError\n        Never, which is the defect.\n\n    """\n\n'
    "    return a + 1\n\n\n"
    "def raises_unlisted(a: int) -> int:\n\n"
    '    """\n\n    Checks the sign.\n\n\n    Parameters\n    ----------\n    a : int\n        One.\n\n\n    Returns\n    -------\n    int\n        The same value.\n\n\n    Raises\n    ------\n    None.\n\n    """\n\n'
    "    if a < 0:\n        raise TypeError('negative')\n    return a\n\n\n"
    "def guarded_raise(a: int) -> int:\n\n"
    '    """\n\n    Raises and catches in one body.\n\n\n    Parameters\n    ----------\n    a : int\n        One.\n\n\n    Returns\n    -------\n    int\n        The value or zero.\n\n\n    Raises\n    ------\n    None.\n\n    """\n\n'
    "    try:\n        if a < 0:\n            raise ValueError('negative')\n    except ValueError:\n        return 0\n    return a\n"
)
DOCSTRING_EXPECTS = (
    "a module carries no docstring",
    "only_parameters documents ['Parameters'] alone",
    "only_parameters documents parameters ['a', 'b', 'c'] but its signature has ['a', 'b']",
    "only_parameters lists parameters without a type (b)",
    "bad_rhythm's docstring opens and closes with a triple quote alone on its line",
    "crowded_header's docstring follows a blank line after the header",
    "crowded_opening's docstring opens with a blank line after the triple quote",
    "crowded_closing's docstring closes with a blank line before the triple quote",
    "crowded_body's docstring is followed by a blank line before the body",
    "crowded_quote's docstring opens and closes with a triple quote alone on its line",
    "Holder's Attributes section stands after two blank lines",
    "Holder documents attributes ['ghost'] that the class does not declare",
    "lists_unraised lists ['ValueError'] under Raises but its body raises [] by name",
    "raises_unlisted lists [] under Raises but its body raises ['TypeError'] by name",
)
# A function in the plant whose raise is caught in its own body and whose section says None.; a finding naming it is a rule reading too much.
DOCSTRING_SILENT = "guarded_raise"
# Functions in the plant that each break one shape of the rhythm; a second finding on one is a shape read off the wrong line.
DOCSTRING_ONCE = ("crowded_header", "crowded_opening", "crowded_closing", "crowded_body", "crowded_quote")

UPSTREAM_HEAD = "# Upstream\n\nAligned to Planted at 0123456789ab.\n\nEvery entry is a lead, not a verdict.\n\n## Open\n\n"
UPSTREAM_PARTS_TEXT = (
    "**What it is.** x.\n\n**How the work surfaced it.** x.\n\n"
    "**Why it is believed better.** x.\n\n**Records checked.** None.\n"
)


def wrong(message: str) -> int:
    """Report one broken rule and count it."""
    print(f"WRONG: {message}")
    return 1


def expect(problems: list[str], needle: str, label: str) -> int:
    """Zero when a finding carries the needle, else one reported failure."""
    if any(needle in p for p in problems):
        return 0
    return wrong(f"{label} did not raise {needle!r}")


def expect_once(lines: list[str], needle: str, label: str) -> int:
    """Zero when exactly one line carries the needle, else one reported failure."""
    count = sum(needle in line for line in lines)
    if count == 1:
        return 0
    return wrong(f"{label} raised {needle!r} {count} times, not once")


class NotPlanted(Exception):
    """A git write a proof stands on was refused, so the proof has judged nothing; it carries the call, git's exit status and git's own words."""


# The git writes of the proofs that still stand, an index entry or a branch, each under the call that takes
# it back and beside what git said when a proof tried and was refused, empty until then. The proofs end with none.
PLANTED_IN_GIT: dict[tuple[str, ...], str] = {}


def refusal(*args: str, root: Path = ROOT, env: dict[str, str] | None = None) -> str:
    """One git write, never remembered and never read as an answer, which comes back as nothing when git did it and otherwise as the call, its exit status and what git said."""
    # The arguments are this script's own constants and git is the tool the family runs on.
    done = subprocess.run(["git", *args], cwd=root, env=env, capture_output=True, text=True, encoding="utf-8", errors="replace", check=False)  # noqa: S603, S607
    if done.returncode == 0:
        return ""
    return f"git {' '.join(args)} exited {done.returncode}: {' '.join(done.stderr.split()) or 'git said nothing'}"


def plant_git(made: tuple[str, ...], back: tuple[str, ...]) -> None:
    """Make one git write a proof stands on and keep the call that takes it back; a refusal stops the proof, because a plant git never held shows a rule neither working nor broken."""
    said = refusal(*made)
    if said:
        raise NotPlanted(said)
    PLANTED_IN_GIT[back] = ""


def unplant_git(back: tuple[str, ...]) -> None:
    """Take back one git write this run made and leave alone one it never made; a refusal is kept beside the call and named when the proofs end, so the rest of a cleanup still runs."""
    if back in PLANTED_IN_GIT:
        PLANTED_IN_GIT[back] = refusal(*back)
        if not PLANTED_IN_GIT[back]:
            del PLANTED_IN_GIT[back]


def track(rel: str) -> None:
    """Enter a planted path in the index by intent-to-add, so the checks that read the tracked tree see it."""
    plant_git(("add", "-N", "--", rel), ("rm", "--cached", "-q", "--", rel))


def untrack(rel: str) -> None:
    """Take a planted path out of the index again, where this run entered it."""
    unplant_git(("rm", "--cached", "-q", "--", rel))


def still_planted() -> list[str]:
    """Each git write of the proofs that still stands, as what git said in refusing its take-back, or as the take-back no proof asked for."""
    return [said or f"git {' '.join(back)} was never asked" for back, said in PLANTED_IN_GIT.items()]


def restore(path: Path, original: bytes | None) -> None:
    """Put a borrowed file back as it was, or remove it when it did not exist."""
    if original is None:
        path.unlink(missing_ok=True)
    else:
        path.write_bytes(original)


def remove_planted(path: Path, stop: Path) -> None:
    """Remove a planted file and every directory it emptied below the stop directory."""
    path.unlink(missing_ok=True)
    parent = path.parent
    while parent != stop and parent.exists() and not any(parent.iterdir()):
        parent.rmdir()
        parent = parent.parent


def judged_by(*named: Callable[..., object]) -> Callable[[Callable[[], int]], Callable[[], int]]:
    """Name the checks a proof's plants are judged by, so every run the proof asks for makes those checks alone.

    A plant that must raise a finding is judged by the check that raises it. A proof that names no
    check runs the whole audit. That is how a plant that every check must leave alone or read past
    is proved, because only the whole audit asks every check. A name the audit's list does not hold
    is refused where the proof is defined, because a plant judged by a check the audit never makes
    proves nothing of the audit.
    """
    strangers = [check.__name__ for check in named if check not in CHECKS]
    if strangers:
        raise ValueError(f"{', '.join(strangers)}: named by a proof and not among the audit's checks")

    def naming(proof: Callable[[], int]) -> Callable[[], int]:
        @wraps(proof)
        def judged() -> int:
            global NAMED
            held, NAMED = NAMED, named
            try:
                return proof()
            finally:
                NAMED = held

        return judged

    return naming


@judged_by(check_docs_zone, check_record_names, check_action_pins)
def prove_file_plants() -> int:
    """Each untracked plant raises its finding and leaves no trace."""
    failures = 0
    for rel, content, needle in FILE_PLANTS:
        target = ROOT / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content, encoding="utf-8")
        try:
            failures += expect(run()[0], needle, f"plant {rel}")
        finally:
            remove_planted(target, ROOT)
    return failures


@judged_by(check_documents)
def prove_append_plants() -> int:
    """Each plant appended to a living document raises its finding, and the document's bytes come back."""
    failures = 0
    for rel, appended, needle in APPEND_PLANTS:
        target = ROOT / rel
        if not target.exists():
            print(f"append plant skipped: {rel} is not in this tree")
            continue
        original = target.read_bytes()
        target.write_bytes(original + appended.encode())
        try:
            failures += expect(run()[0], needle, f"plant on {rel}")
        finally:
            target.write_bytes(original)
    return failures


@judged_by(check_documents, check_version_story, advise_forms)
def prove_unlisted_document() -> int:
    """A flat document under docs/ that the list of living documents does not name is held to its paths, its links, its trees, its floor claim and its form like one the list names, each finding raised once; a document the list names is not judged a second time, and a file under docs/ that is no document is not read as one."""
    declared = declared_python()
    listed = ROOT / "docs/BASELINE.md"
    if not listed.exists():
        print("unlisted document plant skipped: no docs/BASELINE.md in this tree")
        return 0
    claimed = "3.11" if declared != "3.11" else "3.12"
    names = ", ".join(f"`planted_{n}`" for n in range(DENSE_PARAGRAPH))
    rel = "docs/PLANTED-UNLISTED.md"
    stray = ROOT / "docs/PLANTED-UNLISTED.txt"
    original = listed.read_bytes()
    try:
        (ROOT / rel).write_text(
            "# Planted\n\nNames `docs/GHOST-PLANTED.md` and links [nowhere](NOWHERE-PLANTED.md) in passing.\n\n"
            "```text\nplanted/\n└── ghost_planted_file.py\n```\n\n"
            f"Requires Python {claimed}+ here.\n\nThe planted paragraph names {names} in one breath.\n",
            encoding="utf-8",
        )
        stray.write_text("Names `docs/GHOST-TEXT-PLANTED.md` in passing.\n", encoding="utf-8")
        listed.write_bytes(original + b"\nNames `docs/GHOST-LISTED-PLANTED.md` in passing.\n")
        problems, advice, _ = run()
        wanted = [
            f"{rel}:3: names `docs/GHOST-PLANTED.md`, which does not exist",
            f"{rel}:3: links to NOWHERE-PLANTED.md, which does not resolve",
            f"{rel}:7: the tree names ghost_planted_file.py, which exists nowhere in this repository",
            f"{rel}:12: this paragraph names {DENSE_PARAGRAPH} references",
            "names `docs/GHOST-LISTED-PLANTED.md`, which does not exist",
        ]
        if declared is not None:
            wanted.append(f"{rel}: claims Python {claimed}+ while the tree declares {declared}")
        failures = sum(expect_once(problems + advice, needle, "the plant of an unlisted document") for needle in wanted)
        if any("GHOST-TEXT-PLANTED" in line for line in problems):
            failures += wrong("a file under docs/ that is no document was held to its paths")
        return failures
    finally:
        listed.write_bytes(original)
        stray.unlink(missing_ok=True)
        (ROOT / rel).unlink(missing_ok=True)


# Rows the invariants proof inserts below the ledger's header, each with the finding its own line must raise;
# a row whose finding is None must pass, and the review row among them must also be advised.
INVARIANT_PLANTS = [
    ("| Planted claim with a ghost holder. | `docs/GHOST-PLANTED.md` | listed cases |", "holder docs/GHOST-PLANTED.md is not a tracked file"),
    ('| Planted claim with a missing needle. | `AGENTS.md` "planted needle nobody wrote" | listed cases |', "does not contain 'planted needle nobody wrote'"),
    ('| Planted claim with a rung off the list. | `AGENTS.md` "Documentation index" | proved |', "rung 'proved' is not one of"),
    ("| Planted claim held by review under another rung. | review | impossible |", "a holder of review pairs only with the rung review"),
    ('| Planted claim with a file holder under the review rung. | `AGENTS.md` "Documentation index" | review |', "the rung review pairs only with a holder of review"),
    ("| Planted claim short of a cell. | review |", "three cells and none empty"),
    ("| Planted claim with an empty cell. |  | listed cases |", "three cells and none empty"),
    ("| Planted claim with a holder out of backticks. | AGENTS.md | listed cases |", "a holder is a tracked path in backticks"),
    ("| Planted claim with a needle out of quotes. | `AGENTS.md` Documentation index | listed cases |", "a holder is a tracked path in backticks"),
    ("| Planted claim held by review. | review | review |", None),
    ('| Planted legal claim with a needle. | `AGENTS.md` "Documentation index" | listed cases |', None),
    ("| Planted legal claim held by a whole file. | `AGENTS.md` | listed cases |", None),
]


@judged_by(check_invariants)
def prove_invariant_plants() -> int:
    """Each malformed or unbound row raises its finding at its own line, a legal row raises none, the review row is advised, a ledger without its header is reported, and the bytes come back."""
    ledger = ROOT / "docs/INVARIANTS.md"
    if not ledger.exists():
        print("invariant plants skipped: no docs/INVARIANTS.md in this tree")
        return 0
    original = ledger.read_bytes()
    lines = original.decode("utf-8").replace("\r\n", "\n").split("\n")
    separator = lines.index(INVARIANTS_HEADER) + 1
    planted = [row for row, _ in INVARIANT_PLANTS]
    ledger.write_bytes("\n".join(lines[: separator + 1] + planted + lines[separator + 1 :]).encode("utf-8"))
    failures = 0
    try:
        problems, advice, _ = run()
        for offset, (row, needle) in enumerate(INVARIANT_PLANTS):
            where = f"docs/INVARIANTS.md:{separator + 2 + offset}:"
            if needle is not None:
                failures += expect([p for p in problems if p.startswith(where)], needle, f"invariant plant {row!r}")
            elif any(p.startswith(where) for p in problems):
                failures += wrong(f"the legal invariant row {row!r} was reported")
        failures += expect(advice, "held by review alone", "the review row")
        ledger.write_bytes("\n".join(line for line in lines if line != INVARIANTS_HEADER).encode("utf-8"))
        failures += expect(run()[0], f"docs/INVARIANTS.md: no table under the header {INVARIANTS_HEADER}", "a ledger without its header")
    finally:
        ledger.write_bytes(original)
    return failures


@judged_by(check_rooms, check_docs_zone, check_em_dashes, check_invisible, check_bare_citations, check_seams)
def prove_tracked_plants() -> int:
    """Each plant the tracked-tree checks read raises its finding; nothing reaches a commit."""
    failures = 0
    for rel, content, needle in TRACKED_PLANTS:
        target = ROOT / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content, encoding="utf-8")
        try:
            track(rel)
            failures += expect(run()[0], needle, f"tracked plant {rel}")
        finally:
            untrack(rel)
            remove_planted(target, ROOT)
    return failures


def prove_owned_citation_line() -> int:
    """A tracked line carrying a bare record number beside the same number with its owner raises nothing, so a form kept byte for byte is answered by the comment beside it."""
    rel = "docs/PLANTED-OWNED.md"
    target = ROOT / rel
    target.write_text("# Planted\n\nThe wire form is \"decision 0001\", the style's decision 0001, Planted.\n", encoding="utf-8")
    try:
        track(rel)
        noise = [p for p in run()[0] if rel in p and "by bare number" in p]
        if not noise:
            return 0
        return wrong(f"an owned citation on the same line was reported as bare: {noise}")
    finally:
        untrack(rel)
        remove_planted(target, ROOT)


# What the proof of the byte rule plants for one run: a document a check reads itself, with the byte on its fourth
# line, and five files the rule leaves alone, one that is no text, one the attributes file declares generated, one in
# the inherited folder, one in a project kept inside this one, which that project's own audit reads, and one git
# tracks and the tree no longer holds.
FOREIGN = b"A line with the byte \xe9 in it, saved in a one-byte encoding.\n"
BYTE_DOCUMENT, BYTE_DECLARED, BYTE_GONE = "docs/PLANTED-BYTES.md", "docs/PLANTED-DECLARED-BYTES.md", "planted-gone.txt"
BYTE_PLANTS = {
    BYTE_DOCUMENT: b"# Planted\n\nA line.\n" + FOREIGN + b"A last line.\n",
    BYTE_DECLARED: FOREIGN,
    "planted-bytes.bin": b"\0" + FOREIGN,
    "docs/inherited/0001-planted-bytes.md": b"# 0001. Planted\n\n" + FOREIGN,
    "planted-kept/AGENTS.md": b"# Planted guide\n",
    "planted-kept/notes.txt": FOREIGN,
    BYTE_GONE: FOREIGN,
}


def prove_foreign_bytes() -> int:
    """A tracked document holding a byte outside UTF-8 is named by its file and line while the run reads on to the document's other finding, and a file that is no text, a declared one, an inherited one, one in a project kept inside this one and one the tree no longer holds are named for no byte; every plant and the declaration leave."""
    attributes = ROOT / ".gitattributes"
    original = attributes.read_bytes() if attributes.exists() else None
    failures = 0
    try:
        attributes.write_bytes((original or b"") + f"\n{BYTE_DECLARED} linguist-generated\n".encode())
        for rel, data in BYTE_PLANTS.items():
            (ROOT / rel).parent.mkdir(parents=True, exist_ok=True)
            (ROOT / rel).write_bytes(data)
            track(rel)
        (ROOT / BYTE_GONE).unlink()
        problems = run()[0]
        failures += expect(problems, f"{BYTE_DOCUMENT}:4: {FOREIGN_BYTE}", "a tracked document holding a byte outside UTF-8")
        failures += expect(problems, f"{BYTE_DOCUMENT}: not registered in the AGENTS.md index", "the same document, read past its byte")
        named = sorted(p.split(":", 1)[0] for p in problems if FOREIGN_BYTE in p)
        if named != [BYTE_DOCUMENT]:
            failures += wrong(f"the byte rule named {named}, where one document alone holds a byte it judges")
    finally:
        for rel in BYTE_PLANTS:
            untrack(rel)
            remove_planted(ROOT / rel, ROOT)
        restore(attributes, original)
    return failures


def prove_declared_dashes() -> int:
    """A tracked file over the budget, carrying an invisible character and a banned word, that the attributes file declares linguist-generated raises nothing and is advised nothing, and the file and the declaration both leave."""
    attributes = ROOT / ".gitattributes"
    original = attributes.read_bytes() if attributes.exists() else None
    rel = "docs/PLANTED-DECLARED.md"
    target = ROOT / rel
    attributes.write_bytes((original or b"") + f"\n{rel} linguist-generated\n".encode())
    target.write_text("\u2014 \u2014 \u2014 \u200b\nWe delve into it here.\n", encoding="utf-8")
    try:
        track(rel)
        outcome = run()
        noise = [p for p in outcome[0] if rel in p and "carries" in p]
        noise += [a for a in outcome[1] if rel in a and "inflated vocabulary" in a]
        if not noise:
            return 0
        return wrong(f"a declared file over the budget was counted or advised: {noise}")
    finally:
        untrack(rel)
        remove_planted(target, ROOT)
        restore(attributes, original)


# What the proof plants for a run: a project's guide, an audit of its own, a file carrying every defect the
# prose checks hold, one to a line after the first, a project of its own keeping, which is its audit's to
# hold and never this one's, and a file beside the folder whose name opens as the folder's does.
NESTED_PLANT = "nested-planted"
NESTED_PARTS = {
    "guide": (f"{NESTED_PLANT}/AGENTS.md", "# Planted guide\n"),
    "audit": (f"{NESTED_PLANT}/scripts/audit_docs.py", "# Planted\n"),
    "notes": (f"{NESTED_PLANT}/notes.md", "\u2014 \u2014 \u2014 \u200b\nSee decision 0001 in passing.\nWe delve into it here.\nThe reciever waits here.\n"),  # codespell:ignore reciever
    "inner": (f"{NESTED_PLANT}/inner/AGENTS.md", "# Planted inner guide\n"),
    "beside": (f"{NESTED_PLANT}.md", "\u2014 \u2014 \u2014\n"),
}


def planted_nest(parts: tuple[str, ...]) -> tuple[list[str], list[str]]:
    """The findings and the advice that name the plant, with the named parts planted and tracked for one run."""
    rels = [NESTED_PARTS[part][0] for part in parts]
    try:
        for part, rel in zip(parts, rels, strict=True):
            target = ROOT / rel
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(NESTED_PARTS[part][1], encoding="utf-8")
            track(rel)
        with run_memory():
            problems, advice, _ = run()
            advise_spelling(advice)
    finally:
        for rel in rels:
            untrack(rel)
            remove_planted(ROOT / rel, ROOT)
    return [p for p in problems if NESTED_PLANT in p], [a for a in advice if NESTED_PLANT in a]


def prove_nested_project() -> int:
    """Under a guide and an audit of its own a planted project's file raises nothing here, and neither does a project it keeps, while its folder still needs a room and a file beside it is still read; a guide with no audit beside it fails; and the same file under no guide is read."""
    problems, advice = planted_nest(("guide", "audit", "notes", "inner", "beside"))
    noise = [line for line in problems + advice if "notes.md" in line or "/inner/" in line or "carries a guide of its own" in line]
    failures = wrong(f"a project kept inside this one was read past its folder or asked for the audit it carries: {noise}") if noise else 0
    failures += expect(problems, f"{NESTED_PLANT}/: exists in the tree but has no room", "the folder of a project kept inside this one")
    failures += expect(problems, f"{NESTED_PLANT}.md carries 3 em dashes", "a file beside a project kept inside this one")
    failures += expect(problems, f"{NESTED_PLANT}/: {UNNAMED}", "a project kept inside this one that no workflow names")
    problems, _ = planted_nest(("guide", "notes"))
    failures += expect(problems, f"{NESTED_PLANT}/: carries a guide of its own and no docs audit", "a guide with no audit beside it")
    problems, advice = planted_nest(("notes",))
    if any(UNNAMED in p for p in problems):
        failures += wrong("a folder under no guide was asked for a workflow that names it")
    for needle in ("notes.md carries 3 em dashes", "notes.md:1: carries U+200B", "notes.md:2: cites record 0001 by bare number"):
        failures += expect(problems, needle, "a file under no guide")
    failures += expect(advice, "notes.md:3: inflated vocabulary", "a file under no guide")
    if shutil.which("codespell") is None:
        print("kept project spelling case skipped: codespell is not on PATH")
        return failures
    return failures + expect(advice, "reciever ==> receiver", "a file under no guide")  # codespell:ignore reciever


# The proof's repository keeps its project in a folder, as a seat is kept in its family's, so the workflows read
# are the ones at the repository's top and never the project's own. Each folder beside the audit's own is a
# project kept inside that project. The workflows name five of them in the ways a step can and brush past the rest.
WORKFLOW_NAMED = ("below", "by-cd", "by-key", "quoted", "under-longer")
WORKFLOW_UNNAMED = ("after-code", "at-start", "dotted", "dotted-before", "hyphened", "in-comment", "in-own-folder", "in-text", "longer", "prefixed", "v1.2", "word")


def workflow_plants(prefix: str) -> dict[str, str]:
    """The proof's files at the repository's top, two workflows and a file beside them that is none, and the project's own workflow, which runs nowhere."""
    first = (
        "on: push\njobs:\n  planted:\n    runs-on: ubuntu-latest\n    defaults:\n      run:\n"
        f"        working-directory: {prefix}by-key\n    steps:\n"
        f"      - run: cd {prefix}by-cd && make\n"
        f"      - run: make -C Seat/{prefix}under-longer\n"
        f"      - run: cat {prefix}below/notes.txt\n"
        f"      - run: make # {prefix}after-code\n"
        f"      # {prefix}in-comment has no steps yet\n"
        f"# {prefix}at-start has none either\n"
        f"      - run: ls {prefix}longer-name {prefix}dotted.old {prefix}wordy un{prefix}prefixed un-{prefix}hyphened un.{prefix}dotted-before {prefix}v1x2\n"
    )
    return {
        ".github/workflows/ci.yml": first,
        ".github/workflows/more.yaml": f'on: push\njobs:\n  second:\n    runs-on: ubuntu-latest\n    steps:\n      - run: cd "{prefix}quoted" && make\n',
        ".github/workflows/notes.txt": f"{prefix}in-text\n",
        "seat/.github/workflows/ci.yml": f"on: push\njobs:\n  own:\n    runs-on: ubuntu-latest\n    steps:\n      - run: cd {prefix}in-own-folder && make\n",
    }


def prove_workflow_names() -> int:
    """A copy of this audit, kept in a folder of a repository of the proof's own making, names exactly the kept projects no workflow at the repository's top names."""
    with tempfile.TemporaryDirectory() as scratch:
        top = Path(scratch)
        fixture_git(top, "init", "-q")
        fixture_git(top, "config", "core.autocrlf", "false")
        plants = workflow_plants("") | {f"seat/{name}/{GUIDE}": "# Planted\n" for name in (*WORKFLOW_NAMED, *WORKFLOW_UNNAMED)}
        for rel, text in plants.items():
            (top / rel).parent.mkdir(parents=True, exist_ok=True)
            (top / rel).write_bytes(text.encode())
        (top / "seat" / AUDIT_HOME).parent.mkdir(parents=True, exist_ok=True)
        (top / "seat" / AUDIT_HOME).write_bytes(Path(__file__).read_bytes())
        fixture_git(top, "add", "-A")
        fixture_git(top, "-c", "user.name=selftest", "-c", "user.email=selftest@example.invalid", "-c", "commit.gpgsign=false", "commit", "-q", "-m", "fixture")
        # The interpreter is this one and the script is this file's own copy.
        done = subprocess.run([sys.executable, AUDIT_HOME], cwd=top / "seat", env=fixture_env(), capture_output=True, text=True, encoding="utf-8", errors="replace", check=False)  # noqa: S603
    named = sorted(line.split("/: ", 1)[0] for line in done.stdout.splitlines() if UNNAMED in line)
    if named == sorted(WORKFLOW_UNNAMED):
        return 0
    return wrong(f"of the projects kept in the proof's repository the audit named {named or done.stderr.strip()[-200:]} as ones no workflow names, where {sorted(WORKFLOW_UNNAMED)} are")


def prove_overlay_guide() -> int:
    """A guide the editions lay over a cut makes no project of the overlay folder, so it is read as this project's own file and no audit is asked of it."""
    rel = "edition/overlay/AGENTS.md"
    target = ROOT / rel
    if target.exists():
        print("overlay guide plant skipped: this project's editions already lay a guide")
        return 0
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text("# A public guide\n\n\u2014 \u2014 \u2014\n", encoding="utf-8")
    try:
        track(rel)
        problems = run()[0]
    finally:
        untrack(rel)
        remove_planted(target, ROOT)
    failures = expect(problems, f"{rel} carries 3 em dashes", "a guide in the overlay folder")
    if any("carries a guide of its own" in p for p in problems):
        failures += wrong("the overlay folder was read as a project kept inside this one")
    return failures


@judged_by(check_em_dashes)
def prove_record_dashes() -> int:
    """A record over the budget born in this working tree is judged; one born before the rule arrived is left to history, so the rehearsal proves that half."""
    decisions = ROOT / "docs/decisions"
    if not decisions.is_dir():
        print("record dash plant skipped: no docs/decisions in this tree")
        return 0
    rel = f"docs/decisions/{free_number(decisions, 900)}-planted-dashes.md"
    target = ROOT / rel
    target.write_text(f"# {rel[15:19]}. Planted dashes\n\nStatus: Accepted\nDate: 2026-01-01\n\n\u2014 \u2014 \u2014\n", encoding="utf-8")
    try:
        track(rel)
        return expect(run()[0], f"{rel} carries 3 em dashes; the budget is {EM_DASH_BUDGET} per file", "a record over the budget born now")
    finally:
        untrack(rel)
        target.unlink(missing_ok=True)


@judged_by(check_docs_zone)
def prove_twin_numbers() -> int:
    """Two records sharing one number are reported, naming both."""
    taken = {p.name[:4] for p in (ROOT / "docs/decisions").glob("*.md")}
    free = next(f"{n:04d}" for n in range(900, 10000) if f"{n:04d}" not in taken)
    twins = [ROOT / f"docs/decisions/{free}-planted-twin-{side}.md" for side in ("a", "b")]
    try:
        for twin in twins:
            twin.write_text(f"# {free}. Planted twin\n\nStatus: Accepted\nDate: 2026-01-01\n", encoding="utf-8")
        return expect(run()[0], f"share the number {free}", "the twin records")
    finally:
        for twin in twins:
            twin.unlink(missing_ok=True)


def state_variants() -> list[tuple[str, str, str]]:
    """Each STATE.md plant as a replacement pair and the finding it raises."""
    six = "".join(f"- Planted in-flight work {n} ({date.today().isoformat()})\n" for n in range(6))
    return [
        ("## Next", "## Queue", "not the four the schema fixes"),
        ("## Blocked\n", "## Blocked\n\n- Planted stale blocked work (2025-01-01)\n", f"against the {HORIZON_DAYS}-day horizon of Blocked"),
        ("## Now\n", "## Now\n\n" + six, f"entries against the cap of {NOW_CAP}"),
    ]


@judged_by(check_documents)
def prove_state_plants() -> int:
    """The STATE schema's decidable rules fire: the four sections, the horizon, and the cap on Now."""
    state = ROOT / "STATE.md"
    if not state.exists():
        print("STATE plants skipped: no STATE.md in this tree")
        return 0
    failures = 0
    original = state.read_bytes()
    text = original.decode("utf-8").replace("\r\n", "\n")
    for old, new, needle in state_variants():
        if old not in text:
            failures += wrong(f"STATE.md lacks {old!r}, so its plant cannot be placed")
            continue
        state.write_bytes(text.replace(old, new, 1).encode())
        try:
            failures += expect(run()[0], needle, f"STATE plant {needle!r}")
        finally:
            state.write_bytes(original)
    return failures


def fixture_env(**extra: str) -> dict[str, str]:
    """The environment without a variable that names another repository, so a tree of a proof's own making answers for itself."""
    return {name: value for name, value in os.environ.items() if not name.startswith("GIT_")} | extra


def fixture_git(root: Path, *args: str, day: date | None = None) -> None:
    """One git call in a tree of a proof's own making, a commit dated at noon of the day given; a refusal stops the proof in git's own words."""
    dated = {} if day is None else dict.fromkeys(("GIT_AUTHOR_DATE", "GIT_COMMITTER_DATE"), f"{day.isoformat()}T12:00:00")
    said = refusal(*args, root=root, env=fixture_env(**dated))
    if said:
        raise NotPlanted(said)


# The entries the queue-age proof plants, each beside the empty line of the section it takes the place of.
AGED_NEXT = ("- Nothing queued.", "- Planted queued work that stands")
AGED_DEFERRED = ("- Nothing deferred.", "- Planted deferred work a day short")
AGED_NOW = ("- Nothing in flight.", "- Planted in-flight work that stands")
AUDIT_HOME = "scripts/audit_docs.py"


def aged_state(day: date, entries: tuple[tuple[str, str], ...]) -> bytes:
    """A legal state file holding the entries given, each in place of its section's empty line and dated the day given."""
    text = STATE_CANON
    for empty, entry in entries:
        text = text.replace(f"{empty}\n", f"{entry} ({day.isoformat()})\n")
    return text.encode("utf-8")


def aged_findings(commits: list[tuple[int, bool, tuple[tuple[str, str], ...]]], today: date) -> list[str]:
    """What a copy of this audit names as standing too long in a repository of the proof's own making.

    Each commit is dated that many days before today and brings the entries given, with the audit
    where it says so, and the entries are dated today on disk, the way an entry is kept alive
    without a change of text. No plant can give this tree's own history an old entry.
    """
    with tempfile.TemporaryDirectory() as scratch:
        root = Path(scratch)
        fixture_git(root, "init", "-q")
        fixture_git(root, "config", "core.autocrlf", "false")
        for days, with_audit, entries in commits:
            day = today - timedelta(days=days)
            if with_audit:
                (root / AUDIT_HOME).parent.mkdir(exist_ok=True)
                (root / AUDIT_HOME).write_bytes(Path(__file__).read_bytes())
            (root / "STATE.md").write_bytes(aged_state(day, entries))
            fixture_git(root, "add", "-A")
            fixture_git(root, "-c", "user.name=selftest", "-c", "user.email=selftest@example.invalid", "-c", "commit.gpgsign=false", "commit", "-q", "-m", "fixture", day=day)
        (root / "STATE.md").write_bytes(aged_state(today, commits[-1][2]))
        # The interpreter is this one and the script is this file's own copy.
        done = subprocess.run([sys.executable, AUDIT_HOME], cwd=root, env=fixture_env(), capture_output=True, text=True, encoding="utf-8", errors="replace", check=False)  # noqa: S603
    return [line for line in done.stdout.splitlines() if "has stood unchanged" in line]


# The environment of a machine whose own text encoding carries no more than ASCII, with the interpreter told not
# to rescue it, and a hyphen no single-byte encoding of the West holds, written by its number so this file stays plain.
PLAIN_LOCALE = {"PYTHONUTF8": "0", "PYTHONCOERCECLOCALE": "0", "LC_ALL": "C", "LANG": "C"}
OUTSIDE = "\u2010"


def prove_plain_locale() -> int:
    """A character the machine's own encoding lacks is read from git and printed whole, by a copy of this audit in a repository of the proof's own making."""
    record = "# 0001. Planted record\n\nStatus: Accepted\nDate: 2026-01-01\n\n## Context\n\nA planted line.\n"
    upstream = (
        "# Upstream\n\nAligned to Planted at 0123456789ab.\n\nEvery entry is a lead, not a verdict.\n\n## Open\n\n"
        f"### {date.today().isoformat()} Planted {OUTSIDE} entry\n\nPin: 0123456789ab\n\n**What it is.** x.\n"
    )
    with tempfile.TemporaryDirectory() as scratch:
        root = Path(scratch)
        fixture_git(root, "init", "-q")
        fixture_git(root, "config", "core.autocrlf", "false")
        # The record is committed with one byte that is no UTF-8 at all, as a file in another encoding would hold.
        for rel, data in ((AUDIT_HOME, Path(__file__).read_bytes()), ("docs/decisions/0001-planted-record.md", record.encode() + b"A byte \xff apart.\n"), ("docs/UPSTREAM.md", upstream.encode())):
            (root / rel).parent.mkdir(parents=True, exist_ok=True)
            (root / rel).write_bytes(data)
        fixture_git(root, "add", "-A")
        fixture_git(root, "-c", "user.name=selftest", "-c", "user.email=selftest@example.invalid", "-c", "commit.gpgsign=false", "commit", "-q", "-m", "fixture")
        # The change brings the hyphen in and takes that byte's line away, so git's answer holds both and the file on disk is sound.
        (root / "docs/decisions/0001-planted-record.md").write_bytes(record.replace("A planted line.", f"A planted {OUTSIDE} line.").encode())
        # The interpreter is this one and the script is this file's own copy.
        done = subprocess.run([sys.executable, AUDIT_HOME], cwd=root, env=fixture_env(**PLAIN_LOCALE), capture_output=True, text=True, encoding="utf-8", errors="replace", check=False)  # noqa: S603
    failures = 0
    for needle, did in (("edited beyond its Status line in the working tree", "read a record's change that holds"), (f"Planted {OUTSIDE} entry", "print an entry's title that holds")):
        if needle not in done.stdout:
            failures += wrong(f"under a plain locale the audit did not {did} a character outside it, and said {(done.stderr or done.stdout).strip()[-160:]!r}")
    return failures


def prove_folder_named_as_file() -> int:
    """A folder under docs/ named like a markdown file, among the flat documents or among the records, is named by a copy of this audit in a tree of the proof's own making, and the audit ends there with a verdict, where a check that opened the folder as a file would end the run with a trace."""
    planted = ("docs/PLANTED-FOLDER.md", "docs/decisions/0001-planted-folder.md")
    with tempfile.TemporaryDirectory() as scratch:
        root = Path(scratch)
        (root / AUDIT_HOME).parent.mkdir(parents=True)
        (root / AUDIT_HOME).write_bytes(Path(__file__).read_bytes())
        for rel in planted:
            (root / rel).mkdir(parents=True)
        # The interpreter is this one and the script is this file's own copy.
        done = subprocess.run([sys.executable, AUDIT_HOME], cwd=root, env=fixture_env(), capture_output=True, text=True, encoding="utf-8", errors="replace", check=False)  # noqa: S603
    failures = sum(expect(done.stdout.splitlines(), f"{rel}/: is a folder named like a markdown file", "a folder named like a markdown file") for rel in planted)
    if done.returncode != 1 or "Traceback" in done.stderr or "2 problem(s)" not in done.stdout:
        failures += wrong(f"over two folders named like markdown files the audit ended with status {done.returncode} and said {(done.stderr or done.stdout).strip()[-160:]!r}")
    return failures


def prove_red_exit() -> int:
    """A copy of this audit over a folder that holds nothing else names what the folder lacks and ends with a failing status, which is all a workflow reads of a run."""
    with tempfile.TemporaryDirectory() as scratch:
        root = Path(scratch)
        (root / AUDIT_HOME).parent.mkdir(parents=True)
        (root / AUDIT_HOME).write_bytes(Path(__file__).read_bytes())
        # The interpreter is this one and the script is this file's own copy.
        done = subprocess.run([sys.executable, AUDIT_HOME], cwd=root, env=fixture_env(), capture_output=True, text=True, encoding="utf-8", errors="replace", check=False)  # noqa: S603
    failures = expect(done.stdout.splitlines(), "no app/ or src/ package tree exists", "a folder that holds no package tree")
    failures += expect(done.stdout.splitlines(), "check_state did not run: STATE.md is absent from this tree", "a folder that holds no state file")
    if done.returncode != 1 or "Traceback" in done.stderr or "problem(s). The tree disagrees with its own conventions." not in done.stdout:
        failures += wrong(f"over a folder that holds nothing but the audit, the run ended with status {done.returncode} and said {(done.stderr or done.stdout).strip()[-160:]!r}")
    return failures


# The alignment proof's repository holds its projects each in a folder, with a copy of this audit, an edition tool, a
# guide whose index marks one document frozen and one not, an upstream file, a record that names a commit and a state
# file. Its three commits are dated a day past the horizon, on the horizon's own day and ten days ago, so every age
# stands at its edge, and one project's audit stands on disk alone, in no commit.
ALIGNED_AT, ELSEWHERE = "0123456789ab", "ba9876543210"
ALIGNED_GUIDE = "# Planted\n\n| Document | What it is |\n| --- | --- |\n| [docs/RULES.md](docs/RULES.md) | The rules. Frozen; do not edit. |\n| [docs/NOTES.md](docs/NOTES.md) | Notes. |\n"
POSTPONING = f"- Re-alignment past `{ALIGNED_AT}` is postponed, because the planted freeze holds"


def aligned_project(at: str = f"at `{ALIGNED_AT}`", recorded: str = ALIGNED_AT, deferred: str = "") -> dict[str, bytes]:
    """One planted project's files, aligned where the words say, with a record naming the commit given and the state file's Deferred section holding the entry given."""
    return {
        AUDIT_HOME: Path(__file__).read_bytes(),
        "scripts/cut_edition.py": b"# The planted edition tool.\n",
        "AGENTS.md": ALIGNED_GUIDE.encode(),
        "docs/RULES.md": b"# Rules\n\nA planted rule.\n",
        "docs/NOTES.md": b"# Notes\n\nA planted note.\n",
        "docs/UPSTREAM.md": f"# Upstream\n\nAligned to Planted {at}.\n\nEvery entry is a lead, not a verdict.\n\n## Open\n\nNothing open.\n".encode(),
        "docs/decisions/0001-planted-alignment.md": f"# 0001. Planted alignment\n\nStatus: Accepted\nDate: 2026-01-01\n\nAligned at {recorded}.\n".encode(),
        "STATE.md": (STATE_CANON.replace("- Nothing deferred.\n", deferred) if deferred else STATE_CANON).encode(),
    }


def alignment_commits(today: date) -> list[tuple[int | None, dict[str, dict[str, bytes]]]]:
    """The proof's three commits, each as its age in days and the files it writes in each project's folder, and last the files that stand on disk in no commit."""
    unruled = b"# The audit stands on disk alone, in no commit.\n"
    # Two projects hold no upstream file, one whose commit carries its style's records and one that carries none.
    bare = {name: data for name, data in aligned_project().items() if name != "docs/UPSTREAM.md"}
    first = {
        "aged": aligned_project(),
        "bare": bare,
        "fileless": bare | {"docs/inherited/0001-planted.md": b"# 0001. Planted\n"},
        "postponed": aligned_project(deferred=f"{POSTPONING} ({today.isoformat()})\n"),
        "respelled": aligned_project(at=f"at {ALIGNED_AT[:7]}", recorded=ALIGNED_AT[:7]),
        "moved": aligned_project(at=f"at `{ELSEWHERE}`", recorded=ELSEWHERE),
        "late": aligned_project() | {AUDIT_HOME: b"# The audit arrives with the third commit.\n"},
        "unruled": aligned_project() | {AUDIT_HOME: unruled},
        "arrow": aligned_project(at="at the host's own commit"),
    }
    second = {"fresh": aligned_project(), "unrecorded": aligned_project(recorded=ELSEWHERE), "drifted": aligned_project(), "carried": aligned_project(), "noted": aligned_project()}
    # One project's state file still postpones a re-alignment past a commit the project is no longer aligned to.
    second["answered"] = aligned_project(deferred=f"{POSTPONING.replace(ALIGNED_AT, ELSEWHERE)} ({today.isoformat()})\n")
    entry = f"### {today.isoformat()} A planted repair\n\nKind: defect\nPin: {ALIGNED_AT}\n\nThe repair stands in `docs/RULES.md` until the template lands it.\n"
    changed = b"# Rules\n\nA planted rule, changed.\n"
    moved = aligned_project()
    third = {
        "respelled": {"docs/UPSTREAM.md": moved["docs/UPSTREAM.md"]},
        "moved": {"docs/UPSTREAM.md": moved["docs/UPSTREAM.md"], "docs/decisions/0002-planted-re-alignment.md": moved["docs/decisions/0001-planted-alignment.md"]},
        "late": {AUDIT_HOME: Path(__file__).read_bytes()},
        "arrow": {"docs/RULES.md": changed},
        "carried": {"docs/RULES.md": changed, "docs/UPSTREAM.md": moved["docs/UPSTREAM.md"].replace(b"Nothing open.\n", entry.encode())},
        # The changed file is named above the open entries, where the word carries nothing.
        "noted": {"docs/RULES.md": changed, "docs/UPSTREAM.md": moved["docs/UPSTREAM.md"].replace(b"a lead, not a verdict.\n", b"a lead, not a verdict, and `docs/RULES.md` is named here, above the open entries.\n")},
        "drifted": {
            "docs/RULES.md": changed,
            "docs/NOTES.md": b"# Notes\n\nA planted note, changed.\n",
            "AGENTS.md": ALIGNED_GUIDE.replace(" Frozen; do not edit.", "").encode(),
            "docs/inherited/0001-planted.md": b"# 0001. Planted\n",
            "scripts/cut_edition.py": b"# The planted edition tool, changed.\n",
            AUDIT_HOME: Path(__file__).read_bytes() + b"# A planted line the style never shipped.\n",
        },
    }
    return [(HORIZON_DAYS + 1, first), (HORIZON_DAYS, second), (10, third), (None, {"unruled": {AUDIT_HOME: Path(__file__).read_bytes()}})]


def alignment_said(project: Path) -> list[str]:
    """What a copy of this audit, run in one planted project, says of that project's alignment."""
    # The interpreter is this one and the script is this file's own copy.
    done = subprocess.run([sys.executable, AUDIT_HOME], cwd=project, env=fixture_env(GIT_OPTIONAL_LOCKS="0"), capture_output=True, text=True, encoding="utf-8", errors="replace", check=False)  # noqa: S603
    return sorted(line for line in done.stdout.splitlines() if any(words in line for words in (UNRECORDED, DRIFTED, OVERDUE, UPSTREAMLESS, ANSWERED)))


def alignment_findings(today: date) -> dict[str, list[str]]:
    """What a copy of this audit says of each planted project's alignment, in a repository of the proof's own making whose commits are dated to put every age at its edge."""
    with tempfile.TemporaryDirectory() as scratch:
        root = Path(scratch)
        fixture_git(root, "init", "-q")
        fixture_git(root, "config", "core.autocrlf", "false")
        for days, projects in alignment_commits(today):
            for rel, data in ((f"{project}/{name}", content) for project, files in projects.items() for name, content in files.items()):
                (root / rel).parent.mkdir(parents=True, exist_ok=True)
                (root / rel).write_bytes(data)
            if days is not None:
                fixture_git(root, "add", "-A")
                fixture_git(root, "-c", "user.name=selftest", "-c", "user.email=selftest@example.invalid", "-c", "commit.gpgsign=false", "commit", "-q", "-m", "fixture", day=today - timedelta(days=days))
        folders = sorted(path.name for path in root.iterdir() if path.name != ".git")
        # The copies only read the repository, so they run side by side, each told to leave the index as it finds it.
        with ThreadPoolExecutor() as pool:
            return dict(zip(folders, pool.map(alignment_said, (root / folder for folder in folders)), strict=True))


def prove_postponements() -> int:
    """The entry that postpones a re-alignment counts in the Deferred section alone, opening as the rule gives it, naming the aligned commit in any spelling and going on to a reason, and one that names another commit is named for it."""
    entry = f"{POSTPONING} (2026-01-01)\n"
    shapes = [
        (entry, True),
        (entry.replace("`", ""), True),
        (entry.replace(ALIGNED_AT, ALIGNED_AT[:7]), True),
        (entry.replace(ALIGNED_AT, ALIGNED_AT + "cdef"), True),
        (entry.replace(ALIGNED_AT, ELSEWHERE), False),
        (entry.replace(", because the planted freeze holds", ""), False),
        (entry.replace(", because the planted freeze holds", ", because"), False),
        (entry.replace("- Re-alignment", "- A planted note that Re-alignment"), False),
    ]
    failures = 0
    for line, counts in shapes:
        if postpones(STATE_CANON.replace("- Nothing deferred.\n", line), ALIGNED_AT) != counts:
            failures += wrong(f"the entry {line.strip()!r} under Deferred was {'not ' if counts else ''}read as postponing the re-alignment past {ALIGNED_AT}")
        stale = [named for _, named in stale_postponements(STATE_CANON.replace("- Nothing deferred.\n", line), ALIGNED_AT)]
        if stale != ([ELSEWHERE] if ELSEWHERE in line else []):
            failures += wrong(f"the entry {line.strip()!r} was read as postponing past {stale or 'no other commit'}, where {'another commit' if ELSEWHERE in line else 'none'} was due")
    if postpones(STATE_CANON.replace("- Nothing queued.\n", entry), ALIGNED_AT):
        failures += wrong("an entry under Next was read as postponing a re-alignment")
    return failures


def prove_alignment() -> int:
    """A project a day past the horizon is named and one on the horizon's day is not, a postponement in writing answers it and one past another commit is named, a commit spelled anew keeps its first day and one moved to starts a new one, a project older than the rule is counted from the rule's arrival and one the rule has not reached is not counted, a commit no record names is named, each file the style carries verbatim that changed since the alignment is named and no other, but for one an open entry carries, where a word above the open entries carries none, an arrow at its host's commit is left alone, and a project whose commit carries its style's records and no upstream file is named where one that carries neither is not."""
    today = date.today()
    said = alignment_findings(today)
    if date.today() != today:
        # The day turned while the proof ran, so every age it planted is a day off; the proof starts over.
        return prove_alignment()
    overdue = [f"docs/UPSTREAM.md: aligned at {ALIGNED_AT} for {HORIZON_DAYS + 1} days, past the {HORIZON_DAYS}-day horizon"]
    drifted = ["docs/RULES.md: differs", "docs/inherited/0001-planted.md: was not there", f"{AUDIT_HOME}: differs", "scripts/cut_edition.py: differs"]
    unrecorded = [f"docs/UPSTREAM.md: aligned at {ALIGNED_AT}, and {UNRECORDED}"]
    answered = [f"STATE.md:{STATE_CANON.split(chr(10)).index('- Nothing deferred.') + 1}: postpones the re-alignment past {ELSEWHERE}"]
    wanted = {"aged": overdue, "respelled": overdue, "drifted": drifted, "noted": drifted[:1], "unrecorded": unrecorded, "answered": answered, "fileless": [f"docs/UPSTREAM.md: {UPSTREAMLESS}"]}
    failures = 0
    for project in ("aged", "answered", "arrow", "bare", "carried", "drifted", "fileless", "fresh", "late", "moved", "noted", "postponed", "respelled", "unrecorded", "unruled"):
        found, starts = said.get(project, []), wanted.get(project, [])
        if len(found) != len(starts) or not all(line.startswith(start) for line, start in zip(found, starts, strict=False)):
            failures += wrong(f"of the planted project {project} the audit said {found or 'nothing'} of its alignment, where {starts or 'nothing'} was due")
    return failures + prove_postponements()


def prove_queue_age() -> int:
    """A queued entry a day past two horizons is named, while a deferred one a day short and one in flight are not, and an entry older than the rule is counted from the rule's arrival."""
    today = date.today()
    two = HORIZON_DAYS * 2
    stood = aged_findings([(two * 2, True, ()), (two + 1, False, (AGED_NEXT, AGED_NOW)), (two, False, (AGED_NEXT, AGED_NOW, AGED_DEFERRED))], today)
    younger = aged_findings([(two * 2, False, (AGED_NEXT,)), (HORIZON_DAYS // 3, True, (AGED_NEXT,))], today)
    if date.today() != today:
        # The day turned while the proof ran, so every age it planted is a day off; the proof starts over.
        return prove_queue_age()
    failures = 0
    if len(stood) != 1 or f"in Next for {two + 1} days" not in stood[0]:
        failures += wrong(f"of a queued entry a day past two horizons, a deferred one a day short and one in flight, the audit named {stood or 'none'}")
    if younger:
        failures += wrong(f"an entry older than the rule was counted from its own first day and named: {younger}")
    return failures


# A legal state file, every section holding its empty line, that the point plants are cut from.
STATE_CANON = "# Project State\n\n## Now\n\n- Nothing in flight.\n\n## Next\n\n- Nothing queued.\n\n## Deferred\n\n- Nothing deferred.\n\n## Blocked\n\n- Nothing blocked.\n"


def state_point_plants(today: date) -> list[tuple[str, str, str | None]]:
    """Each point of the STATE schema as a file cut from a legal one, named, with the finding it raises or None where it must raise none."""
    stamp = f"({today.isoformat()})"
    ago = {days: f"({(today - timedelta(days=days)).isoformat()})" for days in (NOW_HORIZON_DAYS, 60, HORIZON_DAYS)}
    five = "".join(f"- Planted in-flight work {n} {stamp}\n" for n in range(NOW_CAP))
    canon = STATE_CANON
    sections = "not the four the schema fixes"
    undated = "entry does not end with its last-verified date"
    return [
        ("a fifth section", canon + f"\n## Done\n\n- Planted finished work {stamp}\n", sections),
        ("two sections swapped", canon.replace("## Next", "## Swapped").replace("## Deferred", "## Next").replace("## Swapped", "## Deferred"), sections),
        ("a paragraph above the sections", canon.replace("## Now\n", "Planted narration of finished work.\n\n## Now\n"), "stands above the sections"),
        ("a second title", canon.replace("## Now\n", "# A planted second title\n\n## Now\n"), "stands above the sections"),
        ("a paragraph inside a section", canon.replace("- Nothing in flight.\n", "A planted paragraph inside a section.\n"), "is not an entry"),
        ("an undated entry", canon.replace("- Nothing queued.\n", "- Planted undated work\n"), undated),
        ("a date before more words", canon.replace("- Nothing queued.\n", f"- Planted work {stamp} with words after its date\n"), undated),
        ("an undated entry opening with Nothing", canon.replace("- Nothing queued.\n", "- Nothing from the planted source counts yet\n"), undated),
        ("another section's empty line", canon.replace("- Nothing deferred.\n", "- Nothing queued.\n"), undated),
        ("an empty line beside an entry", canon.replace("- Nothing deferred.\n", f"- Nothing deferred.\n- Planted deferred work {stamp}\n"), "beside other lines"),
        ("a section with no line", canon.replace("- Nothing deferred.\n", ""), "holds neither an entry nor its empty line"),
        ("six in Now, one naming Nothing", canon.replace("- Nothing in flight.\n", five + f"- Nothing else starts before the planted source arrives {stamp}\n"), f"entries against the cap of {NOW_CAP}"),
        ("a stalled entry in Now", canon.replace("- Nothing in flight.\n", f"- Planted stalled work {ago[60]}\n"), f"against the {NOW_HORIZON_DAYS}-day horizon of Now"),
        ("five in Now", canon.replace("- Nothing in flight.\n", five), None),
        (
            "entries at the edges of their horizons",
            canon.replace("- Nothing in flight.\n", f"- Planted work at the edge of its horizon {ago[NOW_HORIZON_DAYS]}\n").replace(
                "- Nothing queued.\n", f"- Planted queued work at the edge of its horizon {ago[HORIZON_DAYS]}\n"
            ),
            None,
        ),
        ("an older date inside an entry", canon.replace("- Nothing queued.\n", f"- Planted work first seen (2025-01-01), verified again {stamp}\n"), None),
    ]


def prove_state_points() -> int:
    """Each point of the STATE schema fires on a file cut from a legal one, read without a run, and the legal cuts raise nothing."""
    today = date.today()
    failures = 0
    for name, planted, needle in state_point_plants(today):
        problems: list[str] = []
        check_state_text(problems, planted, today)
        if needle is not None:
            failures += expect(problems, needle, f"the STATE point plant {name}")
        elif problems:
            failures += wrong(f"the legal STATE file {name} raised {problems[:2]}")
    return failures


def upstream_variants() -> list[tuple[str, str | None]]:
    """Each UPSTREAM.md plant and the finding it raises, None for one that must pass."""
    today = date.today().isoformat()
    entry = f"### {today} Planted entry\n\nKind: defect\nPin: 0123456789ab\n\n"
    elsewhere = entry.replace("Pin: 0123456789ab", "Pin: ba9876543210")
    ticked = UPSTREAM_HEAD.replace("at 0123456789ab.", "at `0123456789ab`.")
    at_host = UPSTREAM_HEAD.replace("at 0123456789ab.", "at the host's own commit.")
    return [
        (UPSTREAM_HEAD + "Nothing open.\n", None),
        (UPSTREAM_HEAD + entry + UPSTREAM_PARTS_TEXT, None),
        ("# Upstream\n\nEvery entry is a lead, not a verdict.\n\n## Open\n\nNothing open.\n", "no Aligned line"),
        ("# Upstream\n\nAligned to Planted at 0123456789ab.\n\nNo section.\n", "no ## Open section"),
        (UPSTREAM_HEAD + "Nothing here.\n", "Open holds entries or the words Nothing open."),
        (UPSTREAM_HEAD + "Nothing open.\n\n" + entry + UPSTREAM_PARTS_TEXT, "beside open entries"),
        (UPSTREAM_HEAD + f"### {today} Planted entry\n\nPin: 0123456789ab\n\n" + UPSTREAM_PARTS_TEXT, "no Kind line"),
        (UPSTREAM_HEAD + f"### {today} Planted entry\n\nKind: defect\n\n" + UPSTREAM_PARTS_TEXT, "no Pin line"),
        (UPSTREAM_HEAD + elsewhere + UPSTREAM_PARTS_TEXT, "pinned at ba9876543210 while the file is aligned at 0123456789ab"),
        (UPSTREAM_HEAD + entry.replace("Pin: 0123456789ab", "Pin: 0123456f") + UPSTREAM_PARTS_TEXT, "pinned at 0123456f while the file is aligned at 0123456789ab"),
        (ticked + elsewhere + UPSTREAM_PARTS_TEXT, "pinned at ba9876543210 while the file is aligned at 0123456789ab"),
        (UPSTREAM_HEAD + entry.replace("Pin: 0123456789ab", "Pin: 0123456") + UPSTREAM_PARTS_TEXT, None),
        (UPSTREAM_HEAD + entry.replace("Pin: 0123456789ab", "Pin: 0123456789abcdef") + UPSTREAM_PARTS_TEXT, None),
        (ticked + entry + UPSTREAM_PARTS_TEXT, None),
        (at_host + entry + UPSTREAM_PARTS_TEXT, None),
        (UPSTREAM_HEAD + entry + "**What it is.** x.\n\n**Why it is believed better.** x.\n", "part **How the work surfaced it** missing"),
        (UPSTREAM_HEAD + entry + "**What it is.** x.\n\n**How the work surfaced it.** x.\n\n**Records checked.** None.\n", "neither Why it is believed better"),
        (UPSTREAM_HEAD + "### 2026-01-01 Planted entry\n\nKind: defect\nPin: 0123456789ab\n\n" + UPSTREAM_PARTS_TEXT, f"past the {HORIZON_DAYS}-day horizon"),
        (UPSTREAM_HEAD + entry + UPSTREAM_PARTS_TEXT.replace("**What it is.** x.", "**What it is.** x, as https://example.invalid/private shows."), "an address, a URL, an email or an absolute path"),
        (UPSTREAM_HEAD + entry + UPSTREAM_PARTS_TEXT.replace("**What it is.** x.", "**What it is.** x, in /home/someone/project/app."), "an address, a URL, an email or an absolute path"),
        (UPSTREAM_HEAD + entry + UPSTREAM_PARTS_TEXT.replace("**What it is.** x.", "**What it is.** x, write to someone@example.invalid for the rest."), "an address, a URL, an email or an absolute path"),
        (UPSTREAM_HEAD + entry + UPSTREAM_PARTS_TEXT.replace("**What it is.** x.", "**What it is.** x, write to someone@163.invalid for the rest."), "an address, a URL, an email or an absolute path"),
        (UPSTREAM_HEAD + entry + UPSTREAM_PARTS_TEXT.replace("**What it is.** x.", "**What it is.** x, as esbuild@0.28.1 and @tanstack/react-query@5.105.3 in the manifest show."), None),
        (UPSTREAM_HEAD + entry + UPSTREAM_PARTS_TEXT.replace("**What it is.** x.", "**What it is.** x, as some-tool@1.4.b in the lock shows."), None),
        (UPSTREAM_HEAD + entry + UPSTREAM_PARTS_TEXT.replace("**What it is.** x.", "**What it is.** x, as some-tool@1.4.beta2 in the lock shows."), None),
        (UPSTREAM_HEAD + entry + UPSTREAM_PARTS_TEXT.replace("**What it is.** x.", "**What it is.** x, as some-tool@1.4.rc-1 in the lock shows."), None),
        (UPSTREAM_HEAD + entry + UPSTREAM_PARTS_TEXT.replace("**What it is.** x.", "**What it is.** x, write to someone@example.zz for the rest."), "an address, a URL, an email or an absolute path"),
        (UPSTREAM_HEAD + entry + UPSTREAM_PARTS_TEXT.replace("**What it is.** x.", "**What it is.** x, in C:\\Users\\someone\\project."), "an address, a URL, an email or an absolute path"),
        (UPSTREAM_HEAD + entry + UPSTREAM_PARTS_TEXT.replace("**What it is.** x.", "**What it is.** x, in /Volumes/shared/project/app."), "an address, a URL, an email or an absolute path"),
        (UPSTREAM_HEAD + entry + UPSTREAM_PARTS_TEXT.replace("**What it is.** x.", "**What it is.** x, in /media/someone/disk/project."), "an address, a URL, an email or an absolute path"),
    ]


@judged_by(check_upstream)
def prove_upstream_plants() -> int:
    """A legal UPSTREAM.md passes and each rule of its schema fires; the path and its index row are borrowed and given back."""
    failures = 0
    upstream = ROOT / "docs/UPSTREAM.md"
    original = upstream.read_bytes() if upstream.exists() else None
    agents_path = ROOT / "AGENTS.md"
    original_agents = agents_path.read_bytes()
    try:
        if "(docs/UPSTREAM.md)" not in index_rows(original_agents.decode("utf-8")):
            agents_path.write_bytes(with_index_row(original_agents, b"| [docs/UPSTREAM.md](docs/UPSTREAM.md) | Planted: what this project has for its style. |\n"))
        for text, needle in upstream_variants():
            upstream.write_text(text, encoding="utf-8")
            hits = [p for p in run()[0] if "UPSTREAM" in p]
            if needle is None and hits:
                failures += wrong(f"a legal UPSTREAM.md raised {hits[:2]}")
            elif needle is not None:
                failures += expect(hits, needle, "an UPSTREAM.md plant")
    finally:
        restore(upstream, original)
        agents_path.write_bytes(original_agents)
    return failures


@judged_by(check_docstrings)
def prove_docstring_plants() -> int:
    """Each decidable docstring rule fires against one planted source file, a function that breaks one shape of the rhythm raises that finding alone, and a raise caught in its own body is left alone."""
    roots = python_roots()
    if not roots:
        print("docstring plants skipped: no package root in this tree")
        return 0
    target = roots[0] / "planted_selftest.py"
    target.write_text(DOCSTRING_PLANT, encoding="utf-8")
    try:
        problems = run()[0]
        failures = sum(expect(problems, needle, "the docstring plant") for needle in DOCSTRING_EXPECTS)
        failures += sum(expect_once(problems, f" {name}'s docstring ", "the docstring plant") for name in DOCSTRING_ONCE)
        if any(DOCSTRING_SILENT in p for p in problems):
            failures += wrong(f"a raise caught in its own body was reported: {[p for p in problems if DOCSTRING_SILENT in p]}")
        return failures
    finally:
        target.unlink()


@judged_by(check_layout)
def prove_layout_plants() -> int:
    """A directory holding both subpackages and modules, and an __init__.py that is not a door, are reported."""
    roots = python_roots()
    if not roots:
        print("layout plants skipped: no package root in this tree")
        return 0
    failures = 0
    mixed = roots[0] / "planted_mixed"
    # The mixed directory carries doors so the import graph sees it and reports nothing extra.
    planted = {
        roots[0] / "planted_door" / "__init__.py": "planted = 1\n",
        mixed / "__init__.py": "",
        mixed / "inner" / "__init__.py": "",
        mixed / "inner" / "leaf.py": "leaf = 1\n",
        mixed / "loose.py": "loose = 1\n",
    }
    try:
        for path, content in planted.items():
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(content, encoding="utf-8")
        problems = run()[0]
        failures += expect(problems, "an __init__.py is a door and only re-exports", "the door plant")
        failures += expect(problems, "holds both subpackages and modules", "the mixed-directory plant")
    finally:
        for path in planted:
            remove_planted(path, roots[0])
    return failures


@judged_by(check_layout)
def prove_src_shape() -> int:
    """A loose module under src/ is reported, and so is a second package directory there, where the tree has a src/ layout."""
    src = ROOT / "src"
    if not src.is_dir():
        print("src plant skipped: this tree has no src/ layout")
        return 0
    loose = src / "loose_planted.py"
    loose.write_text("loose = 1\n", encoding="utf-8")
    try:
        failures = expect(run()[0], "src/: holds loose modules (loose_planted.py)", "the loose module plant")
    finally:
        loose.unlink()
    held = len(python_roots())
    second = src / "planted_second"
    second.mkdir()
    try:
        return failures + expect(run()[0], f"src/: holds {held + 1} package directories", "the plant of a second package directory")
    finally:
        second.rmdir()


@judged_by(check_version_story)
def prove_version_plant() -> int:
    """A floor claim that disagrees with the declared version is reported."""
    declared = declared_python()
    readme = ROOT / "README.md"
    if declared is None or not readme.exists():
        print("version plant skipped: no declared version or no README.md in this tree")
        return 0
    claimed = "3.11" if declared != "3.11" else "3.12"
    original = readme.read_bytes()
    readme.write_bytes(original + f"\nRequires Python {claimed}+ here.\n".encode())
    try:
        return expect(run()[0], f"claims Python {claimed}+ while the tree declares {declared}", "the version plant")
    finally:
        readme.write_bytes(original)


@judged_by(check_documents)
def prove_module_plant() -> int:
    """A backticked module under a package root that is not on disk is reported."""
    roots = python_roots()
    agents = ROOT / "AGENTS.md"
    if not roots or not agents.exists():
        print("module plant skipped: no package root or no AGENTS.md in this tree")
        return 0
    token = f"{roots[0].name}.ghost_planted_module"
    original = agents.read_bytes()
    agents.write_bytes(original + f"\nNames the module `{token}` in passing.\n".encode())
    try:
        return expect(run()[0], f"names the module `{token}`, which does not exist", "the module plant")
    finally:
        agents.write_bytes(original)


@judged_by(check_documents)
def prove_citation_plant() -> int:
    """A record cited without its title is reported, and the same citation with the title passes."""
    record = next(iter(sorted((ROOT / "docs/decisions").glob("*.md"))), None)
    agents = ROOT / "AGENTS.md"
    title = record_title(record) if record is not None else None
    if record is None or title is None or not agents.exists():
        print("citation plants skipped: no titled record or no AGENTS.md in this tree")
        return 0
    failures = 0
    original = agents.read_bytes()
    number = record.name[:4]
    try:
        agents.write_bytes(original + f"\nSee [decision {number}](docs/decisions/{record.name}) in passing.\n".encode())
        failures += expect(run()[0], f"cites {number} without its title", "the bare citation plant")
        agents.write_bytes(original + f"\nSee [decision {number}, {title}](docs/decisions/{record.name}) in passing.\n".encode())
        if any("without its title" in p for p in run()[0]):
            failures += wrong("a citation carrying the record's title was reported as bare")
    finally:
        agents.write_bytes(original)
    return failures


@judged_by(advise_forms)
def prove_dense_plant() -> int:
    """A prose paragraph naming eight references is advised, and the same eight names as a list are not."""
    agents = ROOT / "AGENTS.md"
    if not agents.exists():
        print("form plants skipped: no AGENTS.md in this tree")
        return 0
    names = [f"`planted_{n}`" for n in range(DENSE_PARAGRAPH)]
    failures = 0
    original = agents.read_bytes()
    # The tree may carry dense paragraphs of its own, so the plant is judged by what it adds.
    before = len(run()[1])
    try:
        agents.write_bytes(original + f"\nThe planted paragraph names {', '.join(names)} in one breath.\n".encode())
        added = [a for a in run()[1] if f"names {DENSE_PARAGRAPH} references" in a and "AGENTS.md" in a]
        if len(run()[1]) != before + 1 or not added:
            failures += wrong("a prose paragraph naming eight references raised no advice of its own")
        agents.write_bytes(original + ("\n" + "".join(f"- {name}\n" for name in names)).encode())
        if len(run()[1]) != before:
            failures += wrong("a list of eight names was advised as a dense paragraph")
    finally:
        agents.write_bytes(original)
    return failures


def landed_records(folder: str) -> list[Path]:
    """The records in a folder that the last commit holds, in the order of their names.

    The immutability check reads an edit to a record as a change against the last commit, so a
    record that commit does not hold, one git does not track or one that is only staged, has no
    change for it to refuse, and a plant on one proves nothing; the plants choose among these.
    """
    held = set(git("ls-tree", "-r", "-z", "--name-only", "HEAD", "--", folder).split("\0"))
    return [record for record in sorted((ROOT / folder).glob("*.md")) if f"{folder}/{record.name}" in held]


def accepted_record() -> Path | None:
    """The lowest-numbered accepted record of the project's own that the last commit holds, or nothing."""
    for record in landed_records("docs/decisions"):
        if "\nStatus: Accepted\n" in record.read_text(encoding="utf-8", errors="replace"):
            return record
    return None


def record_with_bullet() -> tuple[Path, str] | None:
    """The first accepted record of the project's own that the last commit holds and that carries a list line, with that line."""
    for record in landed_records("docs/decisions"):
        text = record.read_text(encoding="utf-8", errors="replace")
        bullet = next((line for line in text.splitlines() if line.startswith("- ")), None)
        if "\nStatus: Accepted\n" in text and bullet is not None:
            return record, bullet
    return None


@judged_by(check_record_immutability)
def prove_immutability() -> int:
    """A body edit to an accepted record fails and a Status flip alone passes.

    Immutability is a fact about a record's history, so this is the one plant that cannot
    build its subject; it selects the lowest-numbered accepted record of the project's own
    that the last commit holds, by those properties and never by a number written here.
    """
    record = accepted_record()
    if record is None:
        print("immutability plants skipped: the last commit holds no accepted record of this project's own to plant on")
        return 0
    failures = 0
    original = record.read_bytes()
    try:
        record.write_bytes(original + b"\nplanted body edit\n")
        failures += expect(run()[0], "edited beyond its Status line", f"a body edit to {record.name}")
        record.write_bytes(original.replace(b"Status: Accepted", b"Status: Superseded by 0999", 1))
        if any("edited beyond its Status line" in p for p in run()[0]):
            failures += wrong(f"a Status flip on {record.name} was reported as an illegal edit")
    finally:
        record.write_bytes(original)
    return failures


@judged_by(check_record_immutability)
def prove_bullet_edit() -> int:
    """One word added to a list line inside an accepted record fails, because a list marker is content and not a diff header."""
    found = record_with_bullet()
    if found is None:
        print("bullet edit plant skipped: the last commit holds no accepted record of this project's own that carries a list line")
        return 0
    record, bullet = found
    original = record.read_bytes()
    try:
        record.write_bytes(original.replace(bullet.encode(), f"{bullet} planted".encode(), 1))
        return expect(run()[0], "edited beyond its Status line", f"a bullet edit to {record.name}")
    finally:
        record.write_bytes(original)


def free_number(folder: Path, start: int) -> str:
    """The lowest record number from the start that no record in the folder uses, for a plant that must not collide."""
    taken = {p.name[:4] for p in folder.glob("*.md")}
    return next(f"{n:04d}" for n in range(start, 10000) if f"{n:04d}" not in taken)


@judged_by(check_template_copies)
def prove_template_copy() -> int:
    """A record of the project's own whose body is an inherited record's is reported, whatever its number and status."""
    decisions = ROOT / "docs/decisions"
    if not decisions.is_dir():
        print("template copy plant skipped: no docs/decisions in this tree")
        return 0
    inherited_dir = ROOT / "docs/inherited"
    inherited_dir.mkdir(exist_ok=True)
    free = free_number(inherited_dir, 1)
    own = free_number(decisions, 900)
    body = "\n\nStatus: Accepted\nDate: 2026-01-01\n\n## Decision\n\nPlanted twice.\n"
    template = inherited_dir / f"{free}-planted-template.md"
    copy = decisions / f"{own}-planted-template.md"
    try:
        template.write_text(f"# {free}. Planted template" + body, encoding="utf-8")
        copy.write_text(f"# {own}. Planted template" + body.replace("Status: Accepted", "Status: Superseded by 0999"), encoding="utf-8")
        return expect(run()[0], f"is the template's record docs/inherited/{template.name}", "the template copy plant")
    finally:
        copy.unlink(missing_ok=True)
        remove_planted(template, ROOT / "docs")


@judged_by(check_dispositions)
def prove_disposition() -> int:
    """A record the inherited folder gains with no citing record fails, and the same record cited passes.

    The firing case needs a folder that already stood in history, so it runs where the tree carries
    one, the rehearsal's child among them, and is named as skipped in the template, whose folder the
    plant builds, and in an arrow aligned at the host's own commit, which gains nothing by re-alignment.
    """
    decisions = ROOT / "docs/decisions"
    if not decisions.is_dir():
        print("disposition plants skipped: no docs/decisions in this tree")
        return 0
    failures = 0
    inherited_dir = ROOT / "docs/inherited"
    existed = inherited_dir.exists()
    inherited_dir.mkdir(exist_ok=True)
    free = free_number(inherited_dir, 1)
    own = free_number(decisions, 900)
    gained = inherited_dir / f"{free}-planted-gained.md"
    citing = decisions / f"{own}-planted-disposition.md"
    try:
        gained.write_text(f"# {free}. Planted gained\n\nStatus: Accepted\nDate: 2026-01-01\n\n## Decision\n\nx.\n", encoding="utf-8")
        if not existed:
            print("disposition firing case skipped: this tree has no inherited folder that stood in history")
        elif aligned_at_host():
            print("disposition firing case skipped: this arrow is aligned at the host's own commit and gains nothing by re-alignment")
        else:
            failures += expect(run()[0], "cited by no record of this project's own", "the gained record plant")
        citing.write_text(
            f"# {own}. Planted disposition\n\nStatus: Accepted\nDate: 2026-01-01\n\n## Decision\n\n"
            f"[Inherited {free}, Planted gained](../inherited/{gained.name}) bound nothing here.\n",
            encoding="utf-8",
        )
        if any("cited by no record" in p for p in run()[0]):
            failures += wrong("a gained record cited by a record of this project's own was reported as uncited")
    finally:
        citing.unlink(missing_ok=True)
        remove_planted(gained, ROOT / "docs")
    return failures


def body_link(text: str) -> str | None:
    """The first relative link target on a line of a record other than its Status line, or None.

    A superseded record links its superseder from its Status line, the one line every edit is legal
    on, so a plant there proves nothing about the clause that binds the body.
    """
    for line in text.splitlines():
        if line.startswith("Status:"):
            continue
        targets: list[str] = LINK_TARGET.findall(line)
        for target in targets:
            if not target.startswith(("http://", "https://", "#", "mailto:")):
                return target
    return None


def record_with_link(folders: tuple[str, ...]) -> tuple[Path, str] | None:
    """The first record of the project's own in the folders that the last commit holds and that carries a relative link outside its Status line, with that target."""
    for folder in folders:
        for record in landed_records(folder):
            target = body_link(record.read_text(encoding="utf-8", errors="replace"))
            if target is not None:
                return record, target
    return None


def plant_link(text: str, target: str, replacement: str) -> str:
    """The text with the first `](target)` outside its Status line replaced, so the plant lands where the clause binds."""
    lines = text.split("\n")
    for index, line in enumerate(lines):
        if not line.startswith("Status:") and f"]({target})" in line:
            lines[index] = line.replace(f"]({target})", replacement, 1)
            break
    return "\n".join(lines)


def prove_landed_choice() -> int:
    """A record the last commit does not hold, untracked or entered in the index alone, sorting before every real one, is never the record an immutability plant chooses."""
    failures = 0
    for name, staged in (("0000-planted-untracked-record.md", False), ("0000-planted-staged-record.md", True)):
        rel = f"docs/decisions/{name}"
        decoy = ROOT / rel
        try:
            # Accepted, with a list line and a relative link, so each of the three choices would take it.
            decoy.write_text("# 0000. Planted\n\nStatus: Accepted\nDate: 2026-01-01\n\n## Decision\n\n- See [the map](../ARCHITECTURE.md).\n", encoding="utf-8")
            if staged:
                track(rel)
            bullet, link = record_with_bullet(), record_with_link(("docs/decisions",))
            chosen = (accepted_record(), bullet[0] if bullet else None, link[0] if link else None)
            for plants, record in zip(("immutability", "bullet edit", "link repair"), chosen, strict=True):
                if record == decoy:
                    failures += wrong(f"the {plants} plants chose {'a staged' if staged else 'an untracked'} record, whose edit the immutability check cannot see")
        finally:
            untrack(rel)
            decoy.unlink(missing_ok=True)
    return failures


@judged_by(check_record_immutability)
def prove_link_repair() -> int:
    """A link target repaired to one that resolves passes; a changed link text or a target that does not resolve fails; the plants land on a record the last commit holds."""
    failures = 0
    found = record_with_link(("docs/decisions",))
    if found is None:
        print("link repair plants skipped: the last commit holds no record of this project's own that carries a relative link")
        return failures
    record, target = found
    original = record.read_bytes()
    text = original.decode("utf-8")
    other = "../CONVENTIONS.md" if target.split("#", 1)[0] != "../CONVENTIONS.md" else "../ARCHITECTURE.md"
    try:
        record.write_bytes(plant_link(text, target, f"]({other})").encode("utf-8"))
        if any("edited beyond its Status line" in p for p in run()[0]):
            failures += wrong(f"repairing a link target in {record.name} to one that resolves was reported as an illegal edit")
        record.write_bytes(plant_link(text, target, "](../GHOST-PLANTED.md)").encode("utf-8"))
        failures += expect(run()[0], "edited beyond its Status line", f"a link target in {record.name} pointed at a ghost")
        record.write_bytes(plant_link(text, target, f" planted]({target})").encode("utf-8"))
        failures += expect(run()[0], "edited beyond its Status line", f"a link's text in {record.name} changed")
    finally:
        record.write_bytes(original)
    return failures


def prove_ignored_path() -> int:
    """A living document naming an ignored path under a folder that exists on this machine raises nothing."""
    agents = ROOT / "AGENTS.md"
    settings = ROOT / ".claude"
    if not agents.exists():
        print("ignored path plant skipped: no AGENTS.md in this tree")
        return 0
    created = not settings.exists()
    if created:
        settings.mkdir()
    original = agents.read_bytes()
    try:
        agents.write_bytes(original + b"\nNames `.claude/worktrees/` in passing.\n")
        if any("`.claude/worktrees/`" in p for p in run()[0]):
            return wrong("an ignored path under a folder that exists on this machine was reported as one that does not exist")
        return 0
    finally:
        agents.write_bytes(original)
        if created:
            settings.rmdir()


@judged_by(check_documents)
def prove_returned_ignore() -> int:
    """With the ignore file carrying carriage returns and a blank line, a folder the tree lacks is still reported where a living document names it with its slash, and a folder and a file that file covers are still left alone; every file comes back."""
    agents, ignore = ROOT / "AGENTS.md", ROOT / ".gitignore"
    if not agents.exists() or not ignore.exists() or not (ROOT / "docs").is_dir():
        print("returned ignore plant skipped: no AGENTS.md, no .gitignore or no docs folder in this tree")
        return 0
    original, kept = agents.read_bytes(), ignore.read_bytes()
    planted = kept.decode("utf-8").replace("\r\n", "\n").rstrip("\n") + "\n\n# Planted\ndocs/planted-covered/\ndocs/planted-covered.json\n\n"
    try:
        ignore.write_bytes(planted.replace("\n", "\r\n").encode("utf-8"))
        agents.write_bytes(original + b"\nNames `docs/planted-ghost/`, `docs/planted-covered/` and `docs/planted-covered.json` in passing.\n")
        problems = run()[0]
        failures = expect(problems, "names `docs/planted-ghost/`, which does not exist", "a folder the tree lacks, named under an ignore file with carriage returns")
        if any("planted-covered" in p for p in problems):
            failures += wrong("a path the ignore file covers was reported under an ignore file with carriage returns")
        return failures
    finally:
        ignore.write_bytes(kept)
        agents.write_bytes(original)


@judged_by(check_documents)
def prove_ignored_link() -> int:
    """A living document naming a path beyond a symbolic link is judged by the link, reported while the ignore file leaves the link out and passed once it covers it, the path absent behind the link either way."""
    agents = ROOT / "AGENTS.md"
    ignore = ROOT / ".gitignore"
    if not agents.exists() or not ignore.exists():
        print("ignored link plant skipped: no AGENTS.md or no .gitignore in this tree")
        return 0
    link = ROOT / "planted-link"
    original, kept = agents.read_bytes(), ignore.read_bytes()
    with tempfile.TemporaryDirectory() as scratch:
        try:
            link.symlink_to(scratch, target_is_directory=True)
        except OSError:
            print("ignored link plant skipped: this machine cannot create a symbolic link")
            return 0
        try:
            agents.write_bytes(original + b"\nNames `planted-link/absent.json` in passing.\n")
            failures = expect(run()[0], "names `planted-link/absent.json`, which does not exist", "a path beyond a link the ignore file leaves out")
            ignore.write_bytes(kept.rstrip(b"\n") + b"\n\n# Planted\nplanted-link\n")
            if any("`planted-link/absent.json`" in p for p in run()[0]):
                failures += wrong("a path beyond an ignored symbolic link was reported as one that does not exist")
            return failures
        finally:
            ignore.write_bytes(kept)
            agents.write_bytes(original)
            link.unlink(missing_ok=True)


@judged_by(check_record_links)
def prove_record_link_plant() -> int:
    """A dead link in a record of the project's own is reported, and the same link in an inherited record is not."""
    decisions = ROOT / "docs/decisions"
    if not decisions.is_dir():
        print("record link plants skipped: no docs/decisions in this tree")
        return 0
    inherited_dir = ROOT / "docs/inherited"
    inherited_dir.mkdir(exist_ok=True)
    own = decisions / f"{free_number(decisions, 900)}-planted-dead-link.md"
    carried = inherited_dir / f"{free_number(inherited_dir, 1)}-planted-dead-link.md"
    body = "\n\nStatus: Accepted\nDate: 2026-01-01\n\n## Decision\n\nSee [gone](../GONE-PLANTED.md)"
    failures = 0
    try:
        own.write_text(f"# {own.name[:4]}. Planted dead link" + body + " here.\n", encoding="utf-8")
        carried.write_text(f"# {carried.name[:4]}. Planted dead link" + body + " there.\n", encoding="utf-8")
        problems = run()[0]
        failures += expect(problems, f"docs/decisions/{own.name}:8: links to ../GONE-PLANTED.md, which does not resolve", "the dead link plant")
        if any("docs/inherited/" in p and "does not resolve" in p for p in problems):
            failures += wrong("a dead link in an inherited record was reported; inherited records are checked where they were written")
    finally:
        own.unlink(missing_ok=True)
        remove_planted(carried, ROOT / "docs")
    return failures


@judged_by(advise_vocabulary)
def prove_vocabulary_plant() -> int:
    """A banned word appended to the guide is advised, and the bytes come back."""
    agents = ROOT / "AGENTS.md"
    if not agents.exists():
        print("vocabulary plant skipped: no AGENTS.md in this tree")
        return 0
    original = agents.read_bytes()
    agents.write_bytes(original + b"\nWe delve into it here.\n")
    try:
        if any("inflated vocabulary" in a and "'delve'" in a and "AGENTS.md" in a for a in run()[1]):
            return 0
        return wrong("a banned word appended to AGENTS.md raised no vocabulary advice")
    finally:
        agents.write_bytes(original)


@judged_by(advise_splices)
def prove_splice_advice() -> int:
    """Three spliced clauses in a record main does not hold are advised, one across a wrap and one in a bullet, while the label, the list intro and a two-word label behind a list marker are not, and the record leaves."""
    decisions = ROOT / "docs/decisions"
    if not decisions.is_dir():
        print("splice plant skipped: no docs/decisions in this tree")
        return 0
    number = free_number(decisions, 900)
    record = decisions / f"{number}-planted-splice.md"
    record.write_text(
        f"# {number}. Planted splice\n\nStatus: Accepted\nDate: 2026-01-01\n\n## Context\n\n"
        "The reader found the second defect, which is why: the dot was gone.\n"
        "- **A label.** Rejected: it duplicates what the tree records.\n"
        "The audit gains three checks:\n\n"
        "Reproduced in a fresh environment with the seat's development\n"
        "requirements: the revealed type was nothing.\n"
        "- Completeness review: collapsed, the marker is not a word.\n"
        "- The agent ran the whole review: it found the marker counted.\n",
        encoding="utf-8",
    )
    try:
        found = [a for a in run()[1] if record.name in a and "lowercase clause" in a]
        if len(found) == 3 and f"{record.name}:8:" in found[0] and f"{record.name}:13:" in found[1] and f"{record.name}:15:" in found[2]:
            return 0
        return wrong(f"the planted splices were advised {len(found)} time(s) instead of once each at lines 8, 13 and 15, {found}")
    finally:
        record.unlink()


def prove_spelling_plant() -> int:
    """A misspelling appended to the README is advised where codespell is installed, and the bytes come back."""
    readme = ROOT / "README.md"
    if shutil.which("codespell") is None or not readme.exists():
        print("spelling plant skipped: codespell is not on PATH or no README.md in this tree")
        return 0
    original = readme.read_bytes()
    readme.write_bytes(original + b"\nThe reciever waits here.\n")  # codespell:ignore reciever
    try:
        advice: list[str] = []
        advise_spelling(advice)
        if any("reciever ==> receiver" in a for a in advice):  # codespell:ignore reciever
            return 0
        return wrong("a misspelling appended to README.md raised no spelling advice")
    finally:
        readme.write_bytes(original)


def prove_untracked_spelling() -> int:
    """A misspelling in a file git does not track raises no spelling advice, and the file leaves."""
    if shutil.which("codespell") is None:
        print("untracked spelling plant skipped: codespell is not on PATH")
        return 0
    planted = ROOT / "PLANTED-UNTRACKED.txt"
    planted.write_bytes(b"The reciever waits here.\n")  # codespell:ignore reciever
    try:
        advice: list[str] = []
        advise_spelling(advice)
        if any("PLANTED-UNTRACKED" in a for a in advice):
            return wrong("a misspelling in a file git does not track was advised")
        return 0
    finally:
        planted.unlink()


# Tracked files carrying one misspelling each, with whether the spelling pass reads them. The tool's walk passed
# over a hidden name and a name in its skip list, a folder's or a file's, and the pass keeps both rules; the
# last of them sorts after every path of the tree, so it falls in the last run when the paths are cut.
SPELLING_REACH = (
    ("planted-reach/plain/notes.md", True),
    ("planted-reach/.hidden/notes.md", False),
    ("planted-reach/claims/notes.md", False),
    ("planted-reach/planted.map", False),
    ("zz-planted-reach.md", True),
)
SPELLING_TURNED = "planted-reach/turned"


def prove_spelling_batches() -> int:
    """Paths are cut in their order into runs within the limit, none lost and none twice, a run starts its count afresh, and a path longer than the limit stands alone."""
    cuts: tuple[tuple[list[str], int, list[list[str]]], ...] = (
        (["aa", "bbb", "c", "dddddddd", "ee"], 7, [["aa", "bbb"], ["c"], ["dddddddd"], ["ee"]]),
        (["dddddddd", "aa", "bbb"], 7, [["dddddddd"], ["aa", "bbb"]]),
        (["aaa", "bbbb"], 8, [["aaa"], ["bbbb"]]),
        (["aa", "bbb", "c"], 100, [["aa", "bbb", "c"]]),
        ([], 7, []),
    )
    failures = 0
    for paths, limit, wanted in cuts:
        if spelling_batches(paths, limit) != wanted:
            failures += wrong(f"{paths} cut at {limit} characters came out as {spelling_batches(paths, limit)}")
    return failures


def reach_limits(paths: list[str]) -> tuple[int, ...]:
    """The limits the proof of the pass's reach cuts the paths at, the pass's own and, where half the paths' length is shorter, that as well, so a short tree is still cut in two and no tree is handed to the tool in a run longer than the pass makes."""
    halved = sum(len(path) + 1 for path in paths) // 2 + 1
    return (SPELLING_BATCH, halved) if halved < SPELLING_BATCH else (SPELLING_BATCH,)


def prove_reach_limits() -> int:
    """A short tree is cut at the pass's own limit and at half its paths' length, a tree whose half reaches that limit at the pass's own alone, and the pass refuses a run longer than its own."""
    many = ["a" * 99] * (SPELLING_BATCH // 50 + 1)
    cuts: tuple[tuple[list[str], tuple[int, ...]], ...] = (
        (["aa", "bbb"], (SPELLING_BATCH, 4)),
        (["a" * (2 * SPELLING_BATCH - 3)], (SPELLING_BATCH,)),
        (many, (SPELLING_BATCH,)),
    )
    failures = 0
    for paths, wanted in cuts:
        if reach_limits(paths) != wanted:
            failures += wrong(f"{len(paths)} path(s) of {sum(len(path) + 1 for path in paths)} characters were cut at {reach_limits(paths)}")
    try:
        advise_spelling([], SPELLING_BATCH + 1)
    except ValueError:
        return failures
    return failures + wrong("a run longer than the spelling pass allows itself was taken")


def prove_spelling_reach() -> int:
    """The spelling pass reads a tracked file under a plain name and passes over one under a hidden name or a name in the skip list, as the tool's walk did, at the pass's own limit and, in a tree short enough for one run or two, cut at half its paths' length as well, the last run read like the first."""
    failures = prove_spelling_batches() + prove_reach_limits()
    if shutil.which("codespell") is None:
        print("spelling reach plants skipped: codespell is not on PATH")
        return failures
    turned = ROOT / SPELLING_TURNED
    try:
        for rel in (*(rel for rel, _ in SPELLING_REACH), SPELLING_TURNED):
            target = ROOT / rel
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(b"The reciever waits here.\n")  # codespell:ignore reciever
            track(rel)
        # The path git tracks as a file becomes a folder on disk, which the tool would walk if it were handed it.
        turned.unlink()
        turned.mkdir()
        (turned / "notes.md").write_bytes(b"The reciever waits here.\n")  # codespell:ignore reciever
        paths = spelling_paths(set(own_files()) - declared_generated())
        if paths != sorted(paths):
            failures += wrong("the paths the spelling pass reads came out of their order")
        for limit in reach_limits(paths):
            advice: list[str] = []
            advise_spelling(advice, limit)
            for rel, read in SPELLING_REACH:
                if read != any(a.startswith(f"{rel}:1:") for a in advice):
                    failures += wrong(f"the spelling pass {'passed over' if read else 'read'} {rel}, with its runs cut at {limit} characters")
            if any(SPELLING_TURNED in a for a in advice):
                failures += wrong(f"the spelling pass walked {SPELLING_TURNED}, a tracked path that is a folder on disk")
    finally:
        shutil.rmtree(turned, ignore_errors=True)
        for rel in (*(rel for rel, _ in SPELLING_REACH), SPELLING_TURNED):
            untrack(rel)
            remove_planted(ROOT / rel, ROOT)
    return failures


def prove_ignored_term() -> int:
    """A misspelling named in the project's own ignore file is not advised, and both files come back."""
    readme = ROOT / "README.md"
    ignore = ROOT / IGNORE_FILE
    if shutil.which("codespell") is None or not readme.exists():
        print("ignored term plant skipped: codespell is not on PATH or no README.md in this tree")
        return 0
    original = readme.read_bytes()
    had = ignore.read_bytes() if ignore.exists() else None
    readme.write_bytes(original + b"\nThe reciever waits here.\n")  # codespell:ignore reciever
    ignore.write_bytes((had or b"") + b"reciever\n")  # codespell:ignore reciever
    try:
        advice: list[str] = []
        advise_spelling(advice)
        if any("reciever ==> receiver" in a for a in advice):  # codespell:ignore reciever
            return wrong(f"a misspelling named in {IGNORE_FILE} was still advised")
        return 0
    finally:
        readme.write_bytes(original)
        if had is None:
            ignore.unlink()
        else:
            ignore.write_bytes(had)


# The branch the stale-branch proof plants at main's tip, and the call that takes it back.
STALE_BRANCH = "planted-stale-branch"
STALE_BRANCH_BACK = ("branch", "-D", STALE_BRANCH)


@judged_by(check_stale_branches)
def prove_stale_branch() -> int:
    """A local branch already merged into main is reported, and the branch is removed again."""
    if not local_main():
        print("stale branch plant skipped: no local branch named main")
        return 0
    try:
        plant_git(("branch", STALE_BRANCH, "main"), STALE_BRANCH_BACK)
        return expect(run()[0], f"branch {STALE_BRANCH} is already merged into main", "the stale branch plant")
    finally:
        unplant_git(STALE_BRANCH_BACK)


def prove_refused_branch() -> int:
    """Where the planted branch's name is taken, the stale-branch proof stops in git's words and leaves standing the branch it did not make."""
    if not local_main():
        print("refused branch plant skipped: no local branch named main")
        return 0
    said = refusal("branch", STALE_BRANCH, "main")
    if said:
        raise NotPlanted(said)
    failures = 0
    try:
        if not stops_or_skips(prove_stale_branch):
            failures += wrong("the stale-branch proof judged a branch it could not make")
    finally:
        if refusal("rev-parse", "--verify", "--quiet", f"refs/heads/{STALE_BRANCH}"):
            failures += wrong("the stale-branch proof removed a branch it did not make")
        else:
            PLANTED_IN_GIT[STALE_BRANCH_BACK] = ""
            unplant_git(STALE_BRANCH_BACK)
    return failures


def stops_or_skips(proof: Callable[[], int]) -> bool:
    """Whether a proof stopped on a refused plant or skipped by a reason it printed, its output kept off the terminal."""
    said = io.StringIO()
    try:
        with redirect_stdout(said):
            proof()
    except NotPlanted:
        return True
    return "skipped" in said.getvalue()


def tree_state() -> str:
    """What git sees changed or untracked in this project's tree, which a proof stopped by a refusal must leave as it found it."""
    return git("status", "--porcelain", "--untracked-files=all", "--", ".")


# The proofs that plant in the index, each of which an index git cannot write must stop before the audit runs.
INDEX_PROOFS = (
    prove_tracked_plants,
    prove_owned_citation_line,
    prove_record_dashes,
    prove_declared_dashes,
    prove_foreign_bytes,
    prove_nested_project,
    prove_overlay_guide,
    prove_spelling_reach,
    prove_landed_choice,
)


def prove_refused_index() -> int:
    """With the index where git cannot write it, each proof that plants there stops in git's words or skips by its own, none judges a plant git never held, and no planted file stays."""
    before = tree_state()
    held = os.environ.get("GIT_INDEX_FILE")
    failures = 0
    with tempfile.TemporaryDirectory() as scratch:
        os.environ["GIT_INDEX_FILE"] = str(Path(scratch) / "absent" / "index")
        try:
            for proof in INDEX_PROOFS:
                if not stops_or_skips(proof):
                    failures += wrong(f"{proof.__name__} judged a plant the index never held")
        finally:
            if held is None:
                del os.environ["GIT_INDEX_FILE"]
            else:
                os.environ["GIT_INDEX_FILE"] = held
    if PLANTED_IN_GIT or tree_state() != before:
        failures += wrong("a proof stopped by a refused plant left a file in the tree or a plant in the selftest's own count")
    return failures


def prove_refusal_words() -> int:
    """A git write git refuses comes back as the call, its exit status and git's own words, one git does comes back as nothing, and a refused plant stops its proof and is not counted as standing."""
    failures = 0
    absent = "planted-absent/never-written.md"
    said = refusal("add", "-N", "--", absent)
    if not re.fullmatch(rf"git add -N -- {re.escape(absent)} exited [1-9][0-9]*: \S.*", said) or said.endswith("git said nothing"):
        failures += wrong(f"a refused git write came back as {said!r}, not as the call, its exit status and git's words")
    if refusal("rev-parse", "--git-dir"):
        failures += wrong("a git call that succeeded came back as a refusal")
    try:
        track(absent)
        failures += wrong("a plant git refused did not stop its proof")
    except NotPlanted as refused:
        if not str(refused).startswith(f"git add -N -- {absent} exited "):
            failures += wrong(f"a refused plant stopped its proof with {str(refused)!r}, not with git's refusal")
    if PLANTED_IN_GIT:
        failures += wrong(f"a plant git refused was counted as standing: {still_planted()}")
    try:
        fixture_git(ROOT, "rev-parse", "--verify", "--quiet", "refs/heads/planted-absent-branch")
        failures += wrong("a call git refused in a tree of a proof's own making did not stop its proof")
    except NotPlanted:
        pass
    return failures


def prove_kept_refusal() -> int:
    """A take-back of what this run never made asks git nothing, one no proof asked for is named as such, and one git refuses is kept beside its call."""
    absent = "planted-absent/never-entered.md"
    back = ("rm", "--cached", "-q", "--", absent)
    untrack(absent)
    failures = wrong("taking back a plant this run never made was kept as a refusal, so git was asked") if PLANTED_IN_GIT else 0
    PLANTED_IN_GIT[back] = ""
    try:
        if still_planted() != [f"git rm --cached -q -- {absent} was never asked"]:
            failures += wrong(f"a plant no proof took back was named as {still_planted()}")
        untrack(absent)
        if not PLANTED_IN_GIT.get(back, "").startswith(f"git rm --cached -q -- {absent} exited "):
            failures += wrong(f"a take-back git refused was kept as {PLANTED_IN_GIT.get(back)!r}, not beside its call in git's words")
    finally:
        PLANTED_IN_GIT.pop(back, None)
    return failures


def prove_plant_round_trip() -> int:
    """A planted path enters the index and leaves it, seen through the audit's own reading of the tracked tree, and nothing is left counted as standing."""
    rel = "planted-round-trip.md"
    target = ROOT / rel
    target.write_text("# Planted\n", encoding="utf-8")
    failures = 0
    try:
        track(rel)
        if rel not in tracked_files():
            failures += wrong("a plant git accepted is not in the tracked tree the audit reads")
        untrack(rel)
        if rel in tracked_files() or PLANTED_IN_GIT:
            failures += wrong("a plant taken back still stands, in the index or in the selftest's own count")
    finally:
        untrack(rel)
        target.unlink(missing_ok=True)
    return failures


# What the selftest's last lines must be for each count of broken rules, of proofs git kept from running,
# and of plants git still holds.
CLOSINGS: tuple[tuple[tuple[int, int, list[str]], list[str]], ...] = (
    ((0, 0, []), ["every rule fires"]),
    ((2, 0, []), ["2 rule(s) do not work"]),
    ((0, 1, []), ["1 proof(s) could not plant what they judge, since git refused the write, so their rules are neither proven nor broken"]),
    ((0, 0, ["planted words"]), ["STILL PLANTED: planted words", "1 plant(s) git still holds, each named above by the call that takes it back"]),
    (
        (2, 1, ["planted words"]),
        [
            "STILL PLANTED: planted words",
            "2 rule(s) do not work",
            "1 proof(s) could not plant what they judge, since git refused the write, so their rules are neither proven nor broken",
            "1 plant(s) git still holds, each named above by the call that takes it back",
        ],
    ),
)


def prove_proof_count() -> int:
    """A proof git kept from planting is named once with git's refusal and counted apart from the rules that did not fire, and the last lines say every rule fires only when nothing is broken, unproven or still planted."""

    def refused_proof() -> int:
        raise NotPlanted("git add -N -- planted.md exited 128: planted words")

    said = io.StringIO()
    with redirect_stdout(said):
        counts = run_proofs((refused_proof, lambda: 2, lambda: 0))
    printed = said.getvalue()
    failures = 0
    if counts != (2, 1):
        failures += wrong(f"a refused proof beside two broken rules was counted as {counts}")
    if printed != "NOT PROVEN: refused_proof could not plant what it judges, git add -N -- planted.md exited 128: planted words\n":
        failures += wrong(f"a refused proof was reported as {printed!r}")
    for (broken, unproven, planted), wanted in CLOSINGS:
        if closing(broken, unproven, planted) != wanted:
            failures += wrong(f"{broken} broken, {unproven} unproven and {len(planted)} still planted closed as {closing(broken, unproven, planted)}")
    return failures + prove_exit_status()


def prove_named_checks() -> int:
    """A run makes the audit's whole list where no check is named and the named ones alone, in the list's order, where some are; a proof's naming holds for the proof's length and no longer; and a name the list does not hold is refused where it is given."""
    given: list[tuple[Callable[..., object], ...]] = []

    @judged_by(check_rooms, advise_forms)
    def naming() -> int:
        given.append(checks_of(NAMED))
        return 0

    naming()
    failures = 0
    if checks_of(()) != CHECKS:
        failures += wrong("a run that names no check did not make the audit's whole list")
    if given != [(advise_forms, check_rooms)]:
        failures += wrong(f"a proof that named two checks was given {[[check.__name__ for check in checks] for checks in given]} to run")
    if NAMED:
        failures += wrong("a proof's naming outlived the proof")
    try:
        judged_by(prove_anchors)
    except ValueError:
        return failures
    return failures + wrong("a name the audit's list does not hold was taken as one of its checks")


def closed(failures: int, unproven: int) -> tuple[int, str]:
    """The exit status and the last lines the selftest gives for these counts, the lines kept off the terminal."""
    said = io.StringIO()
    with redirect_stdout(said):
        status = close(failures, unproven)
    return status, said.getvalue()


def prove_exit_status() -> int:
    """The selftest exits clean only when every rule fires, and fails on a broken rule, on a proof git kept from running, and on a plant git still holds, which it names."""
    failures = 0
    if closed(0, 0) != (0, "every rule fires\n"):
        failures += wrong(f"nothing broken, unproven or still planted closed as {closed(0, 0)}")
    for counts in ((1, 0), (0, 1)):
        if closed(*counts)[0] != 1:
            failures += wrong(f"{counts[0]} broken and {counts[1]} unproven closed with a clean exit")
    back = ("rm", "--cached", "-q", "--", "planted-absent/still-planted.md")
    PLANTED_IN_GIT[back] = "planted words"
    try:
        status, last = closed(0, 0)
    finally:
        del PLANTED_IN_GIT[back]
    if status != 1 or not last.startswith("STILL PLANTED: planted words\n"):
        failures += wrong(f"a plant git still holds closed as {(status, last)}")
    return failures


def prove_no_remote_report() -> int:
    """A repository naming no remote reports the workflow as not run; the rehearsal's child is where this fires."""
    if git("remote").strip():
        print("no-remote report skipped: this repository names a remote, so the rehearsal's child proves it")
        return 0
    if any("names no remote" in line for line in unrun_checks()):
        return 0
    return wrong("a repository with no remote did not report the workflow as not run")


def prove_anchors() -> int:
    """Each history-reading rule's scope sentence is dated by the commit that introduced it."""
    failures = 0
    for name, scope in (("immutability", IMMUTABILITY_SCOPE), ("queue age", STATE_AGE_SCOPE), ("filename cap", RECORD_NAME_SCOPE), ("disposition", DISPOSITION_SCOPE), ("em dash budget", EM_DASH_SCOPE)):
        arrival = git("log", "--reverse", "--format=%H", "-S", scope, "--", "scripts/audit_docs.py").split()
        if not arrival:
            print(f"anchor plant skipped: the {name} scope sentence has not reached history yet")
        elif scope in git("show", f"{arrival[0]}^:scripts/audit_docs.py"):
            failures += wrong(f"the {name} anchor is older than the commit that introduced the current scope")
    return failures


@judged_by(check_import_graph)
def prove_installed_root() -> int:
    """A root that lives on the import path and not in the tree passes the coverage check, and a root found nowhere stops the graph's build.

    The graph library itself is the installed root, because the check needs it to run at all, and
    the project file is borrowed for each plant and restored.
    """
    pyproject = ROOT / "pyproject.toml"
    if not pyproject.exists() or "root_packages" not in pyproject.read_text(encoding="utf-8", errors="replace"):
        print("installed root plants skipped: pyproject.toml names no importlinter root_packages")
        return 0
    try:
        import grimp  # noqa: F401  # the plant needs the library the check itself needs
    except ImportError:
        print("installed root plants skipped: the graph library is not installed")
        return 0
    original = pyproject.read_bytes()
    failures = 0
    try:
        for root, needle, wanted, label in (
            ("grimp", "grimp", False, "an installed root"),
            ("planted_nowhere", "could not be built", True, "a root found nowhere"),
        ):
            pyproject.write_bytes(re.sub(rb"root_packages = \[", b'root_packages = ["' + root.encode() + b'", ', original, count=1))
            problems = run()[0]
            found = any(needle in p for p in problems)
            if found != wanted:
                verb = "raised" if found else "did not raise"
                failures += wrong(f"{label} {verb} {needle!r}: {[p for p in problems if needle in p][:2]}")
    finally:
        pyproject.write_bytes(original)
    return failures


@judged_by(check_import_graph)
def prove_unplaced_root() -> int:
    """A root the graph is built for and no directory in the tree or on the import path matches is reported by name.

    The plant is a package in a folder of the proof's own making. The import path does not name
    the folder and the interpreter is told it already holds the package, so the graph library
    finds the root where the audit's search of the tree and the import path finds none, as with a
    root only a finder of its own knows. The project file is borrowed and restored, and the
    interpreter forgets the package.
    """
    pyproject = ROOT / "pyproject.toml"
    if not pyproject.exists() or "root_packages" not in pyproject.read_text(encoding="utf-8", errors="replace"):
        print("unplaced root plant skipped: pyproject.toml names no importlinter root_packages")
        return 0
    try:
        import grimp  # noqa: F401  # the plant needs the library the check itself needs
    except ImportError:
        print("unplaced root plant skipped: the graph library is not installed")
        return 0
    name = "planted_unplaced"
    original = pyproject.read_bytes()
    with tempfile.TemporaryDirectory() as scratch:
        door = Path(scratch) / name / "__init__.py"
        door.parent.mkdir()
        door.write_text("", encoding="utf-8")
        spec = importlib.util.spec_from_file_location(name, door, submodule_search_locations=[str(door.parent)])
        if spec is None:
            return wrong("the planted package could not be described to the interpreter")
        sys.modules[name] = importlib.util.module_from_spec(spec)
        try:
            pyproject.write_bytes(re.sub(rb"root_packages = \[", b'root_packages = ["' + name.encode() + b'", ', original, count=1))
            return expect(run()[0], f"{name}: named as an import-linter root, yet no directory in the tree or on the import path matches it", "a root the import path does not hold")
        finally:
            del sys.modules[name]
            pyproject.write_bytes(original)


@judged_by(check_import_graph)
def prove_hidden_directory() -> int:
    """A bare grouping directory below a door is invisible to the graph reader, so the coverage check names it with its remedy.

    The plant is a door package under the first contract root with a bare directory beneath it
    holding one module, the one legal layout the reader cannot see, and every planted byte is
    removed afterwards.
    """
    pyproject = ROOT / "pyproject.toml"
    roots = tomllib.loads(pyproject.read_text(encoding="utf-8", errors="replace")).get("tool", {}).get("importlinter", {}).get("root_packages", []) if pyproject.exists() else []
    home = root_home(roots[0]) if roots else None
    if home is None:
        print("hidden directory plant skipped: pyproject.toml names no importlinter root the tree holds")
        return 0
    try:
        import grimp  # noqa: F401  # the plant needs the library the check itself needs
    except ImportError:
        print("hidden directory plant skipped: the graph library is not installed")
        return 0
    door = home.joinpath(*roots[0].split(".")) / "planted_door"
    leaf = door / "group" / "leaf.py"
    try:
        leaf.parent.mkdir(parents=True)
        (door / "__init__.py").write_text("", encoding="utf-8")
        leaf.write_text("PLANTED = 1\n", encoding="utf-8")
        return expect(run()[0], "named as an import-linter root of its own", "the hidden directory plant")
    finally:
        shutil.rmtree(door, ignore_errors=True)


@judged_by(check_ignored_working_trees)
def prove_ignore_plant() -> int:
    """Dropping the working-tree lines from the ignore file raises the finding, and the bytes come back."""
    ignore = ROOT / ".gitignore"
    if not ignore.exists():
        print("ignore plant skipped: no .gitignore in this tree")
        return 0
    original = ignore.read_bytes()
    kept = [line for line in original.decode("utf-8").splitlines() if line.strip() not in WORKING_TREE_DIRS]
    ignore.write_text("\n".join(kept) + "\n", encoding="utf-8")
    try:
        return expect(run()[0], "Working trees section", "ignore plant")
    finally:
        ignore.write_bytes(original)


def prove_unrun_report() -> int:
    """Hiding a check's need names the check as not run, and the file comes back."""
    state = ROOT / "STATE.md"
    if not state.exists():
        print("unrun plant skipped: no STATE.md in this tree")
        return 0
    if any("check_state did not run" in line for line in unrun_checks()):
        return wrong("check_state was reported as not run while STATE.md is present")
    original = state.read_bytes()
    state.unlink()
    try:
        if any("check_state did not run" in line for line in unrun_checks()):
            return 0
        return wrong("hiding STATE.md did not report check_state as not run")
    finally:
        state.write_bytes(original)


def unrun_proofs(source: str) -> list[str]:
    """The proofs a selftest's source defines and nothing runs, each a function at the top of the file, named as a proof, that stands on no list and that no function calls."""
    tree = ast.parse(source)
    defined = {node.name for node in tree.body if isinstance(node, ast.FunctionDef) and node.name.startswith("prove_")}
    named = {node.id for node in ast.walk(tree) if isinstance(node, ast.Name)}
    return sorted(defined - named)


def prove_unrun_proofs() -> int:
    """Of the proofs in a source of this proof's own making, one on the list, one called by that proof, one defined inside that proof and one left out, its line of the list commented away, the one left out alone is named as never run."""
    planted = (
        "def prove_listed():\n    def prove_inside():\n        return 0\n\n    return prove_called()\n\n\n"
        "def prove_called():\n    return 0\n\n\n"
        "def prove_left_out():\n    return 0\n\n\n"
        "def selftest():\n    proofs = (\n        prove_listed,\n        # prove_left_out,\n    )\n    return proofs\n"
    )
    named = unrun_proofs(planted)
    if named == ["prove_left_out"]:
        return 0
    return wrong(f"of four planted proofs, one on the list, one called, one defined inside another and one left out, {named} were named as never run")


ALL_FIRE = "every rule fires"


def run_proofs(proofs: tuple[Callable[[], int], ...]) -> tuple[int, int]:
    """The rules that did not fire and the proofs git kept from running, each of those named with git's refusal and never counted as a broken rule."""
    failures = unproven = 0
    for proof in proofs:
        try:
            failures += proof()
        except NotPlanted as refused:
            unproven += 1
            print(f"NOT PROVEN: {proof.__name__} could not plant what it judges, {refused}")
    return failures, unproven


def closing(failures: int, unproven: int, planted: list[str]) -> list[str]:
    """The selftest's last lines, which say every rule fires only when each rule fired, each proof ran and nothing a proof planted in git still stands."""
    lines = [f"STILL PLANTED: {said}" for said in planted]
    if failures:
        lines.append(f"{failures} rule(s) do not work")
    if unproven:
        lines.append(f"{unproven} proof(s) could not plant what they judge, since git refused the write, so their rules are neither proven nor broken")
    if planted:
        lines.append(f"{len(planted)} plant(s) git still holds, each named above by the call that takes it back")
    return lines or [ALL_FIRE]


def close(failures: int, unproven: int) -> int:
    """Print the selftest's last lines, with every plant git still holds, and give the exit status, zero only when every rule fires."""
    lines = closing(failures, unproven, still_planted())
    print("\n".join(lines))
    return int(lines != [ALL_FIRE])


def selftest() -> int:
    """Prove each rule fires against a planted defect, then leave no trace.

    A plant builds what it needs and removes what it built, so the proof holds in a project
    built from this template as well as in the template; a rule that can only be planted with
    history, or that the tooling cannot be made to miss, is named as skipped rather than
    counted as proven. A plant that must raise a finding is judged by the check that raises it,
    which its proof names from the audit's own list, and a plant every check must leave alone
    or read past is judged by the whole audit. A proof git keeps from planting is named as not
    proven, in git's own words, and never counted as a broken rule, and a plant git would not
    take back is named as still planted; either one fails the command.
    """
    baseline, _, _ = run()
    if baseline:
        print("the unplanted tree is not clean, so nothing can be proven until the audit passes:")
        for p in baseline[:5]:
            print(f"  {p}")
        return 1
    proofs = (
        prove_refusal_words,
        prove_kept_refusal,
        prove_plant_round_trip,
        prove_proof_count,
        prove_named_checks,
        prove_unrun_proofs,
        prove_file_plants,
        prove_append_plants,
        prove_unlisted_document,
        prove_invariant_plants,
        prove_tracked_plants,
        prove_owned_citation_line,
        prove_record_dashes,
        prove_declared_dashes,
        prove_foreign_bytes,
        prove_nested_project,
        prove_workflow_names,
        prove_overlay_guide,
        prove_twin_numbers,
        prove_state_plants,
        prove_state_points,
        prove_queue_age,
        prove_alignment,
        prove_plain_locale,
        prove_folder_named_as_file,
        prove_red_exit,
        prove_upstream_plants,
        prove_docstring_plants,
        prove_layout_plants,
        prove_src_shape,
        prove_version_plant,
        prove_module_plant,
        prove_citation_plant,
        prove_dense_plant,
        prove_vocabulary_plant,
        prove_splice_advice,
        prove_spelling_plant,
        prove_untracked_spelling,
        prove_spelling_reach,
        prove_refused_index,
        prove_ignored_term,
        prove_landed_choice,
        prove_immutability,
        prove_bullet_edit,
        prove_link_repair,
        prove_ignored_path,
        prove_returned_ignore,
        prove_ignored_link,
        prove_record_link_plant,
        prove_template_copy,
        prove_disposition,
        prove_anchors,
        prove_installed_root,
        prove_unplaced_root,
        prove_hidden_directory,
        prove_ignore_plant,
        prove_stale_branch,
        prove_refused_branch,
        prove_no_remote_report,
        prove_unrun_report,
    )
    failures, unproven = run_proofs(proofs)
    # A proof this file defines and nothing runs proves nothing and says nothing, so each one is named here and
    # counted with the rules that did not fire.
    failures += sum(wrong(f"{name} is defined and nothing runs it; a proof stands on the selftest's list or is called by a proof that stands on it") for name in unrun_proofs(Path(__file__).read_text(encoding="utf-8", errors="replace")))
    return close(failures, unproven)


def folders_named_as_files() -> list[str]:
    """One finding for each folder under docs/ whose name ends like a markdown file's, which a check that reads the documents there would try to open as a file, ending the run with a trace."""
    return [
        f"{path.relative_to(ROOT).as_posix()}/: is a folder named like a markdown file, and under docs/ such a name is a file's; the audit stopped here and judged nothing else, so rename the folder or remove it and run the audit again"
        for path in sorted((ROOT / "docs").rglob("*.md"))
        if path.is_dir()
    ]


def speak_utf8() -> None:
    """Make what this run prints UTF-8 whatever the machine's own encoding, so a line that quotes the tree is never one the console cannot carry."""
    for stream in (sys.stdout, sys.stderr):
        if isinstance(stream, io.TextIOWrapper):
            stream.reconfigure(encoding="utf-8", errors="backslashreplace")


def main() -> int:
    """Run every check and report each disagreement between the tree and its conventions, or prove the checks."""
    speak_utf8()
    named = folders_named_as_files()
    if named:
        print("\n".join(named))
        print(f"\n{len(named)} problem(s). The tree disagrees with its own conventions.")
        return 1
    if "--selftest" in sys.argv:
        return selftest()
    with run_memory():
        problems, advice, held = run()
        advise_spelling(advice)
        unrun = unrun_checks()
        nests = nested_roots()
    if unrun:
        print(f"{len(unrun)} check(s) did not run on this tree, each named with what it needs:")
        for item in unrun:
            print(f"  {item}")
    if advice:
        print(f"advisory, {len(advice)} item(s), decides nothing and gates nothing:")
        for item in advice:
            print(f"  {item}")
    for problem in problems:
        print(problem)
    if problems:
        print(f"\n{len(problems)} problem(s). The tree disagrees with its own conventions.")
        return 1
    over = ", ".join(r.relative_to(ROOT).as_posix() for r in held) or "no package tree"
    unread = "".join(f"; {root}/ not read, a project of its own under its own audit" for root in nests)
    print(f"The tree agrees with its own conventions (layout held over {over}{unread}).")
    return 0


if __name__ == "__main__":
    sys.exit(main())
