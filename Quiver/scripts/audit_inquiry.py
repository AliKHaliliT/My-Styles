"""Audit the inquiry layer against its own rules.

The mechanical half of the rulebook is checked here: document shapes and
budgets, the registration index over the whole docs zone, the relative links
and root-anchored paths living documents name, the room every root entry has
in the map or the baseline, the claim ledger, the immutability of records,
the agreement of figures two claims quote for one run, the citation keys, the
arrow manifests, and the pins against git history. Everything a tool cannot decide, whether a boundary
was the right one, whether a moved arrow touched what a claim measured, is
advised or left to review, because a check may never imply more than it
decides.

Run with --selftest first on any change to this file, because a check that
never fires and a check that cannot fire look identical.
"""

import ast
import fnmatch
import io
import os
import posixpath
import re
import shutil
import subprocess
import sys
import tempfile
from collections.abc import Callable, Generator
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager, redirect_stdout
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

LIVING = [
    "AGENTS.md",
    "README.md",
    "STATE.md",
    "docs/QUESTIONS.md",
    "docs/ARCHITECTURE.md",
    "docs/BIBLIOGRAPHY.md",
    "docs/CONVENTIONS.md",
    "docs/LIVING.md",
    "docs/RECORDS.md",
    "docs/REVIEWS.md",
    "docs/SOURCES.md",
    "docs/PROSE.md",
    "docs/BASELINE.md",
    "docs/INVARIANTS.md",
]
# A bounded document fails past this many words of prose, counted outside its tables and fenced blocks, because that
# is what a reader takes in whole; a register, the state file, the questions file, the bibliography, the invariants
# ledger and a child's upstream file, grows by rows and is not measured, and README.md answers to the baseline's schema.
UNBUDGETED = {"README.md", "STATE.md", "docs/QUESTIONS.md", "docs/BIBLIOGRAPHY.md", "docs/INVARIANTS.md", "docs/UPSTREAM.md"}
BUDGET_WORDS = 2000
HORIZON_DAYS = 90
# In-flight work that has not moved in this long is either finished or stalled, and Now is
# for neither; the shorter horizon is what makes the sweep mechanical where it can be.
NOW_HORIZON_DAYS = 30
NOW_CAP = 5
# The numbered record folders; inherited/ exists only in a project built from this template and
# carries the template's own records whole, keeping their numbers.
RECORD_FOLDERS = ("docs/decisions", "docs/inherited", "docs/claims")

CLAIM_STATUS = re.compile(r"^Status: (Conjecture|Supported|Refuted|Stale|Superseded by \d{4})$")
DECISION_STATUS = re.compile(r"^Status: (Accepted|Superseded by .+)$")
RECORD_NAME = re.compile(r"^\d{4}-[a-z0-9-]+\.md$")
DATED_RECORD_NAME = re.compile(r"^\d{4}-\d{2}-\d{2}-[a-z0-9-]+\.md$")
# A pass names its type on its Path line and lists the blocks it ran in its Chain, one line for each with who ran
# it, so the record shows what was done and the name on it is a claim the chain can be held to.
REVIEW_SECTIONS = ("## Slice", "## Chain", "## Found", "## Changed", "## Left out")
PATH_LINE = re.compile(r"^Path: (.+?)\s*$", re.MULTILINE)
BLOCKS = (
    "Scope", "Seeds", "Reviews", "Citations", "Quick search", "Triage", "Grey scan", "String search", "Screen",
    "Second reader", "Completeness check", "Fetch", "Read", "Novelty hunt", "Checks", "Fold",
)
EVERY_CHAIN = ("Scope", "Checks", "Fold")
CHAIN_LINE = re.compile(r"^- ([^:\n]+): (.*)$", re.MULTILINE)
# The states a line of the chain may open with, each under the word the checks know it by: who ran the block, the
# owner or the agent, roles and never names, that it was handed to the owner and came back or is still out, or
# that a pass of the systematic family skipped it, with the reason.
SKIPPED = "skipped"
STATES = (
    ("owner", "ran by the owner"), ("agent", "ran by the agent"),
    ("returned", "handed to the owner, returned"), ("pending", "handed to the owner, pending"), ("skipped", SKIPPED),
)
STATE_WORDS = "ran by the owner, ran by the agent, handed to the owner, returned, handed to the owner, pending, or skipped, with its reason"
DONE = ("owner", "agent", "returned", "pending")
FINISHED = ("owner", "agent", "returned")
# Each type's core, the blocks a pass of that type cannot go without, a group of two being either of them. The
# guide of a pass lists the same table for a person, and check_path_menu holds the two to each other.
RAPID_CORE: tuple[tuple[str, ...], ...] = (("Reviews",), ("Seeds",), ("String search",), ("Screen",), ("Read",))
SYSTEMATIC_CORE: tuple[tuple[str, ...], ...] = (*RAPID_CORE, ("Second reader",), ("Citations",), ("Completeness check",))
CORES: dict[str, tuple[tuple[str, ...], ...]] = {
    "reading": (("Read",),),
    "novelty check": (("Citations", "Quick search"), ("Read",), ("Novelty hunt",)),
    "feasibility scan": (("Reviews",), ("Quick search",), ("Triage",), ("Read",)),
    "paper review": (("Seeds",), ("Reviews",), ("Citations",), ("Quick search",), ("Triage",), ("Read",), ("Novelty hunt",)),
    "tertiary review": RAPID_CORE,
    "rapid review": RAPID_CORE,
    "mapping study": RAPID_CORE,
    "multivocal review": (*RAPID_CORE, ("Grey scan",)),
    "systematic review": SYSTEMATIC_CORE,
    "custom": (),
}
# The systematic family, each of whose passes writes a line for every block of the systematic core, and the two
# of its types that write Found as a table of facets.
FAMILY = ("tertiary review", "rapid review", "mapping study", "multivocal review", "systematic review")
TABLED = ("mapping study", "multivocal review")
# A row of the guide's table of types: the type, when it is asked for, its core and what it may say.
MENU_ROW = re.compile(r"^\| ((?!Type \|)[A-Z][a-z]+(?: [a-z]+)?) \| [^|]* \| ([^|]*?) \| [^|]* \|\s*$", re.MULTILINE)
# The sentence that dates the chain rule in history, so the shape binds a pass added from the commit that carries
# it on and never a pass that landed before it, which keeps the shape it was written in.
CHAIN_SCOPE = "review passes held to a type and a chain of blocks from the rule's arrival on"
COMPLETENESS = re.compile(r"^Completeness: (exhausted|judgment)\s*$", re.MULTILINE)
# The depth a pass read a work at, one word beside its key on its own line of Found: full where the
# work itself was opened and read for the slice, abstract where only an abstract, a summary or a
# snippet was, secondary where the work was known through another work and never opened.
DEPTH_LINE = re.compile(r"^- \[([a-z][a-z0-9]*[0-9]{4}[a-z]?|[a-z][a-z0-9]*-[0-9]{4})\] (full|abstract|secondary)\s*$", re.MULTILINE)
# The same mark in a table row, the key and its depth in the first two cells, where a pass classified
# what it found and the further columns carry the facets.
DEPTH_ROW = re.compile(r"^\| \[([a-z][a-z0-9]*[0-9]{4}[a-z]?|[a-z][a-z0-9]*-[0-9]{4})\] \| (full|abstract|secondary) \|", re.MULTILINE)
# A row of a classification, the key and its depth followed by at least one facet.
FACET_ROW = re.compile(DEPTH_ROW.pattern + r" *[^|\s][^|]*\|", re.MULTILINE)
# The funnel a pass counts in its Boundary, from the records a search returned to the works read in full,
# never rising, its last two numbers agreeing with the keys Found names and marks full.
FLOW = re.compile(r"^Flow: retrieved (\d+), screened (\d+), entered (\d+), read in full (\d+)\s*$", re.MULTILINE)
UNCOUNTED = "a funnel is counted by a string search that was screened"
# The seeds line names the works a pass knew to be relevant before it searched. Where a string search ran they
# test it, and the line counts those fixed, those the indexes hold and those the strings found, so a search is
# measured by what it was known to owe.
SEEDS_NAMED = re.compile(r"^Seeds: (\d+) named(.*)$", re.MULTILINE)
SEEDS_TESTED = re.compile(r"^Seeds: (\d+) fixed, (\d+) indexed, (\d+) found(.*)$", re.MULTILINE)
# A seed read whole and found to fail the criteria was mis-chosen; its key carries this mark in the seeds
# line, it stays counted among the fixed, its miss is charged to no string, and Found does not name it,
# because Found is what the pass entered.
MISCHOSEN = re.compile(r"\[([a-z][a-z0-9]*[0-9]{4}[a-z]?|[a-z][a-z0-9]*-[0-9]{4})\] \(mis-chosen\)")
# An extending pass names the date it extends from, set before the day the prior pass ran, so a work
# indexed after that day and dated before it does not fall between two passes that meet exactly.
SINCE = re.compile(r"\bfrom (\d{4}-\d{2}-\d{2})\b")
# A round of citations counts the works it started from, the candidates they gave and the works it entered; a quick
# search writes each query as typed with where it ran, the day and how many results were read; a grey scan writes
# the rule it stopped by; and a novelty hunt writes one difference line for each neighbor.
ROUND = re.compile(r"^Round (\d+): from (\d+), candidates (\d+), new (\d+)\s*$", re.MULTILINE)
QUERY = re.compile(r"^Query: \S.* in \S.* on \d{4}-\d{2}-\d{2}, top \d+ read\s*$", re.MULTILINE)
GREY_STOP = re.compile(r"^Grey stop: \S.*$", re.MULTILINE)
DIFFERENCE = re.compile(r"^- \[([a-z][a-z0-9]*[0-9]{4}[a-z]?|[a-z][a-z0-9]*-[0-9]{4})\]:(.*)$", re.MULTILINE)
# A line a block owes, written as an item of a list, whatever label the item opens with.
LISTED_LINE = re.compile(r"^[-*] +(?:[^:\n]*: )?(Nearest review|Seeds|Round \d+|Query|Grey stop|Flow|Screening|Completeness):", re.MULTILINE)
# A pass names the review that already covers most of its slice, by key, with what the pass adds, or says that
# none stands near, because a pass that repeats a standing review is a pass nobody needed.
NEAREST = re.compile(r"^Nearest review: (none found\b.*|\[(?:[a-z][a-z0-9]*[0-9]{4}[a-z]?|[a-z][a-z0-9]*-[0-9]{4})\].*)$", re.MULTILINE)
# A screen names its log, one record per reader under docs/screening/ with a decision and a reason per record
# screened, so the funnel's contents are kept and not only its counts.
SCREENING = re.compile(r"^Screening: \[[^\]]+\]\(([^)\s]+)\)\s*$", re.MULTILINE)
SCREENING_SCOPE = "review passes held to a screening line in Boundary, and screening logs to their shape, from the rule's arrival on"
LOG_HEADER = "| Stage | Id | Work | Decision | Reason |"
LOG_ROW = re.compile(r"^\| (abstract|full) \| ([^|]*?) \| ([^|]*?) \| (included|excluded|unsure) \| ([^|]*?) \|\s*$", re.MULTILINE)
# The questions file opens with the aim and asks one numbered question per section, each holding the
# claims that serve it; a number is never reused, so the headings count from one without a gap.
QUESTIONS_FILE = "docs/QUESTIONS.md"
QUESTION_HEADING = re.compile(r"^### (\d+)\. (.+)$", re.MULTILINE)
CLAIM_LINK = re.compile(r"\]\((?:\.\./)*claims/(\d{4})-[a-z0-9-]+\.md(?:#[^)\s]*)?\)")
DECISION_LINK = re.compile(r"\]\((?:\.\./)*(?:decisions|inherited)/\d{4}-[a-z0-9-]+\.md(?:#[^)\s]*)?\)")
NO_CONJECTURE = "Not yet conjectured"
WITHDRAWN = "Withdrawn"
QUESTION_NUMBER = re.compile(r"\bquestion (\d+)\b", re.IGNORECASE)
# The upstream file a project built from this template carries: one Open section, entries dated by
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
# A key is an author name closed by a year, or a standard's designation with
# its year suffixed, so digits may sit inside the name (ieee754-2019).
KEY_FORM = r"[a-z][a-z0-9]*[0-9]{4}[a-z]?|[a-z][a-z0-9]*-[0-9]{4}"
CITE_KEY = re.compile(rf"\[({KEY_FORM})\](?!\()")
# A key inside backticks names the form and cites nothing, so code spans are blanked before
# citations are read; the rulebook's own example of the form is the case that needs this.
CODE_SPAN = re.compile(r"```.*?```|`[^`\n]*`", re.DOTALL)
BIB_ENTRY = re.compile(rf"^- \*\*({KEY_FORM})\*\*:")
# Bracketed text shaped like a key, a name that holds a year, whatever else it carries. The two patterns
# above read a key of the form and nothing else, so a key outside it, with a word after its year, a capital,
# or a hyphen in its name, is seen by no check until this pattern finds it.
KEY_SHAPED = re.compile(r"\[([A-Za-z][A-Za-z0-9-]*[0-9]{4}[A-Za-z0-9-]*)\](?!\()")
# A record that holds such text admits no edit that could mend it, so the form binds a record from the
# arrival of its own scope sentence like every history-reading check, and a living document whatever its age.
KEY_FORM_SCOPE = "records held to the form of a citation key"
# The standing of a source, the sentence that closes its entry: reviewed, a preprint with the day it was last
# checked for a published version, or grey literature by the tier of its outlet's control.
STANDING = re.compile(
    r"Source: (reviewed|preprint, checked (\d{4}-\d{2}-\d{2})|grey, (?:first|second|third) tier|retracted, noticed (\d{4}-\d{2}-\d{2}))\.\s*$"
)
FLOOR_LINE = re.compile(r"^Evidence floor: (.+?)\s*$", re.MULTILINE)
# A preprint ranks with the first grey tier: unreviewed, but issued by an outlet that controls what it holds.
# A retracted work ranks below every floor, so a Supported claim resting on one is advised floor or none.
STANDING_RANK = {"reviewed": 4, "preprint": 3, "grey, first tier": 3, "grey, second tier": 2, "grey, third tier": 1, "retracted": 0}
LEGAL_FLOORS = tuple(standing for standing in STANDING_RANK if standing != "retracted")
# A record wraps at seventy-two columns, so the space between the arrow and the hash may be a line break;
# any whitespace is read there, because a pin the matcher skips is a run the audit never holds.
PIN = re.compile(r"arrows/([a-z0-9-]+)\s+at\s+([0-9a-f]{7,40})\b")
# A manifest's verification: a claim number and the commit at which its figures reproduced.
VERIFIED = re.compile(r"\b(\d{4}) at ([0-9a-f]{7,40})\b")
# Evidence observed once and never re-run declares itself on one line of the Evidence section.
RECORDED = re.compile(r"^Recorded: (.+)$", re.MULTILINE)
LINK = re.compile(r"\]\(([^)\s]+)\)")
PATH_TOKEN = re.compile(r"`([^`\n]+)`")
# A figure a claim rests on, written on its own line so two records can be held to one value.
FIGURE = re.compile(r"^figure ([a-z0-9_-]+): (.+?)\s*$", re.MULTILINE)
# A record's changed lines are read from the diff by hunk: after a hunk header every line that
# opens with a minus or a plus is a removed or an added line, whatever its content begins with,
# so a bullet edited inside a record counts like any other line; the +++ and --- file headers
# arrive before the first hunk and are never read as lines. Changed lines are judged in pairs: a
# Status line may move, and a link target may move to one that resolves, because a path points
# at the present while the record's words describe the past.
LINK_TARGET = re.compile(r"\]\(([^)\s]+)\)")
# A name that stands before a slash anywhere in the map or the baseline is a housed directory.
HOUSED = re.compile(r"([A-Za-z0-9_.-]+)/")
# This sentence dates the immutability rule's arrival in the tree's own history, so it is what
# the check searches for, never the function's name, which a child's past may already carry.
# Changing what the check covers changes this sentence, and the anchor moves forward with it.
IMMUTABILITY_SCOPE = "records held immutable on every line beyond their Status line and a link target repaired to resolve: every file below a subfolder of docs/ except the arrow manifests"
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
# script, which carries the list, and the arrows, whose own audits read them; a record is skipped
# by its depth under docs/.
VOCABULARY_SKIP = ("arrows/", ".github/", "docs/PROSE.md", "scripts/audit_inquiry.py")
# A record cited by its number alone says nothing about whose sequence it belongs to, and in a project
# built from the style the same number names an inherited record and one of the project's own. A citation
# names its owner, the style's or this project's own, or stands inside a titled link, which the citation
# check holds; the files the vocabulary advisory skips are quoting ground here too.
BARE_CITATION = re.compile(r"(?<!\[)(?<!'s )(?<!inherited )(?<!own )\b(?:decision|record)s? (0\d{3})\b")
# A line that names the same record with its owner clears a bare mention on that line, so a form kept
# byte for byte, a serialized string compared as written, keeps its bytes and the comment beside it answers.
OWNED_CITATION = re.compile(r"(?:'s |inherited |own )(?:decision|record)s? (0\d{3})\b")
# The invariants ledger's header row, the words a rung may be, and the shape of a holder: a tracked
# path in backticks with an optional quoted needle the file must contain, or the word review, which
# pairs only with the review rung. Every review row is advised on every run, so a claim nothing
# decides cannot hide behind a green; whether a row is honest stays with review.
INVARIANTS_HEADER = "| Claim | Held by | Rung |"
RUNGS = ("impossible", "generated cases", "listed cases", "advised", "review")
HOLDER = re.compile(r'^`([^`]+)`(?: "([^"]+)")?$')
# The audits are skipped as quoting ground, because they carry the banned-word list the vocabulary advisory reads.
CODESPELL_SKIP = ".git,node_modules,.hypothesis,__pycache__,dist,package-lock.json,*.svg,*.png,*.ico,*.woff,*.woff2,*.map,decisions,claims,reviews,inherited,mockServiceWorker.js,arrows,audit_docs.py,audit-docs.mjs,audit_inquiry.py"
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
    done = subprocess.run(
        ["git", *args], cwd=ROOT, input=stdin or None, capture_output=True, text=True, encoding="utf-8", errors="replace", check=False
    )
    answer = done.stdout.strip() if done.returncode == 0 else ""
    if memory is not None:
        memory[key] = answer
    return answer


def tracked_files() -> list[str]:
    """Every tracked path, posix and relative to the root, so untracked local clutter never fires a check."""
    return [p for p in git("ls-files", "-z").split("\0") if p]


def declared_generated() -> set[str]:
    """Every tracked path the attributes file declares linguist-generated, written by a machine and kept as it was written, so the prose law does not read it."""
    tracked = tracked_files()
    if not tracked:
        return set()
    fields = git("check-attr", "linguist-generated", "-z", "--stdin", stdin="\0".join(tracked)).split("\0")
    return {fields[i] for i in range(0, len(fields) - 2, 3) if fields[i + 2] in ("set", "true")}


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


def check_record_names(problems: list[str], root: Path) -> None:
    """Records written after the cap arrived keep their filenames within it; carried folders are exempt."""
    docs = root / "docs"
    if root != ROOT or not docs.is_dir():
        return
    arrival = first_commit(RECORD_NAME_SCOPE, "scripts/audit_inquiry.py")
    added = added_commits("docs")
    for path in sorted(docs.rglob("*.md")):
        rel = path.relative_to(root).as_posix()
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


def aligned_at_host(root: Path) -> bool:
    """Whether the upstream file aligns this tree at the host's own commit, as an arrow carried inside its style's repository is."""
    upstream = root / "docs/UPSTREAM.md"
    return upstream.exists() and HOST_OWN_COMMIT in upstream.read_text(encoding="utf-8", errors="replace")


def check_dispositions(problems: list[str], root: Path) -> None:
    """Every record the inherited folder gained after adoption is cited by a record of the project's own."""
    inherited = root / "docs/inherited"
    if root != ROOT or not inherited.is_dir() or aligned_at_host(root) or not git("ls-tree", "-r", "--name-only", "HEAD", "--", "docs/inherited"):
        return
    cited: set[str] = set()
    for record in (root / "docs/decisions").glob("*.md"):
        cited.update(INHERITED_CITATION.findall(record.read_text(encoding="utf-8", errors="replace")))
    uncited = [p for p in sorted(inherited.glob("*.md")) if RECORD_NAME.match(p.name) and p.name[:4] not in cited]
    if not uncited:
        return
    arrival = first_commit(DISPOSITION_SCOPE, "scripts/audit_inquiry.py")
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


def check_template_copies(problems: list[str], root: Path) -> None:
    """No record of the project's own is an inherited record's body under another number."""
    inherited = root / "docs/inherited"
    decisions = root / "docs/decisions"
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
    """Whether a tracked path is a record, a file below a subfolder of docs/ other than the arrow manifests, which immutability keeps from being edited."""
    return rel.startswith("docs/") and rel.count("/") >= 2 and not rel.startswith("docs/arrows/")


def bound_from_arrival(born: str | None, arrival: str | None) -> bool:
    """Whether a rule that binds from its arrival judges a record: one not yet in history always, one in history only when born in the arrival commit or after it."""
    return born is None or (arrival is not None and not is_before(born, arrival))


def judged_for_dashes(rel: str, born: str | None, arrival: str | None) -> bool:
    """Whether a file's count is judged, which every editable file's is and a record's only when born in the commit that brought the scope or after it."""
    if not is_record(rel):
        return True
    return bound_from_arrival(born, arrival)


def check_em_dashes(problems: list[str], root: Path) -> None:
    """Every tracked text file of the inquiry layer stays within the em dash budget, a record from the rule's arrival on; an arrow's audit counts its own."""
    if root != ROOT:
        return
    over: list[tuple[str, int]] = []
    declared = declared_generated()
    for rel in tracked_files():
        path = root / rel
        if rel.startswith(("arrows/", "docs/inherited/")) or rel in declared or not path.is_file():
            continue
        data = path.read_bytes()
        if b"\0" not in data and data.count(EM_DASH) > EM_DASH_BUDGET:
            over.append((rel, data.count(EM_DASH)))
    if not over:
        return
    arrival = first_commit(EM_DASH_SCOPE, "scripts/audit_inquiry.py")
    added = added_commits("docs")
    for rel, count in over:
        if judged_for_dashes(rel, added.get(rel), arrival):
            problems.append(
                f"{rel} carries {count} em dashes; the budget is {EM_DASH_BUDGET} per file, and a file a machine wrote"
                " and the tree keeps as written is declared linguist-generated in .gitattributes"
            )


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
            joined += CODE_SPAN.sub(" ", line[2:] if line.startswith(("- ", "* ")) else line) + " "
        for match in SPLICE.finditer(joined):
            if len(match.group(1).split()) >= 3:
                colon = match.end() - 2
                number = block[max(i for i, start in enumerate(starts) if start <= colon)][0]
                found.append((number, match.group(1).strip()[-40:]))
    return found


def advise_splices(advice: list[str], root: Path) -> None:
    """A colon opening a lowercase clause in a record main does not hold yet, advised and never gated.

    A list colon and a spliced one look alike to a machine, so the verdict is the writer's, and the
    advisory falls silent once the record has landed, because a defect found in a merged record stays.
    """
    if root != ROOT:
        return
    for rel in unlanded_records():
        for number, clause in splice_candidates((root / rel).read_text(encoding="utf-8", errors="replace")):
            advice.append(
                f"{rel}:{number}: the colon after {clause!r} opens a lowercase clause;"
                " a list, a quote or a label keeps its colon, and a spliced clause becomes two sentences"
            )


def advise_vocabulary(advice: list[str], root: Path) -> None:
    """The prose law's banned vocabulary in living prose and code, advised because an honest term reads like a tell; a declared generated file is a machine's words and is left alone."""
    if root != ROOT:
        return
    generated = declared_generated()
    for rel in tracked_files():
        path = root / rel
        if rel in generated or rel.startswith(VOCABULARY_SKIP) or (rel.startswith("docs/") and rel.count("/") >= 2) or not path.is_file():
            continue
        data = path.read_bytes()
        if b"\0" in data:
            continue
        for number, line in enumerate(data.decode("utf-8", errors="replace").splitlines(), 1):
            hit = VOCABULARY.search(line)
            if hit:
                advice.append(f"{rel}:{number}: inflated vocabulary or weasel attribution, {hit.group(0)!r}; the verdict is review's")


def check_bare_citations(problems: list[str], root: Path) -> None:
    """No living document or tracked configuration cites a record by its number alone; a declared generated file is left alone."""
    if root != ROOT:
        return
    generated = declared_generated()
    for rel in tracked_files():
        path = root / rel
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


def spelling_paths(tracked: set[str], root: Path) -> list[str]:
    """The tracked paths the spelling pass reads, in order: a file that stands in the tree, no part of its path hidden or named in the skip list, since the tool applies both rules on a walk and neither to a file it is handed."""
    skip = CODESPELL_SKIP.split(",")
    return sorted(
        path for path in tracked
        if (root / path).is_file() and not any(part.startswith(".") or any(fnmatch.fnmatch(part, glob) for glob in skip) for part in path.split("/"))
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


def advise_spelling(advice: list[str], root: Path, limit: int = SPELLING_BATCH) -> None:
    """Misspellings in the files git tracks and no other, advised where codespell is installed and named as not run elsewhere; the tool is handed those files by name, a bounded run at a time, so nothing beside the tree is read.

    The pass spawns a process for each run of paths, so it runs once per audit command rather than with the
    checks the proofs repeat forty times, and its proof calls it directly. A limit past the pass's own is
    refused, because a run that long is one the pass never makes and one a system may refuse to start.
    """
    if limit > SPELLING_BATCH:
        raise ValueError(f"a run of {limit} characters is longer than the {SPELLING_BATCH} the spelling pass allows itself")
    tool = shutil.which("codespell")
    if tool is None or root != ROOT:
        return
    # The tool is a development dependency of the arrows, and the arguments are this script's own constants,
    # the project's own list of terms, which lives beside the check and is never recopied, and paths git tracks.
    own_terms = ["--ignore-words", IGNORE_FILE] if (root / IGNORE_FILE).is_file() else []
    for batch in spelling_batches(spelling_paths(set(tracked_files()) - declared_generated(), root), limit):
        done = subprocess.run([tool, "--builtin", CODESPELL_BUILTIN, *own_terms, *batch], cwd=root, capture_output=True, text=True, encoding="utf-8", errors="replace", check=False)
        advice.extend(
            f"{line.strip()}; correct it, or name a real term of the domain in {IGNORE_FILE}, one word per line"
            for line in done.stdout.splitlines()
            if line.strip()
        )


def local_main() -> bool:
    """Whether the tree has a local branch named main, which the stale-branch check reads against."""
    return bool(git("rev-parse", "--verify", "--quiet", "refs/heads/main"))


def check_stale_branches(problems: list[str], root: Path) -> None:
    """No local branch beside main and the ones checked out is already merged into main, or a landed branch outlives its landing."""
    if root != ROOT or not local_main():
        return
    for line in git("for-each-ref", "--format=%(refname:short)%09%(worktreepath)", "refs/heads/").splitlines():
        name, _, worktree = line.partition("\t")
        if not name or name == "main" or worktree:
            continue
        if git("rev-list", "--count", f"main..{name}") == "0":
            problems.append(
                f"branch {name} is already merged into main and still exists;"
                " a landed branch is deleted in the push that moves main, and a local one goes with it"
            )


def living_documents(root: Path) -> list[str]:
    """The spine plus the enumerable organic zone: docs/*.md and the arrow manifests.

    Records under docs/decisions/ and docs/claims/ describe the past, are exempt
    from every living-document rule, and are shaped by their own checks instead.
    """
    rels = list(LIVING)
    if (root / "docs").exists():
        for path in sorted((root / "docs").glob("*.md")):
            rel = f"docs/{path.name}"
            if rel not in rels:
                rels.append(rel)
    if (root / "docs/arrows").exists():
        rels.extend(f"docs/arrows/{path.name}" for path in sorted((root / "docs/arrows").glob("*.md")))
    return rels


def index_rows(agents: str) -> str:
    """The documentation index table alone, because registration means a row there."""
    if "## Documentation index" not in agents:
        return ""
    return agents.split("## Documentation index", 1)[1].split("\n## ", 1)[0]


def check_living(problems: list[str], root: Path) -> None:
    """Budgets, presence, index registration, and the STATE schema."""
    agents = (root / "AGENTS.md").read_text(encoding="utf-8", errors="replace") if (root / "AGENTS.md").exists() else ""
    rows = index_rows(agents)
    check_living_documents(problems, root, rows)
    check_state(problems, root)
    check_docs_below_top(problems, root, rows)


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


def check_living_documents(problems: list[str], root: Path, rows: str) -> None:
    """Every living document exists, stays within its budget where bounded, and has its row in the index."""
    for rel in living_documents(root):
        path = root / rel
        if not path.exists():
            problems.append(f"{rel}: missing living document")
            continue
        words = prose_words(path.read_text(encoding="utf-8", errors="replace"))
        if rel not in UNBUDGETED and words > BUDGET_WORDS:
            problems.append(f"{rel}: {words} words of prose, budget is {BUDGET_WORDS}")
        # The manifests are registered as a folder, one row covering the set.
        registered = f"({rel})" in rows or (rel.startswith("docs/arrows/") and "(docs/arrows/)" in rows)
        if rel not in ("AGENTS.md", "README.md") and not registered:
            problems.append(f"{rel}: not registered in the AGENTS.md index")


def check_state(problems: list[str], root: Path) -> None:
    """The STATE schema over a tree's state file, where it has one."""
    state = root / "STATE.md"
    if not state.exists():
        return
    binding = first_commit(STATE_AGE_SCOPE, "scripts/audit_inquiry.py") if root == ROOT else None
    check_state_text(problems, state.read_text(encoding="utf-8", errors="replace"), binding, datetime.now(UTC).date())


def check_state_text(problems: list[str], text: str, binding: str | None, today: date) -> None:
    """A title over the four sections in order, each holding dated entries within their horizons or its empty line alone, and a capped Now."""
    sections = re.findall(r"^## (.+)$", text, re.MULTILINE)
    if sections != list(STATE_SECTIONS):
        problems.append(f"STATE.md: sections are {sections}, not the four the schema fixes")
    held = state_sections(problems, text)
    check_state_lines(problems, held)
    check_state_entries(problems, held, binding, today)
    now = held.get("Now", [])
    if len(now) > NOW_CAP:
        problems.append(
            f"STATE.md: Now holds {len(now)} entries against the cap of {NOW_CAP}; "
            f"sweep finished work into git's memory"
        )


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


def check_state_entries(problems: list[str], held: dict[str, list[tuple[int, str]]], binding: str | None, today: date) -> None:
    """Every entry is within its section's horizon, and no queued entry has stood for two of them."""
    for section, lines in held.items():
        horizon = NOW_HORIZON_DAYS if section == "Now" else HORIZON_DAYS
        for line_no, raw in lines:
            stamp = STATE_TEXT.search(raw)
            if not stamp:
                continue
            age = (today - date.fromisoformat(stamp.group(1))).days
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


def check_docs_below_top(problems: list[str], root: Path, rows: str) -> None:
    """Below the top level, docs/ holds registered record folders of dated records and the manifests, nothing else.

    Everything else under docs/ is a document with a room or it does not exist. A file below
    a subdirectory is registered by its own path or by its directory's row in the index; a
    file that is not markdown has no species and no room here at all. A record folder beyond
    the numbered ones holds dated documents, registered by its own row; a living document
    belongs at the top as a flat UPPERCASE file, where the naming and budget rules can see it,
    so anything else below a subfolder fails.
    """
    for tracked in tracked_files() if root == ROOT else []:
        if not tracked.startswith("docs/") or tracked.startswith(("docs/decisions/", "docs/claims/", "docs/arrows/")):
            continue
        if tracked.count("/") == 1:
            if not tracked.endswith(".md"):
                problems.append(f"{tracked}: docs/ holds markdown documents only; assets live where the baseline sends them")
            continue
        folder = "/".join(tracked.split("/")[:2])
        if f"({folder}/)" not in rows:
            problems.append(f"{tracked}: {folder}/ has no row in the AGENTS.md index; a subfolder of docs/ is a registered record folder or it does not exist")
        if folder != "docs/inherited" and not DATED_RECORD_NAME.match(tracked.rsplit("/", 1)[-1]):
            problems.append(
                f"{tracked}: a file below a docs/ subfolder is a dated record named YYYY-MM-DD-short-kebab-title.md; "
                f"a living document is a flat UPPERCASE file at the top of docs/"
            )


def asked_questions(root: Path) -> list[int]:
    """The numbers the questions file asks, in the order its headings stand; nothing where the file is absent."""
    path = root / QUESTIONS_FILE
    if not path.exists():
        return []
    return [int(m.group(1)) for m in QUESTION_HEADING.finditer(path.read_text(encoding="utf-8", errors="replace"))]


def question_sections(text: str) -> list[tuple[int, str]]:
    """Each question's number with the text of its section, which runs to the next question or to the next section of the file."""
    headings = list(QUESTION_HEADING.finditer(text))
    sections: list[tuple[int, str]] = []
    for index, heading in enumerate(headings):
        end = headings[index + 1].start() if index + 1 < len(headings) else len(text)
        closing = re.search(r"^## ", text[heading.end():end], re.MULTILINE)
        if closing is not None:
            end = heading.end() + closing.start()
        sections.append((int(heading.group(1)), text[heading.end():end]))
    return sections


def check_questions(problems: list[str], root: Path) -> None:
    """The questions file opens with the aim, numbers its questions from one without a gap, and agrees with the ledger.

    Every question's section links a claim that serves it, says Not yet conjectured, or says
    Withdrawn with the record that withdrew it, and every claim still standing, its status
    anything but Superseded, is linked from at least one question, because a claim that serves
    no question and a question nothing serves are the two ways the map and the ledger drift
    apart. Which question a claim serves, and whether a question is answered, stay with review.
    """
    path = root / QUESTIONS_FILE
    if not path.exists():
        return
    text = path.read_text(encoding="utf-8", errors="replace")
    opening: list[str] = []
    for line in text.split("\n")[1:]:
        if line.startswith("#"):
            break
        opening.append(line)
    if not any(line.strip() for line in opening):
        problems.append(f"{QUESTIONS_FILE}: opens with no aim; the paragraph under the title says what the inquiry is about and what would answer it, before its first section")
    sections = question_sections(text)
    numbers = [number for number, _ in sections]
    if not numbers:
        problems.append(f"{QUESTIONS_FILE}: asks no question; each question is a section headed ### N. and the question, numbered from 1")
    elif numbers != list(range(1, len(numbers) + 1)):
        counted = ", ".join(str(number) for number in numbers)
        problems.append(f"{QUESTIONS_FILE}: questions are numbered {counted}; the headings count from 1 without a gap or a repeat, because a number is never reused and a withdrawn question keeps its place")
    check_question_homes(problems, root, check_question_sections(problems, sections))


def check_question_sections(problems: list[str], sections: list[tuple[int, str]]) -> set[str]:
    """Every question links a claim, says Not yet conjectured, or says Withdrawn with its record; the claims linked are returned."""
    linked: set[str] = set()
    for number, body in sections:
        claims = set(CLAIM_LINK.findall(body))
        linked |= claims
        if WITHDRAWN in body and DECISION_LINK.search(body) is None:
            problems.append(f"{QUESTIONS_FILE}: question {number} is withdrawn without the record that withdrew it; a withdrawn question links its decision record")
        elif not claims and NO_CONJECTURE not in body and WITHDRAWN not in body:
            problems.append(f"{QUESTIONS_FILE}: question {number} names no claim; a question's section links the claims that serve it, says Not yet conjectured, or says Withdrawn with the record that withdrew it")
    return linked


def check_question_homes(problems: list[str], root: Path, linked: set[str]) -> None:
    """Every claim whose status is not Superseded is linked from at least one question."""
    claims = root / "docs/claims"
    if not claims.is_dir():
        return
    for path in sorted(claims.glob("*.md")):
        lines = path.read_text(encoding="utf-8", errors="replace").split("\n")
        if any(line.startswith("Status: Superseded") for line in lines) or path.name[:4] in linked:
            continue
        problems.append(f"docs/claims/{path.name}: is linked from no question in {QUESTIONS_FILE}; every standing claim serves a question, so that question's section links it")


def check_records(problems: list[str], root: Path) -> None:
    """Names and status lines for every numbered record folder, and claim shapes."""
    for folder, status in (
        ("docs/decisions", DECISION_STATUS),
        ("docs/inherited", DECISION_STATUS),
        ("docs/claims", CLAIM_STATUS),
    ):
        # Numbers are unique within a folder and never compared across them; two sessions that
        # each wrote the next number merge without a textual conflict, and this is where it shows.
        advice = "recopy the folder whole from the template" if folder == "docs/inherited" else "renumber the newer record"
        numbers: dict[str, str] = {}
        for path in sorted((root / folder).glob("*.md")):
            rel = f"{folder}/{path.name}"
            if not RECORD_NAME.match(path.name):
                problems.append(f"{rel}: name breaks NNNN-kebab-title.md")
            number = path.name[:4]
            if number in numbers:
                problems.append(f"{folder}/: {numbers[number]} and {path.name} share the number {number}; {advice}")
            numbers[number] = path.name
            text = path.read_text(encoding="utf-8", errors="replace")
            lines = text.split("\n")
            if not any(status.match(l) for l in lines):
                problems.append(f"{rel}: no legal Status line")
            if not any(l.startswith("Date: ") for l in lines):
                problems.append(f"{rel}: no Date line")
            if folder.endswith("claims"):
                check_claim_shape(problems, rel, text, lines)


def check_claim_shape(problems: list[str], rel: str, text: str, lines: list[str]) -> None:
    """A claim carries its three sections, evidence that matches its status, and a reopening condition when refuted.

    A superseded record is exempt on both sides. Its evidence lives in its superseder,
    because immutability forbids a conjecture ever gaining evidence in place. The owner
    approved this rule after the check wrongly failed the first settled conjecture.
    """
    for section in ("## Claim", "## Evidence", "## Threats"):
        if section not in text:
            problems.append(f"{rel}: section {section!r} missing")
    body = text.split("## Evidence", 1)[-1].split("##", 1)[0].strip()
    is_conjecture = any(l == "Status: Conjecture" for l in lines)
    is_superseded = any(l.startswith("Status: Superseded by") for l in lines)
    if is_conjecture and body != "None.":
        problems.append(f"{rel}: a Conjecture carries evidence; support it or empty it")
    if not is_conjecture and not is_superseded and body == "None.":
        problems.append(f"{rel}: a settled claim has no evidence")
    if any(l.startswith("Status: Refuted") for l in lines) and "eopen" not in text:
        problems.append(f"{rel}: a Refuted claim names no reopening condition")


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


def ignored(token: str, root: Path) -> bool:
    """Whether git ignores the path a token names, a folder named with its slash being judged by a file in it, which a pattern for the folder covers and a blank line never does.

    An ignored path is by declaration not part of the tree, so a living document naming one claims
    nothing the tree can be held to, whatever happens to exist on the machine the audit runs on.
    """
    # The token comes from a tracked document and git is the tool the family runs on. A path git refuses to
    # judge, one beyond a symbolic link, is judged by the nearest ancestor git answers for, because the ignore
    # file that covers the link covers everything reached through it.
    rel = repo_relative(token)
    while rel:
        done = subprocess.run(["git", "check-ignore", "-q", "--", asked(rel)], cwd=root, capture_output=True, check=False)
        if done.returncode in (0, 1):
            return done.returncode == 0
        rel = rel.rstrip("/").rpartition("/")[0]
    return False


def ignored_many(rels: list[str], root: Path) -> set[str]:
    """The paths among these the ignore file covers, asked of git in one call, or one by one where git refuses the batch."""
    if not rels:
        return set()
    named = {asked(rel): rel for rel in rels}
    done = subprocess.run(
        ["git", "check-ignore", "--stdin", "-z"], cwd=root, input="\0".join(named), capture_output=True, text=True, encoding="utf-8", errors="replace", check=False
    )
    if done.returncode in (0, 1):
        return {named[path] for path in done.stdout.split("\0") if path in named}
    return {rel for rel in rels if ignored(rel, root)}


def path_shaped(token: str) -> bool:
    """Whether a backticked token has the shape of a path at all, whatever the tree knows of it."""
    if "/" not in token or " " in token:
        return False
    if any(ch in token for ch in "<>*{}$|\\=\"'"):
        return False
    return "://" not in token and not token.startswith(("http", "-", "@"))


def claims_to_be_path(token: str, root: Path) -> bool:
    """Whether a backticked token is claiming to be a repository path.

    Only tokens rooted in something the repository root knows are checked; an
    unknown first segment is prose, not a path (placeholders, media types).
    """
    if not path_shaped(token):
        return False
    first = repo_relative(token).split("/")[0]
    return (root / first).exists()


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


def record_title(record: Path) -> str | None:
    """The title a record's heading states, after its number, or None where the heading is not in the form."""
    first = record.read_text(encoding="utf-8", errors="replace").split("\n", 1)[0].strip()
    if not first.startswith("# ") or ". " not in first:
        return None
    return first.split(". ", 1)[1].strip()


def check_record_citations(problems: list[str], rel: str, path: Path, text: str) -> None:
    """Every link to a record carries the record's title in the same paragraph, so the sentence stands without the click."""
    for paragraph in re.split(r"\n\s*\n", text):
        for target in LINK.findall(paragraph):
            record = path.parent / target.split("#", 1)[0]
            if not RECORD_LINK.search(target.split("#", 1)[0]) or not record.exists():
                continue
            title = record_title(record)
            if title is None or title in paragraph:
                continue
            line = text.count("\n", 0, text.find(f"]({target})")) + 1
            problems.append(f"{rel}:{line}: cites {record.name[:4]} without its title; a citation carries the number and the title, {title}")


def check_references(problems: list[str], root: Path) -> None:
    """Every relative link in a living document resolves, every root-anchored path it names exists, and every record cited carries its title."""
    for rel in living_documents(root):
        path = root / rel
        if not path.exists():
            continue
        check_record_citations(problems, rel, path, path.read_text(encoding="utf-8", errors="replace"))
        flag_dead_links(problems, rel, path, root)
        for line_no, line in enumerate(path.read_text(encoding="utf-8", errors="replace").split("\n"), 1):
            for token in PATH_TOKEN.findall(line):
                if claims_to_be_path(token, root) and not (root / repo_relative(token).rstrip("/")).exists() and not ignored(token, root):
                    problems.append(f"{rel}:{line_no}: names `{token}`, which does not exist")


def relative_links(path: Path) -> list[tuple[int, str, str]]:
    """Every relative link in the file as its line, its target and the target without its anchor; a link inside a code span is a form, not a claim."""
    prose = CODE_SPAN.sub(lambda m: re.sub(r"[^\n]", " ", m.group(0)), path.read_text(encoding="utf-8", errors="replace"))
    found: list[tuple[int, str, str]] = []
    for line_no, line in enumerate(prose.split("\n"), 1):
        for target in LINK.findall(line):
            bare = target.split("#", 1)[0]
            if bare and "://" not in bare and not bare.startswith("mailto:"):
                found.append((line_no, target, bare))
    return found


def linked_rel(rel: str, bare: str) -> str:
    """The repository-relative path a relative link names from the file that carries it."""
    return posixpath.normpath(posixpath.join(posixpath.dirname(rel), bare))


def flag_dead_links(problems: list[str], rel: str, path: Path, root: Path) -> None:
    """Every relative link in the file resolves from the file's own folder, or the ignore file withholds its target, which is no verdict either way."""
    for line_no, target, bare in relative_links(path):
        if not (path.parent / bare).exists() and not ignored(linked_rel(rel, bare), root):
            problems.append(f"{rel}:{line_no}: links to {target}, which does not resolve")


def link_bearing(root: Path) -> list[tuple[str, Path]]:
    """Every file whose relative links the audit holds, the living documents and the records of the project's own."""
    files = [(rel, root / rel) for rel in living_documents(root) if (root / rel).exists()]
    docs = root / "docs"
    if docs.is_dir():
        for path in sorted(docs.rglob("*.md")):
            rel = path.relative_to(root).as_posix()
            if rel.count("/") >= 2 and not rel.startswith(("docs/inherited/", "docs/arrows/")):
                files.append((rel, path))
    return files


def withheld_links(root: Path) -> list[str]:
    """One not-run line per relative link whose target the ignore file keeps outside the tree, saying whether it lies on this machine."""
    links = [(rel, target, linked_rel(rel, bare)) for rel, path in link_bearing(root) for _, target, bare in relative_links(path)]
    withheld = ignored_many(sorted({linked for _, _, linked in links}), root)
    lines: list[str] = []
    for rel, target, linked in links:
        if linked not in withheld:
            continue
        where = "present on this machine" if (root / linked).exists() else "absent from this machine"
        lines.append(
            f"check_record_links did not run on `{target}` for {rel}: the ignore file keeps it outside the tree,"
            f" which no checkout can vouch for; {where}"
        )
    return lines


def check_invisible(problems: list[str], root: Path) -> None:
    """No tracked text file carries an invisible character, because what a reader cannot see still changes what a compiler, a reviewer or a model reads; a generated file is kept as written."""
    if root != ROOT:
        return
    declared = declared_generated()
    for rel in tracked_files():
        path = ROOT / rel
        if rel.startswith(("arrows/", "docs/inherited/")) or rel in declared or not path.is_file():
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


def check_encoding(problems: list[str], root: Path) -> None:
    """Every tracked text file is UTF-8, because every check reads a file's text as UTF-8 and a byte outside it reaches each reader as something its writer never wrote; a generated file is kept as written."""
    if root != ROOT:
        return
    declared = declared_generated()
    for rel in tracked_files():
        path = ROOT / rel
        if rel.startswith(("arrows/", "docs/inherited/")) or rel in declared or not path.is_file():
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


def check_invariants(problems: list[str], advice: list[str], root: Path) -> None:
    """Every row of the invariants ledger names a holder in the tree and a rung from the list, and every review row is advised."""
    ledger = root / "docs/INVARIANTS.md"
    if not ledger.exists():
        return
    rows = invariant_rows(ledger.read_text(encoding="utf-8", errors="replace"))
    if rows is None:
        problems.append(f"docs/INVARIANTS.md: no table under the header {INVARIANTS_HEADER}")
        return
    tracked = set(tracked_files())
    for line, cells in rows:
        check_invariant_row(problems, advice, f"docs/INVARIANTS.md:{line}", cells, tracked)


def check_record_links(problems: list[str], root: Path) -> None:
    """Every relative link in a record of the project's own resolves; the inherited folder is checked where it was written."""
    docs = root / "docs"
    if not docs.is_dir():
        return
    for path in sorted(docs.rglob("*.md")):
        rel = path.relative_to(root).as_posix()
        if rel.count("/") < 2 or rel.startswith(("docs/inherited/", "docs/arrows/")):
            continue
        flag_dead_links(problems, rel, path, root)


def check_upstream(problems: list[str], root: Path) -> None:
    """The upstream file's schema and horizon, where a project carries one."""
    path = root / "docs/UPSTREAM.md"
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
    today = datetime.now(UTC).date()
    file_pin = aligned_pin(text)
    check_alignment(problems, root, file_pin, today)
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
FROZEN_TOOLS = ("scripts/audit_inquiry.py", "scripts/cut_edition.py", "docs/inherited")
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
    binding = first_commit(ALIGNMENT_SCOPE, "scripts/audit_inquiry.py")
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


def check_upstream_kept(problems: list[str], root: Path) -> None:
    """A project whose last commit carries its style's records carries the upstream file too, so no hold on its alignment is dropped by deleting the file that states it."""
    if root != ROOT:
        return
    if not (ROOT / "docs/UPSTREAM.md").exists() and git("ls-tree", "-r", "--name-only", "HEAD", "--", "docs/inherited").strip():
        problems.append(f"docs/UPSTREAM.md: {UPSTREAMLESS}")


def check_alignment(problems: list[str], root: Path, pin: str, today: date) -> None:
    """An aligned project is held to its alignment from the commit that made it, by a record of its own that names the commit, by the files the style carries verbatim standing as that commit left them, by the horizon, and by a postponement that names no other commit."""
    if root != ROOT:
        return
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
    for part in UPSTREAM_PARTS:
        if part not in chunk:
            problems.append(f"{label}: part {part}** missing")
    if not any(why in chunk for why in UPSTREAM_WHY):
        problems.append(f"{label}: neither Why it is believed better nor What was worked around")
    hit = UPSTREAM_ADDRESS.search(entry.group(2) + "\n" + chunk)
    if hit:
        problems.append(f"{label}: carries {hit.group(0)!r}, an address, a URL, an email or an absolute path; an entry names none, because it is written to leave the repository")
    if (today - date.fromisoformat(entry.group(1))).days > HORIZON_DAYS:
        problems.append(
            f"{label}: past the {HORIZON_DAYS}-day horizon; re-verify against the template and re-date,"
            " or make it the project's own decision and delete it"
        )


def check_rooms(problems: list[str], root: Path) -> None:
    """Every tracked root directory and root file has a room in the map or the baseline.

    The inquiry layer draws no package tree, so a directory is housed when its name stands
    before a slash anywhere in docs/ARCHITECTURE.md or docs/BASELINE.md, and a root file when
    either names it in backticks. Deeper structure belongs to the arrows and their own law.
    """
    if root != ROOT:
        return
    named: set[str] = set()
    for rel in ("docs/ARCHITECTURE.md", "docs/BASELINE.md"):
        if (root / rel).exists():
            text = (root / rel).read_text(encoding="utf-8", errors="replace")
            named.update(HOUSED.findall(text))
            for match in PATH_TOKEN.finditer(text):
                named.update(seg for seg in match.group(1).removeprefix("./").split("/") if seg)
    directories = {p.split("/")[0] for p in tracked_files() if "/" in p}
    files = {p for p in tracked_files() if "/" not in p} - {"AGENTS.md", "README.md", "STATE.md", "LICENSE"}
    problems.extend(
        f"{d}/: exists in the tree but has no room in docs/ARCHITECTURE.md or the baseline; draw it or fold it"
        for d in sorted(directories) if d not in named
    )
    problems.extend(
        f"{f}: sits at the root but neither the map nor the baseline names it; give it a room or remove it"
        for f in sorted(files) if f not in named
    )


WORKING_TREE_DIRS = (".worktrees/", ".claude/worktrees/")


def check_ignored_working_trees(problems: list[str], root: Path) -> None:
    """The ignore file names every directory a second working tree may occupy."""
    ignore = root / ".gitignore"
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


def check_action_pins(problems: list[str], root: Path) -> None:
    """Every action a workflow uses from another repository is pinned to a commit, with its version named beside it; an arrow's audit holds its own."""
    if root != ROOT:
        return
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


def check_record_immutability(problems: list[str], root: Path) -> None:
    """A record changes only on its Status line or at a link target that resolves, in the working tree and in every commit since this scope arrived.

    The rule binds from the commit that brought its current scope sentence into the tree, found
    in git's own history, so an adopting project is held from its adoption forward, never
    re-litigates a past it did not write under the rule, and is never caught by a widened scope
    reaching behind its own arrival. A shallow clone cannot show that history, so it fails rather
    than quietly checking less.
    """
    if root != ROOT:
        return
    if git("rev-parse", "--is-shallow-repository") == "true":
        problems.append("the clone is shallow, so record history cannot be checked; fetch the full history")
        return
    for where, diff in record_diffs():
        flag_illegal_edits(problems, where, diff)


def record_diffs() -> list[tuple[str, str]]:
    """The diff of docs/ in the working tree and in every commit since the immutability scope arrived.

    Every subfolder of docs/ except the arrow manifests is a record folder, so the diff is
    read over docs/ and only files below such a folder count; living documents change freely.
    """
    arrivals = git("log", "--reverse", "--format=%H", "-S", IMMUTABILITY_SCOPE, "--", "scripts/audit_inquiry.py").split()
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
    """The record a diff header names, or nothing for a flat living document at the top of docs/ or for an arrow manifest, which is living too."""
    path = header[6:]
    below = path.split("docs/", 1)[1] if "docs/" in path else ""
    return path if "/" in below and not below.startswith("arrows/") else ""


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
        return (Path(git("rev-parse", "--show-toplevel")) / path).exists()
    return bool(git("ls-tree", "--full-tree", where, "--", path))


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


def check_figures(problems: list[str], root: Path) -> None:
    """Two claims quoting the same figure at the same pin quote the same value.

    A figure is a `figure <name>: <value>` line in a claim, and it is held against every pin
    the claim names, so a record that cites one run and quotes another's number, or two records
    that disagree about one run, fails here instead of waiting for a reader to notice.
    """
    seen: dict[tuple[str, str], tuple[str, str]] = {}
    for path in sorted((root / "docs/claims").glob("*.md")) if (root / "docs/claims").exists() else []:
        text = path.read_text(encoding="utf-8", errors="replace")
        pins = [pin for _, pin in PIN.findall(text)]
        for name, value in FIGURE.findall(text):
            for pin in pins:
                key = (pin, name)
                if key in seen and seen[key][0] != value:
                    problems.append(
                        f"docs/claims/{path.name}: figure {name} at pin {pin[:12]} is {value}, but "
                        f"{seen[key][1]} quotes {seen[key][0]}; two records quote different values for one run"
                    )
                seen.setdefault(key, (value, path.name))


def section_body(text: str, heading: str) -> str:
    """The text of one section of a record, empty when the section is absent."""
    if heading not in text:
        return ""
    return text.split(heading, 1)[1].split("\n## ", 1)[0]


def check_reviews(problems: list[str], root: Path) -> None:
    """Every pass added from the chain rule's arrival names its type and its chain, and carries what its blocks owe; a pass of any age names artifacts the tree holds.

    Whether the type was well chosen or the reading was good stays with review. A pass that landed
    before the rule keeps the shape it was written in and is held to nothing new, because a record
    is not edited and no new pass takes that shape.
    """
    folder = root / "docs/reviews"
    if not folder.exists():
        return
    arrival = first_commit(CHAIN_SCOPE, "scripts/audit_inquiry.py")
    added = added_commits("docs/reviews")
    asked = asked_questions(root)
    for path in sorted(folder.glob("*.md")):
        rel = f"docs/reviews/{path.name}"
        text = path.read_text(encoding="utf-8", errors="replace")
        for recorded in RECORDED.findall(section_body(text, "## Boundary")):
            check_recorded(problems, rel, recorded, root)
        if bound_from_arrival(added.get(rel), arrival):
            check_review(problems, rel, path, text, asked)


def check_review(problems: list[str], rel: str, path: Path, text: str, asked: list[int]) -> None:
    """One pass in the shape its chain gives it: its date, its sections, its chain, the core of its type, its slice, and the lines its blocks owe."""
    if not any(line.startswith("Date: ") for line in text.split("\n")):
        problems.append(f"{rel}: no Date line")
    for heading in REVIEW_SECTIONS:
        if heading not in text:
            problems.append(f"{rel}: section {heading!r} missing")
    chain = chain_of(text)
    check_review_chain(problems, rel, chain)
    check_review_core(problems, rel, text, chain)
    slice_text = section_body(text, "## Slice")
    check_review_question(problems, rel, slice_text, asked)
    check_review_slice(problems, rel, path, slice_text, True)
    check_review_extension(problems, rel, path, slice_text)
    check_review_lines(problems, rel, path, text, chain)


def chain_of(text: str) -> list[tuple[str, str, str]]:
    """Each line of a pass's chain as its block, its state and the rest of the line, the state empty where the line gives none."""
    chain: list[tuple[str, str, str]] = []
    for name, tail in CHAIN_LINE.findall(section_body(text, "## Chain")):
        state = next((word for word, opening in STATES if tail.startswith(opening)), "")
        chain.append((name, state, tail))
    return chain


def did(chain: list[tuple[str, str, str]], block: str) -> bool:
    """Whether a block ran or was handed to the owner, which is what a type's core asks of it."""
    return any(name == block and state in DONE for name, state, _ in chain)


def ran_whole(chain: list[tuple[str, str, str]], block: str) -> bool:
    """Whether a block ran to its end, by the owner or the agent or handed over and returned, with no line of it skipped or still pending."""
    states = [state for name, state, _ in chain if name == block]
    return bool(states) and all(state in FINISHED for state in states)


def check_review_chain(problems: list[str], rel: str, chain: list[tuple[str, str, str]]) -> None:
    """Every line of the chain names a block the rulebook has and a state, a skip gives its reason, and Scope, Checks and Fold ran."""
    for name, state, tail in chain:
        if name not in BLOCKS:
            problems.append(f"{rel}: the chain names {name}, which is no block of the rulebook; the blocks are {', '.join(BLOCKS)}")
        elif not state:
            problems.append(f"{rel}: block {name} says no state; a line of the chain reads {STATE_WORDS}")
        elif state == "skipped" and len(tail.removeprefix(SKIPPED).strip(" ,.")) < 3:
            problems.append(f"{rel}: block {name} is skipped without a reason; a skip costs one written line")
    for name in EVERY_CHAIN:
        if not did(chain, name):
            problems.append(f"{rel}: block {name} did not run; Scope, Checks and Fold run in every chain")
    check_review_retraction(problems, rel, chain)


def satisfied(chain: list[tuple[str, str, str]], core: tuple[tuple[str, ...], ...]) -> bool:
    """Whether a chain ran a core, one block of every group."""
    return all(any(did(chain, block) for block in group) for group in core)


def check_review_core(problems: list[str], rel: str, text: str, chain: list[tuple[str, str, str]]) -> None:
    """The pass names a type the rulebook lists and its chain ran that type's core, or the types whose core it did run are named."""
    named = PATH_LINE.search(text)
    kind = named.group(1) if named else ""
    if kind not in CORES:
        problems.append(f"{rel}: names no type the rulebook lists; a pass says Path: and one of {', '.join(CORES)}")
        return
    if not satisfied(chain, CORES[kind]):
        lacking = [" or ".join(group) for group in CORES[kind] if not any(did(chain, block) for block in group)]
        fits = [name for name, core in CORES.items() if satisfied(chain, core)]
        problems.append(
            f"{rel}: is named a {kind} and its chain did not run {', '.join(lacking)}, which that type cannot go without;"
            f" the chain as it ran is one of {', '.join(fits)}"
        )
    check_review_family(problems, rel, text, chain, kind)


def check_review_family(problems: list[str], rel: str, text: str, chain: list[tuple[str, str, str]], kind: str) -> None:
    """A pass of the systematic family writes a line for every block of the systematic core, and a mapping study or a multivocal review writes Found as a table."""
    if kind in FAMILY:
        listed = {name for name, _, _ in chain}
        problems.extend(
            f"{rel}: a {kind} writes a line for every block of the systematic review's core, run or skipped with its reason, and {block} has none"
            for (block,) in SYSTEMATIC_CORE if block not in listed
        )
    if kind in TABLED and not FACET_ROW.search(section_body(text, "## Found")):
        problems.append(f"{rel}: a {kind} writes Found as a table, the key, its depth and the facets it classified by")


def check_review_lines(problems: list[str], rel: str, path: Path, text: str, chain: list[tuple[str, str, str]]) -> None:
    """Each block that ran left the line it owes, in the Boundary, in Found or in Differences."""
    boundary = section_body(text, "## Boundary")
    found = section_body(text, "## Found")
    check_review_margin(problems, rel, boundary)
    check_review_depths(problems, rel, found)
    if did(chain, "Read") and not depth_marks(found):
        problems.append(f"{rel}: Read ran and Found names no work; a pass enters what it read, each key with its depth")
    if did(chain, "Reviews"):
        check_review_nearest(problems, rel, boundary)
    if did(chain, "Seeds"):
        check_review_seeds(problems, rel, boundary, found, did(chain, "String search"))
    if did(chain, "Citations"):
        check_review_rounds(problems, rel, boundary)
    check_review_queries(problems, rel, boundary, did(chain, "Quick search"))
    if did(chain, "Grey scan") and not GREY_STOP.search(boundary):
        problems.append(f"{rel}: the grey scan ran and the Boundary carries no line Grey stop: with the stopping rule it ran under")
    check_review_counts(problems, rel, path, boundary, found, chain)
    check_review_completeness(problems, rel, boundary, chain)
    check_review_handoffs(problems, rel, path, found, chain)
    check_review_differences(problems, rel, text, found, chain)


def check_review_margin(problems: list[str], rel: str, boundary_text: str) -> None:
    """A line a block owes stands alone and opens at the margin, so one written as an item of a list is named as that and not as a line the pass lacks."""
    problems.extend(
        f"{rel}: the Boundary writes its {word} line as an item of a list; a line a block owes stands alone and opens at the margin"
        for word in dict.fromkeys(LISTED_LINE.findall(boundary_text))
    )


def check_review_rounds(problems: list[str], rel: str, boundary_text: str) -> None:
    """The citations block counts each round on its own line, numbered from one, none entering more than it found and none following a round that entered nothing."""
    written = [line for line in boundary_text.split("\n") if line.startswith("Round ")]
    rounds = [ROUND.match(line) for line in written]
    if not written or None in rounds:
        problems.append(f"{rel}: the citations ran and the Boundary counts each round on a line Round N: from N, candidates N, new N")
        return
    counts = [tuple(int(n) for n in found.groups()) for found in rounds if found is not None]
    for index, (number, _, candidates, new) in enumerate(counts):
        if number != index + 1:
            problems.append(f"{rel}: the rounds are numbered from one in the order they ran, and round {number} stands where round {index + 1} belongs")
        if new > candidates:
            problems.append(f"{rel}: round {number} entered {new} of {candidates} candidates; a round enters no more than it found")
        if new == 0 and index + 1 < len(counts):
            problems.append(f"{rel}: round {number} entered nothing and another round follows it; a round that enters nothing is the last")


def check_review_queries(problems: list[str], rel: str, boundary_text: str, owed: bool) -> None:
    """A quick search writes each query on its own line, and every query a Boundary writes, whichever block ran it, is as typed, with where it ran, the day, and how many results were read."""
    written = [line for line in boundary_text.split("\n") if line.startswith("Query:")]
    if owed and not written:
        problems.append(f"{rel}: the quick search ran and the Boundary writes each query on a line Query: <as typed> in <where> on YYYY-MM-DD, top N read")
    if not all(QUERY.match(line) for line in written):
        problems.append(f"{rel}: the Boundary writes a query off its form; each query stands on a line Query: <as typed> in <where> on YYYY-MM-DD, top N read")


def check_review_counts(problems: list[str], rel: str, path: Path, boundary_text: str, found_text: str, chain: list[tuple[str, str, str]]) -> None:
    """A string search counts its funnel, a screen links its log, and a funnel stands only where both ran."""
    searched, screened = did(chain, "String search"), did(chain, "Screen")
    if FLOW.search(boundary_text) and not (searched and screened):
        problems.append(f"{rel}: counts a funnel, and {UNCOUNTED}; this chain ran no such pair")
    if searched:
        check_review_flow(problems, rel, boundary_text, found_text)
    if screened:
        check_review_screening(problems, rel, path, boundary_text)


def check_review_completeness(problems: list[str], rel: str, boundary_text: str, chain: list[tuple[str, str, str]]) -> None:
    """The completeness check leaves its line, and exhausted stands only on a chain that ran the systematic core whole with a last round that entered nothing."""
    completeness = COMPLETENESS.search(boundary_text)
    if did(chain, "Completeness check") and completeness is None:
        problems.append(f"{rel}: the completeness check ran and the Boundary ends with no line Completeness: exhausted or Completeness: judgment")
    if completeness is None or completeness.group(1) != "exhausted":
        return
    whole = all(ran_whole(chain, block) for (block,) in SYSTEMATIC_CORE)
    rounds = ROUND.findall(boundary_text)
    if not whole or not rounds or rounds[-1][3] != "0":
        problems.append(
            f"{rel}: a boundary is exhausted only where the chain ran the systematic review's core whole, none of it skipped or pending,"
            " and its last round of citations entered nothing; otherwise the pass claims judgment"
        )


def check_review_handoffs(problems: list[str], rel: str, path: Path, found_text: str, chain: list[tuple[str, str, str]]) -> None:
    """A fetch still pending names the keys that are out, none of which Found marks full, and a second reader that ran links a log the screening folder holds."""
    depths = dict(depth_marks(found_text))
    for name, state, tail in chain:
        if name == "Fetch" and state == "pending":
            check_review_pending(problems, rel, CITE_KEY.findall(prose_only(tail)), depths)
        if name == "Second reader" and state in FINISHED:
            logs = [target for target in LINK.findall(tail) if (path.parent / target.split("#", 1)[0]).resolve().parent.name == "screening"]
            if not any((path.parent / target.split("#", 1)[0]).exists() for target in logs):
                problems.append(f"{rel}: the second reader ran and its line links no log the screening folder holds; a second look's decisions are a log of their own")


def check_review_pending(problems: list[str], rel: str, keys: list[str], depths: dict[str, str]) -> None:
    """The keys a pending fetch names are works the pass entered and did not read in full."""
    if not keys:
        problems.append(f"{rel}: a fetch is pending and its line names no key; a work handed to the owner is named by its key")
    for key in keys:
        if depths.get(key, "full") == "full":
            problems.append(f"{rel}: the fetch of [{key}] is pending, and Found does not hold it below full depth; a work still out was not read whole")


def check_review_differences(problems: list[str], rel: str, text: str, found_text: str, chain: list[tuple[str, str, str]]) -> None:
    """A novelty hunt leaves its Differences, each line on a work Found names, read in full or marked pending."""
    if not did(chain, "Novelty hunt"):
        return
    if "## Differences" not in text:
        problems.append(f"{rel}: the novelty hunt ran and the record has no section '## Differences'; a hunt leaves one difference line for each neighbor")
        return
    depths = dict(depth_marks(found_text))
    for key, tail in DIFFERENCE.findall(section_body(text, "## Differences")):
        if key not in depths:
            problems.append(f"{rel}: the difference line of [{key}] names a work Found does not; a neighbor is a work the pass entered")
        elif depths[key] != "full" and "pending" not in tail:
            problems.append(f"{rel}: the difference line of [{key}] rests on a work read at {depths[key]} depth; read the neighbor in full, or say on its line that the full text is pending")


def menu_cores(text: str) -> dict[str, frozenset[frozenset[str]]]:
    """Each type the guide's table lists with its core, a set of groups, each group the blocks any one of which serves."""
    menu: dict[str, frozenset[frozenset[str]]] = {}
    for name, cell in MENU_ROW.findall(section_body(text, "## The types")):
        groups = [] if cell.strip() == "None" else cell.split(", ")
        menu[name.lower()] = frozenset(frozenset(block.strip() for block in group.split(" or ")) for group in groups)
    return menu


def check_path_menu(problems: list[str], root: Path) -> None:
    """The table of types in the guide of a pass and this audit's own table name the same types and the same cores, so the menu a person reads is the one a record is held to."""
    guide = root / "docs/PASSES.md"
    if not guide.exists():
        return
    menu = menu_cores(guide.read_text(encoding="utf-8", errors="replace"))
    own = {name: frozenset(frozenset(group) for group in core) for name, core in CORES.items()}
    for name in sorted(set(menu) | set(own)):
        if name not in own:
            problems.append(f"docs/PASSES.md: the table of types lists {name}, a type this audit does not know")
        elif name not in menu:
            problems.append(f"docs/PASSES.md: the table of types does not list {name}, a type this audit holds a record to")
        elif menu[name] != own[name]:
            problems.append(f"docs/PASSES.md: the table gives the {name} another core than this audit holds it to, {core_words(own[name])}")


def core_words(core: frozenset[frozenset[str]]) -> str:
    """A core in words, its groups in name order."""
    return ", ".join(sorted(" or ".join(sorted(group)) for group in core)) or "none"


def check_review_question(problems: list[str], rel: str, slice_text: str, asked: list[int]) -> None:
    """The Slice names the question the pass served by number, and the questions file asks it."""
    named = [int(n) for n in QUESTION_NUMBER.findall(slice_text)]
    if not named:
        problems.append(f"{rel}: the Slice names no question by number; a pass serves one question's slice, written as question N")
    problems.extend(f"{rel}: serves question {n}, which {QUESTIONS_FILE} does not ask" for n in named if n not in asked)


def check_review_screening(problems: list[str], rel: str, path: Path, boundary_text: str) -> None:
    """The screen links the pass's screening log, a record under docs/screening/ whose abstract-stage rows passed are the funnel's screened count."""
    screening = SCREENING.search(boundary_text)
    if screening is None:
        problems.append(f"{rel}: the screen ran and the Boundary carries no line Screening: [the log](../screening/YYYY-MM-DD-title.md)")
        return
    target = (path.parent / screening.group(1).split("#", 1)[0]).resolve()
    if not target.exists():
        problems.append(f"{rel}: names a screening log {screening.group(1)}, which does not exist")
        return
    if target.parent.name != "screening":
        problems.append(f"{rel}: the screening log {screening.group(1)} lives outside docs/screening/, the one folder that holds one")
    flow = FLOW.search(boundary_text)
    rows = LOG_ROW.findall(target.read_text(encoding="utf-8", errors="replace"))
    passed = sum(1 for stage, _, _, decision, _ in rows if stage == "abstract" and decision in ("included", "unsure"))
    if flow is not None and rows and passed != int(flow.group(2)):
        problems.append(f"{rel}: the funnel says screened {flow.group(2)} but the log passes {passed} record(s) at the abstract stage")


def check_screening_logs(problems: list[str], root: Path) -> None:
    """Every screening log added from the rule's arrival opens its table with the header, names a reason for every exclusion, and leaves a record unsure at the abstract stage alone; whether a decision was right stays with review."""
    folder = root / "docs/screening"
    if not folder.exists():
        return
    arrival = first_commit(SCREENING_SCOPE, "scripts/audit_inquiry.py")
    added = added_commits("docs/screening")
    for path in sorted(folder.glob("*.md")):
        rel = f"docs/screening/{path.name}"
        if not bound_from_arrival(added.get(rel), arrival):
            continue
        log = path.read_text(encoding="utf-8", errors="replace")
        if LOG_HEADER not in log:
            problems.append(f"{rel}: a screening log opens its table with {LOG_HEADER}")
        rows = LOG_ROW.findall(log)
        if any(decision == "excluded" and not reason.strip() for _, _, _, decision, reason in rows):
            problems.append(f"{rel}: excludes a record without a reason; each exclusion names a criterion's label or a standard reason")
        if any(stage == "full" and decision == "unsure" for stage, _, _, decision, _ in rows):
            problems.append(f"{rel}: leaves a record unsure at the full-text stage; unsure is allowed at the abstract stage alone")


def check_review_nearest(problems: list[str], rel: str, boundary_text: str) -> None:
    """The Boundary names the nearest review by key with what the pass adds, or says none found."""
    if NEAREST.search(boundary_text) is None:
        problems.append(
            f"{rel}: the Boundary carries a line Nearest review: [key] with what this pass adds, or Nearest review: none found,"
            " because a pass that repeats a standing review is a pass nobody needed"
        )


def check_review_retraction(problems: list[str], rel: str, chain: list[tuple[str, str, str]]) -> None:
    """The Checks line answers for retraction, none retracted or the key the publisher withdrew."""
    for name, state, tail in chain:
        if name == "Checks" and state in FINISHED and "retract" not in tail:
            problems.append(
                f"{rel}: the Checks line answers for retraction, none retracted or the key and the day its publisher withdrew it,"
                " because a retracted work under a claim is the one failure the standing advisory cannot see until the entry says so"
            )


def check_review_flow(problems: list[str], rel: str, boundary_text: str, found_text: str) -> None:
    """The Boundary counts the funnel in one line whose numbers never rise, entered being the keys Found names and read in full those it marks full."""
    flow = FLOW.search(boundary_text)
    if flow is None:
        problems.append(f"{rel}: the Boundary carries a line Flow: retrieved N, screened N, entered N, read in full N before its Completeness line")
        return
    retrieved, screened, entered, full = (int(n) for n in flow.groups())
    if not retrieved >= screened >= entered >= full:
        problems.append(f"{rel}: the funnel never rises, retrieved {retrieved}, screened {screened}, entered {entered}, read in full {full}")
    named = len(dict.fromkeys(CITE_KEY.findall(prose_only(found_text))))
    marked_full = sum(1 for _, depth in depth_marks(found_text) if depth == "full")
    if entered != named:
        problems.append(f"{rel}: the funnel says entered {entered} but Found names {named} key(s)")
    if full != marked_full:
        problems.append(f"{rel}: the funnel says read in full {full} but Found marks {marked_full} key(s) full")


def check_review_seeds(problems: list[str], rel: str, boundary_text: str, found_text: str, tested: bool) -> None:
    """The seeds block names the works known before the search, the count against the keys, each a key Found names unless marked mis-chosen, and where a string search ran, fixed, indexed and found never rising."""
    seeds = (SEEDS_TESTED if tested else SEEDS_NAMED).search(boundary_text)
    if seeds is None:
        form = "Seeds: N fixed, N indexed, N found" if tested else "Seeds: N named"
        problems.append(f"{rel}: the seeds were named and the Boundary carries no line {form}, followed by the seeds' keys")
        return
    *counted, trail = seeds.groups()
    counts = [int(n) for n in counted]
    if counts != sorted(counts, reverse=True):
        problems.append(f"{rel}: the seeds never rise, fixed {counts[0]}, indexed {counts[1]}, found {counts[2]}")
    keys = list(dict.fromkeys(CITE_KEY.findall(trail)))
    if len(keys) != counts[0]:
        problems.append(f"{rel}: the seeds line says {counts[0]} {'fixed' if tested else 'named'} but names {len(keys)} key(s)")
    named = set(CITE_KEY.findall(prose_only(found_text)))
    mischosen = set(MISCHOSEN.findall(trail))
    for key in keys:
        if (key in named) == (key in mischosen):
            which = (
                "is marked mis-chosen and still among the keys Found names; a work that failed the criteria is not entered"
                if key in named
                else "is not among the keys Found names; a seed is a relevant work and the pass enters it, or marks it (mis-chosen) where it failed the criteria in full"
            )
            problems.append(f"{rel}: seed [{key}] {which}")


def depth_marks(found_text: str) -> list[tuple[str, str]]:
    """Every key and depth the Found section marks, on a list line or in the first two cells of a table row."""
    return [*DEPTH_LINE.findall(found_text), *DEPTH_ROW.findall(found_text)]


def check_review_depths(problems: list[str], rel: str, found_text: str) -> None:
    """Every key the Found section names stands on a list line or a table row followed by the depth it was read at."""
    marked = {key for key, _ in depth_marks(found_text)}
    for key in dict.fromkeys(CITE_KEY.findall(prose_only(found_text))):
        if key not in marked:
            problems.append(f"{rel}: Found names [{key}] without its depth; each key stands on its own line as - [{key}] full, abstract or secondary, or in a table row as | [{key}] | full | with the facets after")


def extended_passes(rel: str, slice_text: str) -> list[str]:
    """The review records a Slice links, each a pass it extends; a document of any other kind linked there is context and names no pass."""
    home = posixpath.dirname(rel)
    linked = [t for t in LINK.findall(slice_text) if t.endswith(".md")]
    return [t for t in linked if posixpath.dirname(posixpath.normpath(posixpath.join(home, t))) == home]


def check_review_slice(problems: list[str], rel: str, path: Path, slice_text: str, records_only: bool) -> None:
    """The Slice names the prior pass it extends, and that pass exists, or it says First pass; from the extension rule's arrival on that pass is a review record the Slice links and no other document."""
    if "First pass" in slice_text:
        return
    prior = extended_passes(rel, slice_text) if records_only else [t for t in LINK.findall(slice_text) if t.endswith(".md")]
    if not prior:
        problems.append(f"{rel}: the Slice names the prior pass it extends or says First pass")
    problems.extend(
        f"{rel}: extends {target}, which does not exist"
        for target in prior if not (path.parent / target.split("#", 1)[0]).exists()
    )


def check_review_extension(problems: list[str], rel: str, path: Path, slice_text: str) -> None:
    """An extending pass names the date it extends from, and that date falls before the day the pass it extends ran, so the two overlap by the index's lag."""
    if "First pass" in slice_text:
        return
    since = SINCE.search(slice_text)
    if since is None:
        problems.append(f"{rel}: the Slice names the date it extends from, as from YYYY-MM-DD, set before the day the prior pass ran by the lag of the index searched")
        return
    start = parse_date(since.group(1))
    if start is None:
        problems.append(f"{rel}: extends from {since.group(1)}, which is not a date")
        return
    for target in extended_passes(rel, slice_text):
        prior = path.parent / target.split("#", 1)[0]
        if not prior.exists():
            continue
        ran = record_date(prior.read_text(encoding="utf-8", errors="replace"))
        if start >= ran:
            problems.append(f"{rel}: extends from {start.isoformat()}, on or after {ran.isoformat()}, the day the prior pass ran; a later pass overlaps the one it extends by the index's lag")


def prose_only(text: str) -> str:
    """The text with its code spans blanked, because a key in backticks is a mention, not a citation."""
    return CODE_SPAN.sub(" ", text)


def bibliography_entries(text: str) -> list[tuple[str, str]]:
    """Each entry's key and its text joined on one line, an entry running from its bullet through its indented continuation lines."""
    entries: list[tuple[str, str]] = []
    key, lines = "", [""]
    for line in text.split("\n"):
        match = BIB_ENTRY.match(line)
        if match:
            if key:
                entries.append((key, " ".join(lines)))
            key, lines = match.group(1), [line]
        elif key and line.startswith("  "):
            lines.append(line.strip())
        elif key:
            entries.append((key, " ".join(lines)))
            key = ""
    if key:
        entries.append((key, " ".join(lines)))
    return entries


def parse_date(raw: str) -> date | None:
    """The date a string names, or None where it names no real day."""
    try:
        return date.fromisoformat(raw)
    except ValueError:
        return None


def standings(root: Path) -> tuple[dict[str, tuple[str, date | None]], str | None]:
    """Each key's standing with, for a preprint, the day it was checked, and the floor the file declares, or None."""
    bib = root / "docs/BIBLIOGRAPHY.md"
    if not bib.exists():
        return {}, None
    text = bib.read_text(encoding="utf-8", errors="replace")
    found: dict[str, tuple[str, date | None]] = {}
    for key, entry in bibliography_entries(text):
        match = STANDING.search(entry)
        if match is None:
            continue
        if match.group(3):
            found[key] = ("retracted", parse_date(match.group(3)))
        elif match.group(2):
            found[key] = ("preprint", parse_date(match.group(2)))
        else:
            found[key] = (match.group(1), None)
    floor = FLOOR_LINE.search(text)
    return found, (floor.group(1) if floor else None)


def check_bibliography(problems: list[str], root: Path) -> None:
    """Every entry closes with its source's standing, and the floor line, where one stands, names a legal standing."""
    bib = root / "docs/BIBLIOGRAPHY.md"
    if not bib.exists():
        return
    text = bib.read_text(encoding="utf-8", errors="replace")
    for number, line in enumerate(text.split("\n"), 1):
        if line.startswith("- ") and not BIB_ENTRY.match(line):
            problems.append(
                f"docs/BIBLIOGRAPHY.md:{number}: a bullet at the margin that is no entry, so no check reads it; an entry opens with its"
                " key in bold and a colon, the key an author's name closed by a year or a standard's designation with its year suffixed"
            )
    for key, entry in bibliography_entries(text):
        match = STANDING.search(entry)
        if match is None:
            problems.append(
                f"docs/BIBLIOGRAPHY.md: [{key}] closes with no standing; an entry ends with Source: reviewed.,"
                " Source: preprint, checked YYYY-MM-DD., Source: grey, first tier. (second, third), or Source: retracted, noticed YYYY-MM-DD."
            )
        elif (match.group(2) or match.group(3)) and parse_date(match.group(2) or match.group(3)) is None:
            problems.append(f"docs/BIBLIOGRAPHY.md: [{key}] names a day that is not a date")
    for floor in FLOOR_LINE.findall(text):
        if floor not in LEGAL_FLOORS:
            problems.append(f"docs/BIBLIOGRAPHY.md: the evidence floor {floor!r} is not one of {', '.join(LEGAL_FLOORS)}")


def advise_unchecked_preprints(advice: list[str], root: Path) -> None:
    """A preprint not checked for a published version within the horizon is advised until its date moves."""
    found, _ = standings(root)
    today = datetime.now(UTC).date()
    for key, (_, checked) in found.items():
        if checked is not None and (today - checked).days > HORIZON_DAYS:
            advice.append(
                f"docs/BIBLIOGRAPHY.md: [{key}] is a preprint last checked for a published version on {checked},"
                f" past the {HORIZON_DAYS}-day horizon; look again, then re-date the check or cite the published version"
            )


def advise_standing(advice: list[str], root: Path) -> None:
    """A Supported claim whose Evidence cites a work standing below the declared floor, or a work retracted since it was entered, is advised until its Threats cite the key."""
    found, floor = standings(root)
    if floor is None or floor not in LEGAL_FLOORS:
        floor = None
    if not (root / "docs/claims").exists():
        return
    for path in sorted((root / "docs/claims").glob("*.md")):
        text = path.read_text(encoding="utf-8", errors="replace")
        if "Status: Supported" not in text.split("\n"):
            continue
        threats = set(CITE_KEY.findall(prose_only(section_body(text, "## Threats"))))
        for key in dict.fromkeys(CITE_KEY.findall(prose_only(section_body(text, "## Evidence")))):
            standing = found.get(key, ("reviewed", None))[0]
            if key in threats:
                continue
            if standing == "retracted":
                advice.append(
                    f"docs/claims/{path.name}: Evidence cites [{key}], retracted since it was entered;"
                    " supersede the claim or name the retraction among its threats"
                )
            elif floor and STANDING_RANK[standing] < STANDING_RANK[floor]:
                advice.append(
                    f"docs/claims/{path.name}: Evidence cites [{key}], standing {standing}, below the floor {floor};"
                    " pair it with a source at the floor or name the standing among the claim's threats"
                )


def check_citations(problems: list[str], root: Path) -> None:
    """Every cited key resolves in the bibliography; a key inside backticks is a mention and is not read."""
    bib = root / "docs/BIBLIOGRAPHY.md"
    keys = set()
    if bib.exists():
        for line in bib.read_text(encoding="utf-8", errors="replace").split("\n"):
            entry = BIB_ENTRY.match(line)
            if entry:
                keys.add(entry.group(1))
    for path in citing_documents(root):
        for cited in CITE_KEY.findall(prose_only(path.read_text(encoding="utf-8", errors="replace"))):
            if cited not in keys:
                problems.append(f"{path.relative_to(root)}: cited key [{cited}] not in the bibliography")


def citing_documents(root: Path) -> list[Path]:
    """Every document whose prose may cite a key and stands in the tree: the living documents, the claims, the decisions and the review records."""
    sources = [*(root / rel for rel in living_documents(root)),
               *sorted((root / "docs/claims").glob("*.md")),
               *sorted((root / "docs/decisions").glob("*.md")),
               *(sorted((root / "docs/reviews").glob("*.md")) if (root / "docs/reviews").exists() else [])]
    return [path for path in sources if path.exists()]


def check_key_form(problems: list[str], root: Path) -> None:
    """Bracketed text shaped like a key and outside the form is named where it stands, in a living document always and in a record from the rule's arrival; a key in backticks is a mention, and a bracket that opens a link is a link."""
    arrival = first_commit(KEY_FORM_SCOPE, "scripts/audit_inquiry.py") if root == ROOT else None
    added = added_commits("docs") if root == ROOT else {}
    for path in citing_documents(root):
        rel = path.relative_to(root).as_posix()
        if is_record(rel) and not bound_from_arrival(added.get(rel), arrival):
            continue
        for shaped in dict.fromkeys(KEY_SHAPED.findall(prose_only(path.read_text(encoding="utf-8", errors="replace")))):
            if not re.fullmatch(KEY_FORM, shaped):
                problems.append(
                    f"{rel}: [{shaped}] reads as a key and is outside the form, so no check resolves it; write the key the"
                    " bibliography holds, an author's name closed by a year or a standard's designation with its year suffixed,"
                    " or put a mention in backticks"
                )


def record_date(text: str) -> date:
    """The Date line of a record, or the earliest date where the line is missing or malformed, which the shape check reports on its own."""
    for line in text.split("\n"):
        if line.startswith("Date: "):
            try:
                return date.fromisoformat(line[6:].strip())
            except ValueError:
                break
    return date.min


# The three depths, shallowest first; a later pass that lists a work less deeply than an earlier one read it does not lower it.
DEPTH_RANK = {"secondary": 0, "abstract": 1, "full": 2}


def deepest_depths(root: Path) -> dict[str, tuple[str, str]]:
    """Each key's deepest depth across the passes, with the latest pass that read it that deep, the latest by Date line and then by filename."""
    deepest: dict[str, tuple[int, date, str, str]] = {}
    for path in sorted((root / "docs/reviews").glob("*.md")):
        text = path.read_text(encoding="utf-8", errors="replace")
        when = record_date(text)
        for key, depth in depth_marks(section_body(text, "## Found")):
            if key not in deepest or deepest[key][:2] <= (DEPTH_RANK[depth], when):
                deepest[key] = (DEPTH_RANK[depth], when, depth, f"docs/reviews/{path.name}")
    return {key: (depth, where) for key, (_, _, depth, where) in deepest.items()}


def advise_shallow_reads(advice: list[str], root: Path) -> None:
    """A Supported claim whose Evidence cites a work no pass has read in full is advised, until a later pass reads it whole or the claim's Threats cite the key.

    A key no pass names has no depth and is passed over, because the missing pass is the
    pass-discipline item's finding and not this rule's.
    """
    if not (root / "docs/reviews").exists() or not (root / "docs/claims").exists():
        return
    depths = deepest_depths(root)
    for path in sorted((root / "docs/claims").glob("*.md")):
        text = path.read_text(encoding="utf-8", errors="replace")
        if "Status: Supported" not in text.split("\n"):
            continue
        threats = set(CITE_KEY.findall(prose_only(section_body(text, "## Threats"))))
        for key in dict.fromkeys(CITE_KEY.findall(prose_only(section_body(text, "## Evidence")))):
            depth, where = depths.get(key, ("full", ""))
            if depth != "full" and key not in threats:
                advice.append(
                    f"docs/claims/{path.name}: Evidence cites [{key}], read at {depth} depth in {where};"
                    " read it in full and extend the pass, or name the depth among the claim's threats"
                )


def custom_chains(folder: Path) -> dict[frozenset[str], list[str]]:
    """The blocks each custom pass ran or handed over, whatever their order, with the passes that ran exactly those."""
    ran: dict[frozenset[str], list[str]] = {}
    for path in sorted(folder.glob("*.md")):
        text = path.read_text(encoding="utf-8", errors="replace")
        named = PATH_LINE.search(text)
        if named is not None and named.group(1) == "custom":
            blocks = frozenset(name for name, state, _ in chain_of(text) if state in DONE)
            ran.setdefault(blocks, []).append(f"docs/reviews/{path.name}")
    return ran


def repeated_custom_chains(folder: Path, unlanded: set[str]) -> list[str]:
    """One piece of advice for each custom pass among the unlanded whose blocks another custom pass ran."""
    found: list[str] = []
    for blocks, passes in custom_chains(folder).items():
        for rel in passes:
            others = [other for other in passes if other != rel]
            if others and rel in unlanded:
                found.append(
                    f"{rel}: runs the custom chain {', '.join(block for block in BLOCKS if block in blocks)}, which {' and '.join(others)} ran as well;"
                    " a custom chain that keeps being needed is a type the rulebook lacks, which a project reports upstream"
                    " as docs/REPORTING.md provides and the template adds"
                )
    return found


def advise_custom_chains(advice: list[str], root: Path) -> None:
    """A custom pass main does not hold yet that runs the blocks another custom pass ran is advised, and never gated.

    Whether two passes served one purpose is the writer's verdict, so the audit names the repeat
    while the change that brings the pass can still answer it, and falls silent once the pass
    has landed, because a record is not edited.
    """
    if root == ROOT:
        advice.extend(repeated_custom_chains(root / "docs/reviews", set(unlanded_records())))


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


def check_arrow_workflows(problems: list[str]) -> None:
    """Every arrow the repository tracks is named by a workflow of the repository, since an arrow's own workflow runs nowhere."""
    arrows = sorted({"/".join(path.split("/")[:2]) for path in tracked_files() if path.startswith("arrows/") and path.count("/") >= 2})
    problems.extend(f"{arrow}/: {UNNAMED}, so the gate of the project kept in it runs nowhere; add steps to a workflow at the repository's root that run its guide's commands in this folder" for arrow in unnamed_folders(arrows))


def check_arrows(problems: list[str], root: Path) -> None:
    """Every arrow has a manifest, every manifest an arrow, and every manifest names its style and the question it serves."""
    arrows = {p.name for p in (root / "arrows").iterdir() if p.is_dir()} if (root / "arrows").exists() else set()
    manifests = {p.stem for p in (root / "docs/arrows").glob("*.md")} if (root / "docs/arrows").exists() else set()
    for name in sorted(arrows - manifests):
        problems.append(f"arrows/{name}: no manifest at docs/arrows/{name}.md")
    for name in sorted(manifests - arrows):
        problems.append(f"docs/arrows/{name}.md: manifest for an arrow that does not exist")
    for name in sorted(manifests):
        check_manifest_style(problems, root, name)
        check_manifest_serves(problems, root, name)
    for name in sorted(arrows & manifests):
        check_manifest_currency(problems, root, name)


def check_manifest_style(problems: list[str], root: Path, name: str) -> None:
    """A manifest's Style line names a style the stale-pin scan has paths for, so the scan watches something in every arrow."""
    style = arrow_style(root, name)
    known = ", ".join(STYLE_EVIDENCE)
    if style is None:
        problems.append(f"docs/arrows/{name}.md: names no style; the Style line links one of {known}, and the stale-pin scan watches that style's code, suites and project files")
    elif style not in STYLE_EVIDENCE:
        problems.append(f"docs/arrows/{name}.md: Style names {style!r}, which the stale-pin scan has no paths for; a manifest names one of {known}")


def check_manifest_serves(problems: list[str], root: Path, name: str) -> None:
    """A manifest's Serves line names the question the arrow serves by number, and the questions file asks it."""
    serves: list[str] = []
    for line in (root / "docs/arrows" / f"{name}.md").read_text(encoding="utf-8", errors="replace").split("\n"):
        if line.startswith("- **Serves**") or (serves and line.startswith("  ")):
            serves.append(line)
        elif serves:
            break
    named = [int(n) for n in QUESTION_NUMBER.findall(" ".join(serves))]
    if not named:
        problems.append(f"docs/arrows/{name}.md: Serves names no question by number; the line says which question the arrow serves, written as question N")
    asked = asked_questions(root)
    problems.extend(f"docs/arrows/{name}.md: serves question {n}, which {QUESTIONS_FILE} does not ask" for n in named if n not in asked)


def check_manifest_currency(problems: list[str], root: Path, name: str) -> None:
    """A manifest names exactly the current claims pinned to its arrow and verifies only those.

    A manifest is living, so the claims it says rest on the arrow are the current ones: every
    claim still standing that pins the arrow is linked, no superseded claim is, and every
    verification it records names a claim that is current here.
    """
    manifest = (root / "docs/arrows" / f"{name}.md").read_text(encoding="utf-8", errors="replace")
    current: set[str] = set()
    for path in sorted((root / "docs/claims").glob("*.md")) if (root / "docs/claims").exists() else []:
        text = path.read_text(encoding="utf-8", errors="replace")
        if not any(arrow == name for arrow, _ in PIN.findall(text)):
            continue
        superseded = any(l.startswith("Status: Superseded by") for l in text.split("\n"))
        linked = path.name in manifest
        if superseded and linked:
            problems.append(f"docs/arrows/{name}.md: still lists {path.name}, which is superseded; a manifest names the current claims")
        if not superseded and not linked:
            problems.append(f"docs/arrows/{name}.md: does not list {path.name}, a current claim pinned to this arrow")
        if not superseded and not any(l.startswith("Status: Stale") for l in text.split("\n")):
            current.add(path.name[:4])
    for number in sorted(verifications(root, name)):
        if number not in current:
            problems.append(f"docs/arrows/{name}.md: verifies {number}, which is not a current claim pinned to this arrow")


# The paths inside an arrow that can change what a run produces, per style: the
# code, the suites, and the project files that select dependencies and warning
# behavior. Documentation and workflow bytes carried inside an arrow execute
# nothing during an experiment, so their movement can move no number and never
# advises. The manifest's Style line says which row an arrow reads.
STYLE_EVIDENCE: dict[str, tuple[str, ...]] = {
    "Keel": ("src", "tests", "pyproject.toml"),
    "ArchetypeCore": ("app", "db", "engines", "main.py", "tests", "requirements.txt", "pyproject.toml"),
    "Helm": ("src", "tests", "index.html", "package.json", "package-lock.json", "vite.config.ts", "tsconfig.json", "tsconfig.app.json", "tsconfig.node.json"),
    "Loft": ("src", "tests", "design", "brief.toml", "measures.toml", "tools.toml", "scripts/design_harness.py", "pyproject.toml"),
}
STYLE_LINE = re.compile(r"^- \*\*Style\*\*: \[([^\]]+)\]", re.MULTILINE)


def arrow_style(root: Path, name: str) -> str | None:
    """The style an arrow's manifest names on its Style line, or None where the line is absent."""
    manifest = root / "docs/arrows" / f"{name}.md"
    if not manifest.exists():
        return None
    match = STYLE_LINE.search(manifest.read_text(encoding="utf-8", errors="replace"))
    return match.group(1).strip() if match else None


def evidence_paths(root: Path, name: str) -> tuple[str, ...]:
    """The paths the stale-pin scan watches in one arrow, its style's row, or nothing where the manifest names no style the scan knows."""
    return STYLE_EVIDENCE.get(arrow_style(root, name) or "", ())


def verifications(root: Path, arrow: str) -> dict[str, str]:
    """The latest verification pin per claim number that the arrow's manifest records."""
    manifest = root / "docs/arrows" / f"{arrow}.md"
    found: dict[str, str] = {}
    if not manifest.exists():
        return found
    for line in manifest.read_text(encoding="utf-8", errors="replace").split("\n"):
        if line.startswith("- **Verified**:"):
            for number, pin in VERIFIED.findall(line):
                found[number] = pin
    return found


def check_pins(problems: list[str], advice: list[str], root: Path) -> None:
    """Pins exist in history; movement past a pin, or past its latest verification, is advice.

    A recorded observation is never advised, because no command's output could have changed;
    what must hold for it is that everything it says it preserved is still in the tree.
    """
    for path in sorted((root / "docs/claims").glob("*.md")):
        rel = f"docs/claims/{path.name}"
        text = path.read_text(encoding="utf-8", errors="replace")
        number = path.name[:4]
        # A claim whose status already says it is not current, Stale or Superseded,
        # leaves the movement advisory nothing to prompt, so only claims still
        # standing as current are advised. The pin must be a real commit either
        # way, because a record's evidence never gets to point at nothing.
        resting = any(
            l.startswith(("Status: Stale", "Status: Superseded by")) for l in text.split("\n")
        )
        recorded = RECORDED.search(text)
        if recorded:
            check_recorded(problems, rel, recorded.group(1), root)
        for arrow, pin in PIN.findall(text):
            if not git("rev-parse", "--verify", f"{pin}^{{commit}}"):
                problems.append(f"{rel}: pin {pin} is not a commit in this history")
                continue
            if resting or recorded:
                continue
            base, basis = movement_base(problems, root, arrow, number, pin)
            spec = [f"arrows/{arrow}/{part}" for part in evidence_paths(root, arrow)]
            if not spec:
                continue
            moved = git("log", "--oneline", f"{base}..HEAD", "--", *spec)
            if moved:
                advice.append(
                    f"{rel}: arrows/{arrow} evidence paths moved past {basis} {base[:12]}"
                    f" ({len(moved.splitlines())} commit(s)); re-verify it in the manifest if the figures"
                    " reproduce, supersede it if they do not, or flip it Stale"
                )


def tree_holds(token: str, root: Path) -> bool:
    """Whether the index holds the path a token names, a file or anything under a directory.

    The index and not the disk is asked, because a file that merely lies on this machine proves
    nothing about the tree another checkout receives; a plant that adds to the index is seen.
    """
    wanted = repo_relative(token)
    if root != ROOT or any(magic in wanted for magic in "*?["):
        done = subprocess.run(["git", "ls-files", "--", wanted], cwd=root, capture_output=True, text=True, encoding="utf-8", errors="replace", check=False)
        return done.returncode == 0 and bool(done.stdout.strip())
    below = wanted.rstrip("/") + "/"
    return any(path == wanted or path.startswith(below) for path in tracked_files())


def recorded_paths(recorded: str, root: Path) -> list[str]:
    """The tokens of a Recorded line that name a path, rooted in something the tree knows or withheld by the ignore file."""
    return [t for t in PATH_TOKEN.findall(recorded) if claims_to_be_path(t, root) or (path_shaped(t) and ignored(t, root))]


def check_recorded(problems: list[str], rel: str, recorded: str, root: Path) -> None:
    """A recorded observation names what it preserved, by a path the tree holds or the ignore file withholds, or says nothing preserved.

    A withheld artifact is no verdict either way; the not-run list names it, present or absent.
    """
    named = recorded_paths(recorded, root)
    if not named and "nothing preserved" not in recorded:
        problems.append(
            f"{rel}: recorded evidence names nothing preserved; name the artifact by path or say nothing preserved"
        )
    for token in named:
        if not tree_holds(token, root) and not ignored(token, root):
            problems.append(f"{rel}: recorded evidence names `{token}`, which the tree does not hold; track it, or name it in the ignore file to keep it outside")


def movement_base(problems: list[str], root: Path, arrow: str, number: str, pin: str) -> tuple[str, str]:
    """The commit movement is measured from, the claim's pin or a legal later verification in the arrow's manifest.

    A verification in the arrow's manifest moves the point the movement is measured from,
    while the claim keeps the pin that produced its figures. It must be a commit this history
    holds and no older than that pin, or it is a verdict and the pin stays the base.
    """
    verified = verifications(root, arrow).get(number)
    if not verified:
        return pin, "pin"
    if not git("rev-parse", "--verify", f"{verified}^{{commit}}"):
        problems.append(
            f"docs/arrows/{arrow}.md: verifies {number} at {verified}, which is not a commit in this history"
        )
        return pin, "pin"
    if git("rev-list", "--count", f"{verified}..{pin}") != "0":
        problems.append(
            f"docs/arrows/{arrow}.md: verifies {number} at {verified[:12]}, which is older than the claim's pin {pin[:12]}"
        )
        return pin, "pin"
    return verified, "verification"


# What a check needs before it can run. A check whose need is absent is reported as not run,
# with the need named, so a clean verdict never hides a check the tree gave nothing to check.
CHECK_NEEDS = (
    ("check_state", "STATE.md"),
    ("check_upstream", "docs/UPSTREAM.md"),
    ("check_invariants", "docs/INVARIANTS.md"),
    ("check_dispositions", "docs/inherited"),
    ("check_template_copies", "docs/inherited"),
    ("check_reviews", "docs/reviews"),
    ("check_path_menu", "docs/PASSES.md"),
    ("advise_shallow_reads", "docs/reviews"),
    ("advise_custom_chains", "docs/reviews"),
    ("check_bibliography", "docs/BIBLIOGRAPHY.md"),
    ("advise_standing", "docs/BIBLIOGRAPHY.md"),
    ("check_arrows", "docs/arrows"),
    ("check_pins", "docs/claims"),
    ("check_record_links", "docs"),
    ("check_action_pins", ".github/workflows"),
)


def recorded_lines(root: Path) -> list[tuple[str, str]]:
    """Every Recorded line the audit holds, the first of each claim and each one in a pass record's Boundary, with its record."""
    found: list[tuple[str, str]] = []
    for path in sorted((root / "docs/claims").glob("*.md")):
        match = RECORDED.search(path.read_text(encoding="utf-8", errors="replace"))
        if match:
            found.append((f"docs/claims/{path.name}", match.group(1)))
    for path in sorted((root / "docs/reviews").glob("*.md")):
        for recorded in RECORDED.findall(section_body(path.read_text(encoding="utf-8", errors="replace"), "## Boundary")):
            found.append((f"docs/reviews/{path.name}", recorded))
    return found


def withheld_artifacts(root: Path) -> list[str]:
    """One not-run line per recorded artifact the ignore file keeps outside the tree, saying whether it lies on this machine.

    Such an artifact is never a verdict: a checkout without it has nothing to judge, and a checkout
    with it holds a file the repository does not, so the line prints wherever the audit runs.
    """
    lines: list[str] = []
    for rel, recorded in recorded_lines(root):
        for token in recorded_paths(recorded, root):
            if tree_holds(token, root) or not ignored(token, root):
                continue
            where = "present on this machine" if (root / repo_relative(token)).exists() else "absent from this machine"
            lines.append(
                f"check_recorded did not run on `{token}` for {rel}: the ignore file keeps it outside the tree,"
                f" which no checkout can vouch for; {where}"
            )
    return lines


def unrun_checks(root: Path) -> list[str]:
    """Every check the tree gave nothing to run, each named with what it needs."""
    unrun = [f"{name} did not run: {need} is absent from this tree" for name, need in CHECK_NEEDS if not (root / need).exists()]
    if (root / "docs/inherited").exists() and aligned_at_host(root):
        unrun.append(
            "check_dispositions did not run: docs/UPSTREAM.md aligns this arrow at the host's own commit,"
            " so the family audit holds its inherited folder and no re-alignment gains it a record"
        )
    if shutil.which("codespell") is None:
        unrun.append("advise_spelling did not run: codespell is not on PATH; the arrows' development dependencies carry it, or pipx install codespell")
    if not local_main():
        unrun.append("check_stale_branches did not run: no local branch named main")
    if not git("remote"):
        unrun.append(
            "the workflow did not run: this repository names no remote, so its landed-branches step,"
            " the one check beyond the gate's commands it carries, ran nowhere"
        )
    unrun.extend(withheld_artifacts(root))
    unrun.extend(withheld_links(root))
    return unrun


def run(root: Path) -> tuple[list[str], list[str]]:
    """Every decided problem and every piece of advice for one tree."""
    with run_memory():
        return audit_once(root)


def audit_once(root: Path) -> tuple[list[str], list[str]]:
    """One pass of every check over one tree as it stands, with the run's memory of it open."""
    problems: list[str] = []
    advice: list[str] = []
    for rel in living_documents(root):
        if (root / rel).exists():
            advise_dense_paragraphs(advice, rel, (root / rel).read_text(encoding="utf-8", errors="replace"))
    advise_vocabulary(advice, root)
    advise_splices(advice, root)
    check_living(problems, root)
    check_questions(problems, root)
    check_invariants(problems, advice, root)
    check_references(problems, root)
    check_record_links(problems, root)
    check_rooms(problems, root)
    check_ignored_working_trees(problems, root)
    check_action_pins(problems, root)
    check_stale_branches(problems, root)
    check_upstream_kept(problems, root)
    check_upstream(problems, root)
    check_record_names(problems, root)
    check_records(problems, root)
    check_dispositions(problems, root)
    check_template_copies(problems, root)
    check_em_dashes(problems, root)
    check_invisible(problems, root)
    check_encoding(problems, root)
    check_bare_citations(problems, root)
    check_record_immutability(problems, root)
    check_figures(problems, root)
    check_reviews(problems, root)
    check_path_menu(problems, root)
    check_screening_logs(problems, root)
    check_citations(problems, root)
    check_key_form(problems, root)
    check_bibliography(problems, root)
    advise_shallow_reads(advice, root)
    advise_custom_chains(advice, root)
    advise_standing(advice, root)
    advise_unchecked_preprints(advice, root)
    check_arrows(problems, root)
    check_arrow_workflows(problems)
    check_pins(problems, advice, root)
    return problems, advice


PLANTS = [
    (".github/workflows/PLANTED.yml", "on: push\njobs:\n  planted:\n    runs-on: ubuntu-latest\n    steps:\n      - uses: actions/checkout@v7\n", ".github/workflows/PLANTED.yml:6: actions/checkout@v7 is pinned by a name that can move"),
    (".github/workflows/PLANTED.yml", "on: push\njobs:\n  planted:\n    runs-on: ubuntu-latest\n    steps:\n      - uses: actions/checkout@3d3c42e5aac5ba805825da76410c181273ba90b1\n", ".github/workflows/PLANTED.yml:6: actions/checkout@3d3c42e5aac5ba805825da76410c181273ba90b1 names its commit and not its version"),
    ("edition/overlay/.github/workflows/PLANTED.yml", "on: push\njobs:\n  planted:\n    runs-on: ubuntu-latest\n    steps:\n      - uses: actions/checkout@v7\n", "edition/overlay/.github/workflows/PLANTED.yml:6: actions/checkout@v7 is pinned by a name that can move"),
    ("docs/claims/0009-planted.md",
     "# 0009. Planted\n\nStatus: Supported\nDate: 2026-01-01\n\n## Claim\n\nx.\n\n## Evidence\n\nNone.\n\n## Threats\n\n- None named.\n",
     "settled claim has no evidence"),
    ("docs/claims/0008-planted.md",
     "# 0008. Planted\n\nStatus: Refuted\nDate: 2026-01-01\n\n## Claim\n\nx.\n\n## Evidence\n\nkilled by y at arrows/planted at 0123456789ab.\n\n## Threats\n\n- None named.\n",
     "names no reopening condition"),
    ("docs/claims/0007-planted.md",
     "# 0007. Planted\n\nStatus: Wrong\nDate: 2026-01-01\n\n## Claim\n\nx.\n\n## Evidence\n\nNone.\n\n## Threats\n\n- None named.\n",
     "no legal Status line"),
    ("docs/claims/0006-planted.md",
     "# 0006. Planted\n\nStatus: Conjecture\nDate: 2026-01-01\n\n## Claim\n\ncites [nobody9999].\n\n## Evidence\n\nNone.\n\n## Threats\n\n- None named.\n",
     "not in the bibliography"),
    ("docs/claims/0011-planted.md",
     "# 0011. Planted\n\nStatus: Conjecture\nDate: 2026-01-01\n\n## Claim\n\ncites [fake754-2019].\n\n## Evidence\n\nNone.\n\n## Threats\n\n- None named.\n",
     "[fake754-2019] not in the bibliography"),
    ("docs/arrows/ghost.md", "# Arrow: ghost\n\n- **Style**: [Nowhere](../../../Nowhere/).\n- **Serves**: question 1, by nothing.\n", "Style names 'Nowhere', which the stale-pin scan has no paths for"),
    ("docs/arrows/ghost.md", "# Arrow: ghost\n\n- **Serves**: question 1, by nothing.\n", "docs/arrows/ghost.md: names no style"),
    ("docs/arrows/ghost.md", "# Arrow: ghost\n\n- **Serves**: question 99, by nothing.\n", "serves question 99, which docs/QUESTIONS.md does not ask"),
    ("docs/arrows/ghost.md", "# Arrow: ghost\n\n- **Serves**: the planted line, by nothing.\n", "Serves names no question by number"),
    ("docs/arrows/ghost.md", "# Arrow: ghost\n", "manifest for an arrow that does not exist"),
    ("docs/claims/0093-planted-with-a-title-so-long-that-it-runs-past-the-seventy-two-character-cap.md",
     "# 0093. Planted\n\nStatus: Conjecture\nDate: 2026-01-01\n\n## Claim\n\nx.\n\n## Evidence\n\nNone.\n\n## Threats\n\n- None named.\n",
     "the cap is 72"),
    ("docs/claims/0092-planted-recorded-missing.md",
     ("# 0092. Planted\n\nStatus: Supported\nDate: 2026-01-01\n\n## Claim\n\nx.\n\n## Evidence\n\n"
      "Recorded: one paid run, preserved as `docs/ghost-artifact.json`.\n\nrun at arrows/planted at 0123456789ab.\n\n"
      "## Threats\n\n- None named.\n"),
     "recorded evidence names `docs/ghost-artifact.json`, which the tree does not hold"),
    ("docs/claims/0090-planted-wrapped-pin.md",
     ("# 0090. Planted\n\nStatus: Supported\nDate: 2026-01-01\n\n## Claim\n\nx.\n\n## Evidence\n\n"
      "run at arrows/planted\nat 0123456789ab.\n\n## Threats\n\n- None named.\n"),
     "pin 0123456789ab is not a commit in this history"),
    ("docs/claims/0091-planted-recorded-bare.md",
     ("# 0091. Planted\n\nStatus: Supported\nDate: 2026-01-01\n\n## Claim\n\nx.\n\n## Evidence\n\n"
      "Recorded: one paid run.\n\nrun at arrows/planted at 0123456789ab.\n\n## Threats\n\n- None named.\n"),
     "recorded evidence names nothing preserved"),
    ("docs/PLANTED.md", "# Planted\n\nAn organic document nobody registered.\n",
     "docs/PLANTED.md: not registered in the AGENTS.md index"),
    ("docs/PLANTED.md", "# Planted\n\n[gone](ghost/none.md)\n", "links to ghost/none.md, which does not resolve"),
    ("docs/PLANTED.md", "# Planted\n\nNames `docs/ghost-none.md` in passing.\n",
     "names `docs/ghost-none.md`, which does not exist"),
    ("docs/PLANTED.md", "# Planted\n\n" + "word " * 2001 + "\n", "budget is 2000"),
]

def moved_evidence_pin() -> tuple[str, str] | None:
    """An arrow and a commit its evidence paths moved past, or None when none has."""
    if not (ROOT / "arrows").exists():
        return None
    for path in sorted((ROOT / "arrows").iterdir()):
        if not path.is_dir():
            continue
        spec = [f"arrows/{path.name}/{part}" for part in evidence_paths(ROOT, path.name)]
        if not spec:
            continue
        shas = git("log", "--reverse", "--format=%H", "--", *spec).split("\n")
        if len(shas) >= 2 and shas[0]:
            return path.name, shas[0]
    return None


def docs_only_moved_pin() -> tuple[str, str] | None:
    """An arrow and a commit it moved past in non-evidence bytes alone, or None."""
    if not (ROOT / "arrows").exists():
        return None
    for path in sorted((ROOT / "arrows").iterdir()):
        if not path.is_dir():
            continue
        spec = [f"arrows/{path.name}/{part}" for part in evidence_paths(ROOT, path.name)]
        if not spec:
            continue
        last_evidence = git("log", "-1", "--format=%H", "--", *spec)
        if not last_evidence:
            continue
        # Every commit past the last evidence commit that touched the arrow
        # touched only its other bytes, or it would itself be the last one.
        if git("log", "--oneline", f"{last_evidence}..HEAD", "--", f"arrows/{path.name}"):
            return path.name, last_evidence
    return None


# A well-formed reading, the smallest pass the rulebook allows; each plant below breaks exactly one rule of it.
REVIEW_TEMPLATE = (
    "# Planted pass\n\nDate: 2026-01-01\nPath: reading\n\n## Slice\n\nFirst pass over the planted slice of question 1.\n\n"
    "## Chain\n\n- Scope: ran by the owner, the planted slice.\n- Read: ran by the agent, the one work whole.\n"
    "- Checks: ran by the agent, every key resolves, none retracted.\n- Fold: ran by the agent, the ledger did not move.\n\n"
    "## Found\n\n- [planted9999] full\n\n## Changed\n\nNothing in the ledger.\n\n## Left out\n\nEvery database.\n"
)
# The reading with a Boundary it does not owe, for the lines no reading may carry.
BOUNDED_READING = REVIEW_TEMPLATE.replace("## Found", "## Boundary\n\n{line}\n\n## Found")
READ_LINE = "- Read: ran by the agent, the one work whole.\n"
REVIEW_PLANTS = [
    ("docs/reviews/2026-01-01-planted-no-date.md", REVIEW_TEMPLATE.replace("Date: 2026-01-01\n", ""), "no Date line"),
    ("docs/reviews/2026-01-01-planted-no-chain.md", REVIEW_TEMPLATE.replace("## Chain", "## Links"), "section '## Chain' missing"),
    ("docs/reviews/2026-01-01-planted-no-path.md", REVIEW_TEMPLATE.replace("Path: reading\n", ""), "names no type the rulebook lists"),
    ("docs/reviews/2026-01-01-planted-old-form.md", REVIEW_TEMPLATE.replace("Path: reading", "Path: scoping read"), "names no type the rulebook lists"),
    ("docs/reviews/2026-01-01-planted-own-block.md", REVIEW_TEMPLATE.replace(READ_LINE, READ_LINE + "- Browse: ran by the agent, around the slice.\n"), "the chain names Browse, which is no block of the rulebook"),
    ("docs/reviews/2026-01-01-planted-nobody-ran.md", REVIEW_TEMPLATE.replace("- Read: ran by the agent,", "- Read: ran,"), "block Read says no state"),
    ("docs/reviews/2026-01-01-planted-bare-skip.md", REVIEW_TEMPLATE.replace(READ_LINE, READ_LINE + "- Fetch: skipped.\n"), "block Fetch is skipped without a reason"),
    ("docs/reviews/2026-01-01-planted-no-scope.md", REVIEW_TEMPLATE.replace("- Scope: ran by the owner, the planted slice.\n", ""), "block Scope did not run"),
    ("docs/reviews/2026-01-01-planted-no-fold.md", REVIEW_TEMPLATE.replace("- Fold: ran by the agent, the ledger did not move.\n", ""), "block Fold did not run"),
    ("docs/reviews/2026-01-01-planted-checks-skipped.md", REVIEW_TEMPLATE.replace("- Checks: ran by the agent, every key resolves, none retracted.", "- Checks: skipped, no time this pass."), "block Checks did not run"),
    ("docs/reviews/2026-01-01-planted-silent-checks.md", REVIEW_TEMPLATE.replace(", none retracted.", "."), "answers for retraction"),
    ("docs/reviews/2026-01-01-planted-misnamed.md", REVIEW_TEMPLATE.replace("Path: reading", "Path: paper review"), "the chain as it ran is one of reading, custom"),
    ("docs/reviews/2026-01-01-planted-read-nothing.md", REVIEW_TEMPLATE.replace("- [planted9999] full", "Nothing was entered."), "Read ran and Found names no work"),
    ("docs/reviews/2026-01-01-planted-no-depth.md", REVIEW_TEMPLATE.replace("- [planted9999] full", "[planted9999], read in full."), "without its depth"),
    ("docs/reviews/2026-01-01-planted-table-no-depth.md", REVIEW_TEMPLATE.replace("- [planted9999] full", "| Key | Facet |\n| --- | --- |\n| [planted9999] | x |"), "without its depth"),
    ("docs/reviews/2026-01-01-planted-no-prior.md", REVIEW_TEMPLATE.replace("First pass over the planted slice of question 1.", "Extends an earlier pass of question 1."), "names the prior pass it extends or says First pass"),
    ("docs/reviews/2026-01-01-planted-dead-prior.md", REVIEW_TEMPLATE.replace("First pass over the planted slice of question 1.", "Extends [an earlier pass](2025-01-01-nothing-here.md) of question 1."), "which does not exist"),
    ("docs/reviews/2026-01-01-planted-no-question.md", REVIEW_TEMPLATE.replace("the planted slice of question 1.", "the planted slice."), "the Slice names no question by number"),
    ("docs/reviews/2026-01-01-planted-ghost-question.md", REVIEW_TEMPLATE.replace("of question 1.", "of question 99."), "serves question 99, which docs/QUESTIONS.md does not ask"),
    ("docs/reviews/2026-01-01-planted-read-funnel.md", BOUNDED_READING.format(line="Flow: retrieved 1, screened 1, entered 1, read in full 1"), "a funnel is counted by a string search that was screened"),
    ("docs/reviews/2026-01-01-planted-read-exhausted.md", BOUNDED_READING.format(line="Completeness: exhausted"), "a boundary is exhausted only where"),
    ("docs/reviews/2026-01-01-planted-read-query.md", BOUNDED_READING.format(line="Query: a planted one, top 20"), "writes a query off its form"),
    ("docs/reviews/2026-01-01-planted-pending-full.md", REVIEW_TEMPLATE.replace(READ_LINE, "- Fetch: handed to the owner, pending, [planted9999].\n" + READ_LINE), "the fetch of [planted9999] is pending"),
    ("docs/reviews/2026-01-01-planted-pending-unnamed.md", REVIEW_TEMPLATE.replace(READ_LINE, "- Fetch: handed to the owner, pending, one paper.\n" + READ_LINE), "a fetch is pending and its line names no key"),
]

# A well-formed paper review, every block a sampled pass can run; each plant breaks one line a block owes.
PAPER_TEMPLATE = (
    "# Planted paper review\n\nDate: 2026-01-01\nPath: paper review\n\n## Slice\n\nFirst pass over the planted slice of question 1.\n\n"
    "## Chain\n\n- Scope: ran by the owner, one planted claim.\n- Seeds: ran by the owner, one work.\n- Reviews: ran by the agent, none stands near.\n"
    "- Citations: ran by the agent, two rounds.\n- Quick search: ran by the agent, one query.\n- Triage: ran by the agent, one core work.\n"
    "- Fetch: handed to the owner, returned, [planted9999].\n- Read: ran by the agent, the core work whole.\n- Novelty hunt: ran by the agent, one neighbor.\n"
    "- Checks: ran by the agent, every key resolves, none retracted.\n- Fold: ran by the agent, the ledger did not move.\n\n"
    "## Boundary\n\nThe planted work and its citations in one index.\nNearest review: none found, the planted slice has none.\n"
    "Seeds: 1 named, [planted9999]\nRound 1: from 1, candidates 4, new 1\nRound 2: from 1, candidates 2, new 0\n"
    'Query: "planted combination" in the planted index on 2026-01-01, top 20 read\n\n'
    "## Found\n\n- [planted9999] full\n\n## Differences\n\n- [planted9999]: does the planted thing another way.\n\n"
    "## Changed\n\nNothing in the ledger.\n\n## Left out\n\nEvery database.\n"
)
ROUNDS = "Round 1: from 1, candidates 4, new 1\nRound 2: from 1, candidates 2, new 0\n"
QUERY_LINE = 'Query: "planted combination" in the planted index on 2026-01-01, top 20 read\n'
GREY_LINE = "- Grey scan: ran by the agent, two sources.\n"
# Each plant is what the well-formed paper review is changed by and the finding expected, or an empty finding where the change is legal.
PAPER_PLANTS = [
    (("Nearest review: none found, the planted slice has none.\n", ""), "carries a line Nearest review"),
    (("Nearest review: none found, the planted slice has none.", "Nearest review: a survey somebody wrote."), "carries a line Nearest review"),
    (("Nearest review: none found, the planted slice has none.", "Nearest review: [planted9999], which covered the slice to 2025; this pass adds the year since."), ""),
    (("Seeds: 1 named, [planted9999]\n", ""), "carries no line Seeds: N named"),
    (("Seeds: 1 named, [planted9999]", "Seeds: 1 fixed, 1 indexed, 1 found, [planted9999]"), "carries no line Seeds: N named"),
    (("Seeds: 1 named, [planted9999]", "Seeds: 2 named, [planted9999]"), "says 2 named but names 1 key"),
    (("Seeds: 1 named, [planted9999]", "Seeds: 1 named, [planted8888]"), "seed [planted8888] is not among the keys Found names"),
    (("Seeds: 1 named, [planted9999]", "Seeds: 1 named, [planted9999] (mis-chosen)"), "seed [planted9999] is marked mis-chosen and still among the keys Found names"),
    (("Seeds: 1 named, [planted9999]", "Seeds: 2 named, [planted9999], [planted8888] (mis-chosen)"), ""),
    (("Seeds: 1 named, [planted9999]", "- Seeds: 1 named, [planted9999]"), "writes its Seeds line as an item of a list"),
    (("Round 1: from 1,", "- Citations, in the planted index: Round 1: from 1,"), "writes its Round 1 line as an item of a list"),
    ((ROUNDS, ""), "counts each round on a line Round N"),
    (("candidates 4, new 1", "candidates four, new 1"), "counts each round on a line Round N"),
    (("Round 2: from 1,", "Round 3: from 1,"), "round 3 stands where round 2 belongs"),
    (("candidates 4, new 1", "candidates 4, new 5"), "a round enters no more than it found"),
    (("candidates 4, new 1", "candidates 4, new 0"), "a round that enters nothing is the last"),
    ((QUERY_LINE, ""), "writes each query on a line Query"),
    ((QUERY_LINE, "Query: planted combination, top 20\n"), "writes a query off its form"),
    ((QUERY_LINE, QUERY_LINE + "Query: a second one, top 20\n"), "writes a query off its form"),
    (("## Differences", "## Neighbors"), "has no section '## Differences'"),
    (("- [planted9999]: does", "- [planted8888]: does"), "the difference line of [planted8888] names a work Found does not"),
    (("- [planted9999] full", "- [planted9999] abstract"), "the difference line of [planted9999] rests on a work read at abstract depth"),
    (("- [planted9999] full\n\n## Differences\n\n- [planted9999]: does", "- [planted9999] abstract\n\n## Differences\n\n- [planted9999]: the full text is pending, and by its abstract it does"), ""),
    (("- Triage: ran", GREY_LINE + "- Triage: ran"), "the grey scan ran and the Boundary carries no line Grey stop"),
    (("- Triage: ran", GREY_LINE + "- Triage: ran", QUERY_LINE, QUERY_LINE + "Grey stop: twenty consecutive results with nothing new.\n"), ""),
    (("- Novelty hunt: ran by the agent, one neighbor.\n", ""), "the chain as it ran is one of reading, feasibility scan, custom"),
]


def changed(template: str, changes: tuple[str, ...]) -> str:
    """A well-formed pass with each pair of its changes made, the old words for the new, each of which must stand in it."""
    for old, new in zip(changes[::2], changes[1::2], strict=True):
        if old not in template:
            raise AssertionError(f"a plant changes words its template does not hold: {old!r}")
        template = template.replace(old, new)
    return template


# A well-formed systematic review, every block of the counted search with the two logs it links; each plant breaks one rule of it.
COUNTED_TEMPLATE = (
    "# Planted systematic review\n\nDate: 2026-01-01\nPath: systematic review\n\n## Slice\n\nFirst pass over the planted slice of question 1.\n\n"
    "## Chain\n\n- Scope: ran by the owner, the planted slice.\n- Reviews: ran by the agent, none stands near.\n- Seeds: ran by the owner, one work.\n"
    "- String search: ran by the agent, one string in one index.\n- Screen: ran by the agent, one record.\n"
    "- Second reader: ran by the agent, the same record in [the second log](../screening/2026-01-01-planted-log-second-look.md).\n"
    "- Citations: ran by the agent, one round.\n- Read: ran by the agent, the one work whole.\n- Completeness check: ran by the agent, against the planted list.\n"
    "- Checks: ran by the agent, every key resolves, none retracted.\n- Fold: ran by the agent, the ledger did not move.\n\n"
    "## Boundary\n\nOne planted index, searched whole.\nNearest review: none found, the planted slice has none.\n"
    "Seeds: 1 fixed, 1 indexed, 1 found, [planted9999]\nScreening: [the log](../screening/2026-01-01-planted-log.md)\n"
    "Round 1: from 1, candidates 3, new 0\nFlow: retrieved 1, screened 1, entered 1, read in full 1\nCompleteness: exhausted\n\n"
    "## Found\n\n- [planted9999] full\n\n## Changed\n\nNothing in the ledger.\n\n## Left out\n\nEvery other database.\n"
)
SECOND_LINE = "- Second reader: ran by the agent, the same record in [the second log](../screening/2026-01-01-planted-log-second-look.md).\n"
CONCEDED = (
    "Path: systematic review", "Path: rapid review",
    SECOND_LINE, "- Second reader: skipped, one reader screened.\n",
    "- Citations: ran by the agent, one round.\n", "- Citations: skipped, the date left no time.\n",
    "- Completeness check: ran by the agent, against the planted list.\n", "- Completeness check: skipped, no list was at hand.\n",
    "Round 1: from 1, candidates 3, new 0\n", "",
    "Completeness: exhausted", "Completeness: judgment",
)
TABLE = "| Key | Depth | Facet |\n| --- | --- | --- |\n| [planted9999] | full | x |"
# The grey scan a multivocal review cannot go without, with the line it owes.
GREYED = (
    "- Citations: ran by the agent, one round.\n", "- Grey scan: ran by the agent, two sources.\n- Citations: ran by the agent, one round.\n",
    "Round 1: from 1,", "Grey stop: twenty consecutive results with nothing new.\nRound 1: from 1,",
)
COUNTED_PLANTS = [
    ((), ""),
    (CONCEDED, ""),
    ((*CONCEDED, "- Second reader: skipped, one reader screened.\n", ""), "a rapid review writes a line for every block of the systematic review's core, run or skipped with its reason, and Second reader has none"),
    ((SECOND_LINE, "- Second reader: skipped, no second reader was at hand.\n"), "is named a systematic review and its chain did not run Second reader"),
    ((SECOND_LINE, "- Second reader: handed to the owner, pending, the same record.\n"), "a boundary is exhausted only where"),
    ((SECOND_LINE, "- Second reader: ran by the agent, a sample of one.\n"), "the second reader ran and its line links no log the screening folder holds"),
    (("candidates 3, new 0", "candidates 3, new 1"), "a boundary is exhausted only where"),
    (("Round 1: from 1, candidates 3, new 0\n", ""), "a boundary is exhausted only where"),
    (("Completeness: exhausted\n", ""), "the completeness check ran and the Boundary ends with no line"),
    (("Flow: retrieved 1, screened 1, entered 1, read in full 1\n", ""), "carries a line Flow"),
    (("Flow: retrieved 1, screened 1,", "Flow: retrieved 1, screened 2,"), "the funnel never rises"),
    (("Flow: retrieved 1, screened 1, entered 1, read in full 1", "Flow: retrieved 3, screened 1, entered 0, read in full 0"), "entered 0 but Found names 1"),
    (("read in full 1", "read in full 0"), "read in full 0 but Found marks 1"),
    (("Seeds: 1 fixed, 1 indexed, 1 found, [planted9999]", "Seeds: 1 named, [planted9999]"), "carries no line Seeds: N fixed, N indexed, N found"),
    (("Seeds: 1 fixed, 1 indexed, 1 found,", "Seeds: 1 fixed, 2 indexed, 1 found,"), "the seeds never rise"),
    (("Screening: [the log](../screening/2026-01-01-planted-log.md)\n", ""), "the screen ran and the Boundary carries no line Screening"),
    (("Screening: [the log](../screening/2026-01-01-planted-log.md)", "Screening: none"), "the screen ran and the Boundary carries no line Screening"),
    (("Screening: [the log](../screening/2026-01-01-planted-log.md)", "Screening: [the log](../screening/2025-01-01-nothing-here.md)"), "names a screening log ../screening/2025-01-01-nothing-here.md, which does not exist"),
    (("Screening: [the log](../screening/2026-01-01-planted-log.md)", "Screening: [the log](../BIBLIOGRAPHY.md)"), "the screening log ../BIBLIOGRAPHY.md lives outside docs/screening/"),
    (("Path: systematic review", "Path: mapping study"), "a mapping study writes Found as a table"),
    (("Path: systematic review", "Path: mapping study", "- [planted9999] full", TABLE), ""),
    (("Path: systematic review", "Path: multivocal review"), "is named a multivocal review and its chain did not run Grey scan"),
    ((*GREYED, "Path: systematic review", "Path: multivocal review"), "a multivocal review writes Found as a table"),
    ((*GREYED, "Path: systematic review", "Path: multivocal review", "- [planted9999] full", TABLE), ""),
    ((SECOND_LINE, ""), "a systematic review writes a line for every block of the systematic review's core, run or skipped with its reason, and Second reader has none"),
    *((("Path: systematic review", f"Path: {kind}", SECOND_LINE, ""), f"a {kind} writes a line for every block of the systematic review's core, run or skipped with its reason, and Second reader has none") for kind in ("mapping study", "multivocal review", "tertiary review")),
    (("Path: systematic review", "Path: custom"), ""),
    (("Path: systematic review", "Path: custom", "- Screen: ran by the agent, one record.\n", ""), "a funnel is counted by a string search that was screened"),
    (("Path: systematic review", "Path: custom", "- String search: ran by the agent, one string in one index.\n", ""), "a funnel is counted by a string search that was screened"),
    ((SECOND_LINE, "- Second reader: handed to the owner, pending, the same record.\n", "Completeness: exhausted", "Completeness: judgment"), ""),
    (("- String search: ran by the agent, one string in one index.\n", "- String search: handed to the owner, returned, one string in a licensed index.\n"), ""),
]

# What each plant changes in the guide's table of types and the finding expected.
READING_ROW = "| Reading | The works are in hand or named in a list | Read |"
MENU_PLANTS = [
    (("| Custom |", "| Browse | Nothing fits | Read | What it likes |\n| Custom |"), "the table of types lists browse, a type this audit does not know"),
    (("| Custom |", "| Custom pass |"), "the table of types does not list custom"),
    ((READING_ROW, READING_ROW.replace("| Read |", "| Read, Fetch |")), "the table gives the reading another core than this audit holds it to, Read"),
]

# The claim the depth advisory's plants share; its threats vary per plant.
SHALLOW_CLAIM = (
    "# {num}. Planted shallow claim\n\nStatus: Supported\nDate: 2026-01-01\n\n"
    "## Claim\n\nx.\n\n## Evidence\n\nThe work says so in its abstract [planted9999].\n\n## Threats\n\n{threats}\n"
)

# Plants the tracked-tree checks can see; each is intent-to-added for one run.
TRACKED_PLANTS = [
    ("docs/legacy/OLD.md", "# Old\n", "docs/legacy/ has no row in the AGENTS.md index"),
    ("docs/legacy/GUIDE.md", "# Guide\n", "a living document is a flat UPPERCASE file at the top of docs/"),
    ("docs/inherited/0002-planted.md", "# 0002. Planted\n\nNo status line here.\n",
     "docs/inherited/0002-planted.md: no legal Status line"),
    ("docs/diagram.png", "not a document\n", "docs/ holds markdown documents only"),
    ("stray/note.txt", "nobody gave this a room\n", "stray/: exists in the tree but has no room"),
    ("ROGUE.txt", "nobody named this\n", "ROGUE.txt: sits at the root but neither the map nor the baseline names it"),
    ("docs/PLANTED-DASHES.md", "\u2014 \u2014 \u2014\n", "docs/PLANTED-DASHES.md carries 3 em dashes; the budget is 2 per file"),
    ("docs/PLANTED-INVISIBLE.md", "a\u200bb\n", "docs/PLANTED-INVISIBLE.md:1: carries U+200B, an invisible character"),
    ("docs/PLANTED-CITED.md", "# Planted\n\nSee decision 0001 in passing.\n", "docs/PLANTED-CITED.md:3: cites record 0001 by bare number"),
]

# The well-formed pass cites this key, planted in the bibliography for the review plants alone.
PLANTED_ENTRY = b"- **planted9999**: Planted, P. 9999. A work entered by the selftest and removed after it. Source: reviewed.\n"
# A second planted work, cited as a seed the planted pass never entered.
PLANTED_SEED = b"- **planted8888**: Planted, P. 8888. A seed entered by the selftest and removed after it. Source: reviewed.\n"

# A superseded conjecture keeps Evidence None. and must PASS, or this checker
# would force evidence into an immutable record to earn a clean run; and a key
# inside backticks is a mention of the form, so a record explaining the form must PASS too,
# superseded like the first, because a standing claim is linked from a question and a plant has no home.
# Their numbers are allocated above any the ledger uses when the proof runs, so a legal plant
# never shares a number with a real claim and fails the check written for two sessions.
def legal_plants() -> list[tuple[str, str]]:
    """The legal plants, each at a claim number the ledger does not use."""
    first = free_number(ROOT / "docs/claims", 900)
    second = free_number(ROOT / "docs/claims", int(first) + 1)
    return [
        (f"docs/claims/{first}-planted-legal.md",
         (f"# {first}. Planted legal\n\nStatus: Superseded by 0002\nDate: 2026-01-01\n\n"
          "## Claim\n\nx.\n\n## Evidence\n\nNone.\n\n## Threats\n\n- None named.\n")),
        (f"docs/claims/{second}-planted-legal-mention.md",
         (f"# {second}. Planted legal mention\n\nStatus: Superseded by 0002\nDate: 2026-01-01\n\n"
          "## Claim\n\nA key written as `[nobody9999]` names the citation form and cites nothing.\n\n"
          "## Evidence\n\nNone.\n\n## Threats\n\n- None named.\n")),
    ]


# The claim body the advisory plants share; status and evidence vary per plant.
ADVISORY_BODY = (
    "# {num}. Planted advisory\n\nStatus: {status}\nDate: 2026-01-01\n\n"
    "## Claim\n\nx.\n\n## Evidence\n\n{evidence}\n\n## Threats\n\n- None named.\n"
)


@contextmanager
def planted_alone(rel: str, content: str) -> Generator[None]:
    """One planted file for the length of the block, in folders built where the tree has none and taken away with it, so a plant holds in a tree that lacks the folder it is written into."""
    target = ROOT / rel
    built = [folder for folder in (ROOT / parent for parent in reversed(Path(rel).parents[:-1])) if not folder.exists()]
    try:
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content, encoding="utf-8")
        yield
    finally:
        target.unlink(missing_ok=True)
        for folder in reversed(built):
            if folder.is_dir() and not any(folder.iterdir()):
                folder.rmdir()


def prove_plant_folders() -> int:
    """A plant builds the folders the tree lacks and takes them away with it, and leaves standing a folder that stood before it."""
    stood = ROOT / "planted-stood"
    failures = 0
    try:
        stood.mkdir()
        for rel, built in (("planted-absent/deep/note.md", "planted-absent"), ("planted-stood/deep/note.md", "planted-stood/deep")):
            with planted_alone(rel, "A planted line.\n"):
                written = (ROOT / rel).is_file()
            if not written or (ROOT / built).exists():
                failures += 1
                print(f"WRONG: a plant at {rel} was {'written' if written else 'not written'}, and {built}/, which it built, {'stayed' if (ROOT / built).exists() else 'left'}")
        if not stood.is_dir():
            failures += 1
            print("WRONG: a plant took away a folder that stood before it")
    finally:
        shutil.rmtree(stood, ignore_errors=True)
        shutil.rmtree(ROOT / "planted-absent", ignore_errors=True)
    return failures


def prove_single_plants() -> int:
    """Each single-file plant raises the finding it was written to raise, in a folder it builds where the tree has none."""
    failures = 0
    for rel, content, expect in PLANTS:
        with planted_alone(rel, content):
            problems, _ = run(ROOT)
        if not any(expect in p for p in problems):
            failures += 1
            print(f"WRONG: plant {rel} did not raise {expect!r}")
    return failures


def prove_orphan_plant() -> int:
    """A claim no question links is reported, planted at a number no claim uses, because a fixed number a real question links would inherit the link and silence the finding."""
    claims = ROOT / "docs/claims"
    number = free_number(claims, 900)
    target = claims / f"{number}-planted-orphan.md"
    target.write_text(
        f"# {number}. Planted orphan\n\nStatus: Conjecture\nDate: 2026-01-01\n\n## Claim\n\nx.\n\n## Evidence\n\nNone.\n\n## Threats\n\n- None named.\n",
        encoding="utf-8",
    )
    try:
        return expect_finding(run(ROOT)[0], f"{number}-planted-orphan.md: is linked from no question", "an orphan claim at a free number")
    finally:
        target.unlink()


def prove_legal_plants() -> int:
    """Each legal plant passes, or the checker would forbid a record the rulebook allows."""
    failures = 0
    for rel, content in legal_plants():
        target = ROOT / rel
        target.write_text(content, encoding="utf-8")
        try:
            legal_problems, _ = run(ROOT)
            if legal_problems:
                failures += 1
                print(f"WRONG: legal plant {rel} raised {legal_problems[:2]}")
        finally:
            target.unlink()
    return failures


def prove_unlisted_claim() -> int:
    """A current claim pinned to an arrow its manifest does not list is reported.

    The manifest-currency rule judges an arrow against its manifest, so the plant builds both
    rather than naming whatever arrow this tree happens to carry.
    """
    failures = 0
    arrows_dir = ROOT / "arrows"
    manifests_dir = ROOT / "docs/arrows"
    built = [folder for folder in (manifests_dir, arrows_dir) if not folder.exists()]
    planted_arrow = arrows_dir / "planted" / "README.md"
    planted_manifest = manifests_dir / "planted.md"
    planted_claim = ROOT / "docs/claims/0095-planted-unlisted.md"
    try:
        planted_arrow.parent.mkdir(parents=True, exist_ok=True)
        manifests_dir.mkdir(exist_ok=True)
        planted_arrow.write_text("# planted\n", encoding="utf-8")
        planted_manifest.write_text("# Arrow: planted\n", encoding="utf-8")
        planted_claim.write_text(
            "# 0095. Planted unlisted\n\nStatus: Supported\nDate: 2026-01-01\n\n## Claim\n\nx.\n\n"
            "## Evidence\n\nrun at arrows/planted at 0123456789ab.\n\n## Threats\n\n- None named.\n",
            encoding="utf-8",
        )
        unlisted_problems, _ = run(ROOT)
        if not any("docs/arrows/planted.md: does not list 0095-planted-unlisted.md" in p for p in unlisted_problems):
            failures += 1
            print("WRONG: a current claim pinned to an arrow its manifest does not list raised nothing")
    finally:
        for target in (planted_claim, planted_manifest, planted_arrow):
            target.unlink(missing_ok=True)
        planted_arrow.parent.rmdir()
        for folder in built:
            folder.rmdir()
    return failures


def prove_review_plants() -> int:
    """Each plant on the well-formed reading and on the well-formed paper review raises its finding, and each legal form raises nothing.

    The plants cite a key, so the key is planted in the bibliography for their duration
    and the file's bytes are restored afterwards.
    """
    failures = 0
    bibliography = ROOT / "docs/BIBLIOGRAPHY.md"
    original_bibliography = bibliography.read_bytes() if bibliography.exists() else None
    bibliography.write_bytes((original_bibliography or b"# Bibliography\n").rstrip(b"\n") + b"\n" + PLANTED_ENTRY + PLANTED_SEED)
    reviews = ROOT / "docs/reviews"
    reviews_existed = reviews.exists()
    reviews.mkdir(exist_ok=True)
    table = REVIEW_TEMPLATE.replace("- [planted9999] full", TABLE)
    waiting = REVIEW_TEMPLATE.replace(READ_LINE, "- Fetch: handed to the owner, pending, [planted9999].\n" + READ_LINE).replace("- [planted9999] full", "- [planted9999] abstract")
    plants = [
        *REVIEW_PLANTS,
        *((f"docs/reviews/2026-01-01-planted-paper-{number}.md", changed(PAPER_TEMPLATE, changes), expect) for number, (changes, expect) in enumerate(PAPER_PLANTS)),
        ("docs/reviews/2026-01-01-planted-legal-pass.md", REVIEW_TEMPLATE, ""),
        ("docs/reviews/2026-01-01-planted-legal-table.md", table, ""),
        ("docs/reviews/2026-01-01-planted-legal-waiting.md", waiting, ""),
        ("docs/reviews/2026-01-01-planted-legal-paper.md", PAPER_TEMPLATE, ""),
        ("docs/reviews/2026-01-01-planted-legal-query.md", BOUNDED_READING.format(line=QUERY_LINE.strip()), ""),
    ]
    try:
        for rel, content, expect in plants:
            failures += judged(ROOT / rel, content, expect, Path(rel).stem)
    finally:
        if original_bibliography is None:
            bibliography.unlink()
        else:
            bibliography.write_bytes(original_bibliography)
        if not reviews_existed and not any(reviews.iterdir()):
            reviews.rmdir()
    return failures


def judged(target: Path, content: str, expect: str, name: str) -> int:
    """One planted pass run through the audit: zero where it raised the finding expected, or raised nothing under its own name where none was."""
    target.write_text(content, encoding="utf-8")
    try:
        problems, _ = run(ROOT)
    finally:
        target.unlink()
    if expect and not any(expect in p for p in problems):
        return broken(f"review plant {name} did not raise {expect!r}")
    if not expect and any(name in p for p in problems):
        return broken(f"a well-formed pass, {name}, raised {[p for p in problems if name in p][:2]}")
    return 0


SCREENING_LOG = (
    "# Screening of the planted pass\n\nDate: 2026-01-01\n\nPass: [the planted pass](../reviews/2026-01-01-planted-logged.md)\n\n"
    "{header}\n| --- | --- | --- | --- | --- |\n{rows}"
)
ONE_PASSED = "| abstract | 10.1/planted | Planted 9999 | included |  |\n"
# Each plant is the table's header, its rows, and the finding expected, or an empty finding for a well-formed log.
SCREENING_PLANTS = [
    (LOG_HEADER, ONE_PASSED, ""),
    ("| Planted | Id | Work | Decision | Reason |", ONE_PASSED, "opens its table with"),
    (LOG_HEADER, ONE_PASSED + "| abstract | 10.2/planted | Planted 9998 | excluded |  |\n", "excludes a record without a reason"),
    (LOG_HEADER, ONE_PASSED + "| full | 10.1/planted | Planted 9999 | unsure |  |\n", "unsure at the full-text stage"),
    (LOG_HEADER, ONE_PASSED + "| abstract | 10.2/planted | Planted 9998 | unsure |  |\n", "the funnel says screened 1 but the log passes 2"),
]


@contextmanager
def planted_logs() -> Generator[tuple[Path, Path]]:
    """A counted pass's place in the tree for the length of a proof: its key in the bibliography, the screening folder with its row in the index, and a well-formed second log; the pass and its log are the proof's to write.

    The log's folder is registered in the index for the plant's duration, because a folder below docs/
    exists only by its row, and the index and the bibliography are restored byte for byte afterwards.
    """
    agents = ROOT / "AGENTS.md"
    original_agents = agents.read_bytes()
    bibliography = ROOT / "docs/BIBLIOGRAPHY.md"
    original_bibliography = bibliography.read_bytes() if bibliography.exists() else None
    bibliography.write_bytes((original_bibliography or b"# Bibliography\n").rstrip(b"\n") + b"\n" + PLANTED_ENTRY)
    folder = ROOT / "docs/screening"
    existed = folder.exists()
    folder.mkdir(exist_ok=True)
    reviews = ROOT / "docs/reviews"
    reviews_existed = reviews.exists()
    reviews.mkdir(exist_ok=True)
    row = b"| [docs/screening/](docs/screening/) | Planted for the selftest. |\n"
    if not existed:
        agents.write_bytes(original_agents.replace(b"| [docs/decisions/](docs/decisions/)", row + b"| [docs/decisions/](docs/decisions/)", 1))
    review = reviews / "2026-01-01-planted-logged.md"
    log = folder / "2026-01-01-planted-log.md"
    second = folder / "2026-01-01-planted-log-second-look.md"
    second.write_text(SCREENING_LOG.format(header=LOG_HEADER, rows=ONE_PASSED), encoding="utf-8")
    try:
        yield review, log
    finally:
        for path in (second, log, review):
            path.unlink(missing_ok=True)
        for made, was_there in ((folder, existed), (reviews, reviews_existed)):
            if not was_there and not any(made.iterdir()):
                made.rmdir()
        agents.write_bytes(original_agents)
        if original_bibliography is None:
            bibliography.unlink()
        else:
            bibliography.write_bytes(original_bibliography)


def prove_counted_plants() -> int:
    """Each plant on the well-formed systematic review raises its finding, and the review, its conceded form and a mapping study with its table raise nothing."""
    failures = 0
    with planted_logs() as (review, log):
        log.write_text(SCREENING_LOG.format(header=LOG_HEADER, rows=ONE_PASSED), encoding="utf-8")
        for changes, expect in COUNTED_PLANTS:
            review.write_text(changed(COUNTED_TEMPLATE, changes), encoding="utf-8")
            problems, _ = run(ROOT)
            if expect and not any(expect in p for p in problems):
                failures += broken(f"the counted plant {changes[1::2]} did not raise {expect!r}")
            if not expect and any("planted-logged" in p for p in problems):
                failures += broken(f"a well-formed counted pass raised {[p for p in problems if 'planted-logged' in p][:2]}")
    return failures


def prove_screening_plants() -> int:
    """A log whose table is misheaded, unreasoned, unsure at full text or out of step with the funnel raises, and a well-formed log raises nothing."""
    failures = 0
    with planted_logs() as (review, log):
        review.write_text(COUNTED_TEMPLATE, encoding="utf-8")
        for header, rows, expect in SCREENING_PLANTS:
            log.write_text(SCREENING_LOG.format(header=header, rows=rows), encoding="utf-8")
            problems, _ = run(ROOT)
            if expect and not any(expect in p for p in problems):
                failures += broken(f"the screening plant did not raise {expect!r}")
            if not expect and any("planted-log" in p for p in problems):
                failures += broken(f"a well-formed screening log raised {[p for p in problems if 'planted-log' in p][:2]}")
    return failures


def prove_menu_plants() -> int:
    """A table of types that lists a type the audit does not know, drops one it does, or gives one another core raises, and the guide as it stands raises nothing."""
    guide = ROOT / "docs/PASSES.md"
    if not guide.exists():
        print("menu plants skipped: no docs/PASSES.md in this tree")
        return 0
    original = guide.read_bytes()
    text = original.decode("utf-8")
    failures = 0
    try:
        for changes, expect in MENU_PLANTS:
            guide.write_bytes(changed(text, changes).encode("utf-8"))
            failures += expect_finding(run(ROOT)[0], expect, f"the table of types changed by {changes[1]!r}")
    finally:
        guide.write_bytes(original)
    return failures


EXTENSION_SLICE = "Extends [the prior pass](2026-01-01-planted-prior.md) over the planted slice of question 1 from {since}."
# A document of another kind linked in a Slice, here the bibliography the proof itself writes: context beside a pass, and no pass alone.
BESIDE_SLICE = EXTENSION_SLICE.format(since="2025-12-31") + " Its works stand in [the bibliography](../BIBLIOGRAPHY.md)."
ALONE_SLICE = "Extends the reading kept in [the bibliography](../BIBLIOGRAPHY.md) over the planted slice of question 1 from 2025-12-31."


def prove_extension_plants() -> int:
    """An extending pass without its date, or dated on or after the day of the pass it extends, raises, one dated before it raises nothing whatever else its Slice links, and a Slice linking no review record names no pass."""
    failures = 0
    bibliography = ROOT / "docs/BIBLIOGRAPHY.md"
    original = bibliography.read_bytes() if bibliography.exists() else None
    bibliography.write_bytes((original or b"# Bibliography\n").rstrip(b"\n") + b"\n" + PLANTED_ENTRY)
    prior = ROOT / "docs/reviews/2026-01-01-planted-prior.md"
    extension = ROOT / "docs/reviews/2026-01-02-planted-extension.md"
    prior.write_text(REVIEW_TEMPLATE, encoding="utf-8")
    base = REVIEW_TEMPLATE.replace("Date: 2026-01-01", "Date: 2026-01-02")
    first = "First pass over the planted slice of question 1."
    cases = (
        (base.replace(first, "Extends [the prior pass](2026-01-01-planted-prior.md) over the planted slice of question 1."), "names the date it extends from", True),
        (base.replace(first, EXTENSION_SLICE.format(since="2026-01-01")), "on or after 2026-01-01", True),
        (base.replace(first, EXTENSION_SLICE.format(since="2025-12-31")), "planted-extension", False),
        (base.replace(first, BESIDE_SLICE), "planted-extension", False),
        (base.replace(first, ALONE_SLICE), "names the prior pass it extends", True),
    )
    try:
        for content, needle, wanted in cases:
            extension.write_text(content, encoding="utf-8")
            found = any(needle in p for p in run(ROOT)[0])
            if found != wanted:
                failures += 1
                verb = "did not raise" if wanted else "wrongly raised"
                print(f"WRONG: the extension plant {verb} {needle!r}")
    finally:
        extension.unlink(missing_ok=True)
        prior.unlink()
        if original is None:
            bibliography.unlink()
        else:
            bibliography.write_bytes(original)
    return failures


def planted_homes(recorded: str, verified: str) -> str:
    """The line the verification proof plants under the first question, so its planted claims serve one as a standing claim must."""
    return (
        f"- Planted. [claim {recorded}, Planted advisory](claims/{recorded}-planted-recorded.md) and"
        f" [claim {verified}, Planted advisory](claims/{verified}-planted-verified.md) rest here for the selftest."
    )


def plant_under_question(original: bytes, line: str) -> bytes:
    """The questions file with one line planted under its first question, or unchanged where it asks none."""
    text = original.decode("utf-8")
    heading = QUESTION_HEADING.search(text)
    if heading is None:
        return original
    return (text[:heading.end()] + "\n\n" + line + text[heading.end():]).encode()


def withdrawn_line() -> str | None:
    """A withdrawal citing the tree's first decision record with its title, or None where the tree has no record to cite."""
    folder = ROOT / "docs/decisions"
    records = sorted(folder.glob("*.md")) if folder.is_dir() else []
    if not records:
        return None
    title = record_title(records[0])
    if title is None:
        return None
    return f"Withdrawn by [decision {records[0].name[:4]}, {title}](decisions/{records[0].name})."


def expect_question_plant(content: bytes, needle: str, wanted: bool, label: str) -> int:
    """Whether the questions file as planted raises, or stays silent on, the finding named."""
    (ROOT / QUESTIONS_FILE).write_bytes(content)
    found = any(needle in p for p in run(ROOT)[0])
    if found == wanted:
        return 0
    verb = "did not raise" if wanted else "wrongly raised"
    print(f"WRONG: {label} {verb} {needle!r}")
    return 1


def prove_question_plants() -> int:
    """Each plant in the questions file raises its finding, and a question with nothing yet, or withdrawn by a record, raises nothing.

    The file is a living document the tree always carries, so each plant borrows it, appending a
    question after its last or replacing it whole, and its bytes are restored afterwards.
    """
    failures = 0
    path = ROOT / QUESTIONS_FILE
    original = path.read_bytes()
    asked = asked_questions(ROOT)
    following = (asked[-1] if asked else 0) + 1
    appended: list[tuple[str, str, bool]] = [
        (f"### {following + 7}. A planted question?\n\n- Not yet conjectured.", "count from 1 without a gap", True),
        (f"### {following}. A planted question?\n\nNothing stands under it yet.", f"question {following} names no claim", True),
        (f"### {following}. A planted question?\n\nWithdrawn.", f"question {following} is withdrawn without the record", True),
        (f"### {following}. A planted question?\n\n- Not yet conjectured.", f"question {following}", False),
    ]
    withdrawn = withdrawn_line()
    if withdrawn is None:
        print("withdrawn question plant skipped: no decision record to cite")
    else:
        appended.append((f"### {following}. A planted question?\n\n{withdrawn}", f"question {following}", False))
    whole = [
        ("# Planted\n\n## The questions\n\n### 1. Planted?\n\n- Not yet conjectured.\n", "opens with no aim"),
        ("# Planted\n\nAn aim without a question.\n", "asks no question"),
    ]
    try:
        for plant, needle, wanted in appended:
            planted = original.rstrip(b"\n") + b"\n\n" + plant.encode() + b"\n"
            failures += expect_question_plant(planted, needle, wanted, f"questions plant {plant.splitlines()[0]!r}")
        for content, needle in whole:
            failures += expect_question_plant(content.encode(), needle, True, "whole questions plant")
    finally:
        path.write_bytes(original)
    return failures


def prove_shallow_read_advice() -> int:
    """A Supported claim resting on a key read at abstract depth is advised once, silent when its threats name the key, silent once a later pass reads the work whole, and silent still when a pass after that lists the work less deeply.

    The advice names the deepest depth any pass read the work at and the latest pass that read it
    that deep, the later by filename where two ran on one day.
    """
    bibliography = ROOT / "docs/BIBLIOGRAPHY.md"
    original = bibliography.read_bytes() if bibliography.exists() else None
    bibliography.write_bytes((original or b"# Bibliography\n").rstrip(b"\n") + b"\n" + PLANTED_ENTRY)
    reviews = ROOT / "docs/reviews"
    reviews_existed = reviews.exists()
    reviews.mkdir(exist_ok=True)
    shallow = reviews / "2026-01-01-planted-shallow-pass.md"
    deep = reviews / "2026-01-02-planted-deep-pass.md"
    relisted = reviews / "2026-01-03-planted-relisting-pass.md"
    twin = reviews / "2026-01-03-planted-twin-pass.md"
    claim = ROOT / "docs/claims" / f"{free_number(ROOT / 'docs/claims', 900)}-planted-shallow-claim.md"
    failures = 0
    try:
        shallow.write_text(planted_reading("2026-01-01", "abstract"), encoding="utf-8")
        claim.write_text(SHALLOW_CLAIM.format(num=claim.name[:4], threats="- None named."), encoding="utf-8")
        failures += expect_shallow_advice(claim.name, True, "a claim resting on an abstract read was not advised")
        claim.write_text(SHALLOW_CLAIM.format(num=claim.name[:4], threats="- Depth. Read at abstract depth [planted9999]."), encoding="utf-8")
        failures += expect_shallow_advice(claim.name, False, "a claim whose threats name the key was still advised")
        claim.write_text(SHALLOW_CLAIM.format(num=claim.name[:4], threats="- None named."), encoding="utf-8")
        deep.write_text(planted_reading("2026-01-02", "full"), encoding="utf-8")
        failures += expect_shallow_advice(claim.name, False, "a claim whose work a later pass read whole was still advised")
        relisted.write_text(planted_reading("2026-01-03", "abstract"), encoding="utf-8")
        failures += expect_shallow_advice(claim.name, False, "a claim whose work a pass read whole was advised again when a later pass listed it at abstract depth")
        deep.unlink()
        failures += expect_shallow_advice(claim.name, True, "the advice did not name the latest pass that read the work at its deepest", f"abstract depth in docs/reviews/{relisted.name}")
        twin.write_text(planted_reading("2026-01-03", "abstract"), encoding="utf-8")
        failures += expect_shallow_advice(claim.name, True, "of two passes of one day the advice did not name the later by filename", f"abstract depth in docs/reviews/{twin.name}")
        twin.unlink()
        relisted.write_text(planted_reading("2026-01-03", "secondary"), encoding="utf-8")
        failures += expect_shallow_advice(claim.name, True, "a later listing at secondary depth lowered a work read at abstract depth", f"abstract depth in docs/reviews/{shallow.name}")
    finally:
        for path in (shallow, deep, relisted, twin, claim):
            path.unlink(missing_ok=True)
        if original is None:
            bibliography.unlink()
        else:
            bibliography.write_bytes(original)
        if not reviews_existed and not any(reviews.iterdir()):
            reviews.rmdir()
    return failures


def planted_reading(day: str, depth: str) -> str:
    """The well-formed reading run on a given day with its one work read at a given depth."""
    return REVIEW_TEMPLATE.replace("Date: 2026-01-01", f"Date: {day}").replace("- [planted9999] full", f"- [planted9999] {depth}")


def expect_shallow_advice(claim_name: str, wanted: bool, wrong: str, named: str = "abstract depth") -> int:
    """Whether the depth advisory names the claim as wanted, in the words given, one failure otherwise."""
    found = [a for a in run(ROOT)[1] if claim_name in a and named in a]
    if bool(found) == wanted:
        return 0
    print(f"WRONG: {wrong}, {found}")
    return 1


# What each plant adds to the chain of the second of two custom passes, and whether the pair is advised.
RAN_MORE = "- Fetch: ran by the agent, one copy.\n"
HANDED_MORE = "- Fetch: handed to the owner, returned, one copy.\n"
WAITING_MORE = "- Fetch: handed to the owner, pending, one copy.\n"
SKIPPED_MORE = "- Fetch: skipped, the copy was in hand.\n"
# The blocks the planted custom passes ran, as the advice names them, in the rulebook's order whatever the order of their lines.
CUSTOM_RAN = "runs the custom chain Scope, Read, Checks, Fold, which"
CUSTOM_PLANTS = [
    ("", True, "two custom passes that ran the same blocks were not advised"),
    (RAN_MORE, False, "a custom pass that ran one block more was advised"),
    (HANDED_MORE, False, "a custom pass that handed one block more to the owner was advised"),
    (WAITING_MORE, False, "a block a custom pass handed over and still waits for was not counted among its blocks"),
    (SKIPPED_MORE, True, "a block a custom pass skipped was counted as a block it ran"),
]


def planted_custom(extra: str = "", path: str = "custom") -> str:
    """The well-formed reading under another type's name, with one more line in its chain where one is given."""
    return REVIEW_TEMPLATE.replace("Path: reading", f"Path: {path}").replace(READ_LINE, READ_LINE + extra)


def prove_custom_chain_advice() -> int:
    """A custom pass main does not hold that runs the blocks another custom pass ran is advised, and nothing else is.

    A pass alone, a pass that ran or handed over one block more, and a pass of another type with
    the same blocks are passed over, a skipped block is no block run, the order of the lines
    decides nothing, and a pass main already holds is never advised, which the proof shows by
    naming which of the two is unlanded.
    """
    bibliography = ROOT / "docs/BIBLIOGRAPHY.md"
    original = bibliography.read_bytes() if bibliography.exists() else None
    bibliography.write_bytes((original or b"# Bibliography\n").rstrip(b"\n") + b"\n" + PLANTED_ENTRY)
    reviews = ROOT / "docs/reviews"
    reviews_existed = reviews.exists()
    reviews.mkdir(exist_ok=True)
    first = reviews / "2026-01-01-planted-first-custom.md"
    second = reviews / "2026-01-02-planted-second-custom.md"
    failures = 0
    try:
        first.write_text(planted_custom(), encoding="utf-8")
        failures += expect_custom_advice([], "a custom pass alone was advised")
        for extra, advised, wrong in CUSTOM_PLANTS:
            second.write_text(planted_custom(extra), encoding="utf-8")
            failures += expect_custom_advice([first.name, second.name] if advised else [], wrong)
        second.write_text(planted_custom(path="reading"), encoding="utf-8")
        failures += expect_custom_advice([], "a reading that ran a custom pass's blocks was advised")
        second.write_text(planted_custom().replace(READ_LINE, "").replace("- Fold:", READ_LINE + "- Fold:"), encoding="utf-8")
        failures += expect_custom_advice([first.name, second.name], "the same blocks in another order were not advised")
        failures += expect_landed_silence(reviews, first.name, second.name)
        failures += expect_other_tree_unread(first, second)
    finally:
        for path in (first, second):
            path.unlink(missing_ok=True)
        if original is None:
            bibliography.unlink()
        else:
            bibliography.write_bytes(original)
        if not reviews_existed and not any(reviews.iterdir()):
            reviews.rmdir()
    return failures


def expect_custom_advice(names: list[str], wrong: str) -> int:
    """Whether the audit advises exactly the named passes about a custom chain, each line opening with its own pass and naming the other, one failure otherwise."""
    found = sorted(a for a in run(ROOT)[1] if "runs the custom chain" in a)
    opened = [name for name, line in zip(names, found, strict=False) if line.startswith(f"docs/reviews/{name}:")]
    if len(found) == len(names) == len(opened) and all(other in line and CUSTOM_RAN in line for line in found for other in names):
        return 0
    print(f"WRONG: {wrong}, {found}")
    return 1


def expect_landed_silence(reviews: Path, first: str, second: str) -> int:
    """Of two custom passes with the same blocks only the unlanded are advised, so the pair is silent once both have landed."""
    one, other = f"docs/reviews/{first}", f"docs/reviews/{second}"
    wanted: tuple[tuple[set[str], int], ...] = (({one, other}, 2), ({other}, 1), ({one}, 1), (set(), 0))
    failures = 0
    for unlanded, count in wanted:
        found = repeated_custom_chains(reviews, unlanded)
        if len(found) != count or any(not line.startswith(tuple(f"{rel}:" for rel in unlanded)) for line in found):
            print(f"WRONG: with {sorted(unlanded)} unlanded, the custom chain was advised as {found}")
            failures += 1
    return failures


def expect_other_tree_unread(first: Path, second: Path) -> int:
    """Another tree is never read against this tree's history: with no passes it names the advisory as not run, and holding the same two passes it is advised of nothing."""
    with tempfile.TemporaryDirectory() as scratch:
        other = Path(scratch)
        if not any("advise_custom_chains did not run" in line for line in unrun_checks(other)):
            print("WRONG: a tree with no passes did not name the custom-chain advisory as not run")
            return 1
        (other / "docs/reviews").mkdir(parents=True)
        for path in (first, second):
            (other / "docs/reviews" / path.name).write_bytes(path.read_bytes())
        advice: list[str] = []
        advise_custom_chains(advice, other)
        if advice:
            print(f"WRONG: another tree's custom passes were advised against this tree's history, {advice}")
            return 1
    return 0


# A bibliography the standing plants rewrite for their run, restored byte for byte afterwards.
STANDING_BIBLIOGRAPHY = (
    "# Bibliography\n\nPlanted for the selftest.\n\nEvidence floor: {floor}\n\n"
    "- **planted9999**: Planted, P. 9999. A work entered by the selftest and removed\n"
    "  after it. Source: {standing}.\n"
)


def prove_standing_plants() -> int:
    """An entry without a standing and an illegal floor are reported; a claim below the floor is advised until its threats name the key; a stale preprint check is advised until it moves."""
    bibliography = ROOT / "docs/BIBLIOGRAPHY.md"
    original = bibliography.read_bytes() if bibliography.exists() else None
    claim = ROOT / "docs/claims" / f"{free_number(ROOT / 'docs/claims', 900)}-planted-standing-claim.md"
    failures = 0
    try:
        bibliography.write_text(STANDING_BIBLIOGRAPHY.format(floor="gossip", standing="reviewed").replace(" Source: reviewed.", ""), encoding="utf-8")
        problems, _ = run(ROOT)
        failures += expect_finding(problems, "closes with no standing", "an entry without a standing")
        failures += expect_finding(problems, "is not one of", "an illegal evidence floor")
        bibliography.write_text(STANDING_BIBLIOGRAPHY.format(floor="reviewed", standing="grey, second tier"), encoding="utf-8")
        claim.write_text(SHALLOW_CLAIM.format(num=claim.name[:4], threats="- None named."), encoding="utf-8")
        failures += expect_standing_advice(claim.name, "below the floor", True, "a claim resting on a work below the floor was not advised")
        claim.write_text(SHALLOW_CLAIM.format(num=claim.name[:4], threats="- Standing. A blog [planted9999]."), encoding="utf-8")
        failures += expect_standing_advice(claim.name, "below the floor", False, "a claim whose threats name the key was still advised")
        bibliography.write_text(STANDING_BIBLIOGRAPHY.format(floor="retracted", standing="reviewed"), encoding="utf-8")
        failures += expect_finding(run(ROOT)[0], "is not one of", "a retracted floor")
        bibliography.write_text(STANDING_BIBLIOGRAPHY.format(floor="reviewed", standing="retracted, noticed 2026-01-01"), encoding="utf-8")
        claim.write_text(SHALLOW_CLAIM.format(num=claim.name[:4], threats="- None named."), encoding="utf-8")
        failures += expect_standing_advice(claim.name, "retracted since it was entered", True, "a claim resting on a retracted work was not advised")
        bibliography.write_text(STANDING_BIBLIOGRAPHY.format(floor="reviewed", standing="retracted, noticed 2026-01-01").replace("Evidence floor: reviewed\n\n", ""), encoding="utf-8")
        failures += expect_standing_advice(claim.name, "retracted since it was entered", True, "a claim resting on a retracted work was not advised without a floor")
        claim.write_text(SHALLOW_CLAIM.format(num=claim.name[:4], threats="- Retraction. Withdrawn [planted9999]."), encoding="utf-8")
        failures += expect_standing_advice(claim.name, "retracted since it was entered", False, "a claim whose threats name the retracted key was still advised")
        bibliography.write_text(STANDING_BIBLIOGRAPHY.format(floor="reviewed", standing="preprint, checked 2020-01-01"), encoding="utf-8")
        failures += expect_standing_advice("planted9999", "past the", True, "a preprint checked years ago was not advised")
        today = datetime.now(UTC).date().isoformat()
        bibliography.write_text(STANDING_BIBLIOGRAPHY.format(floor="reviewed", standing=f"preprint, checked {today}"), encoding="utf-8")
        failures += expect_standing_advice("planted9999", "past the", False, "a preprint checked today was advised")
    finally:
        claim.unlink(missing_ok=True)
        if original is None:
            bibliography.unlink()
        else:
            bibliography.write_bytes(original)
    return failures


def expect_finding(problems: list[str], needle: str, label: str) -> int:
    """Zero when a finding carries the needle, else one reported failure."""
    if any(needle in p for p in problems):
        return 0
    print(f"WRONG: {label} did not raise {needle!r}")
    return 1


def broken(message: str) -> int:
    """Report one broken rule and count it."""
    print(f"WRONG: {message}")
    return 1


class NotPlanted(Exception):
    """A git write a proof stands on was refused, so the proof has judged nothing; it carries the call, git's exit status and git's own words."""


# The git writes of the proofs that still stand, an index entry or a branch, each under the call that takes
# it back and beside what git said when a proof tried and was refused, empty until then. The proofs end with none.
PLANTED_IN_GIT: dict[tuple[str, ...], str] = {}


def refusal(*args: str, root: Path = ROOT, env: dict[str, str] | None = None) -> str:
    """One git write, never remembered and never read as an answer, which comes back as nothing when git did it and otherwise as the call, its exit status and what git said."""
    done = subprocess.run(["git", *args], cwd=root, env=env, capture_output=True, text=True, encoding="utf-8", errors="replace", check=False)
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


def expect_standing_advice(name: str, needle: str, wanted: bool, wrong: str) -> int:
    """Whether the standing advisories name the record as wanted, one failure otherwise."""
    found = [a for a in run(ROOT)[1] if name in a and needle in a]
    if bool(found) == wanted:
        return 0
    print(f"WRONG: {wrong}, {found}")
    return 1


def prove_movement() -> int:
    """The movement advisory fires for a current claim past its pin and stays quiet for a resting one."""
    mover = moved_evidence_pin()
    if mover is None:
        print("advisory plants skipped: no arrow's evidence paths have moved in this history")
        return 0
    failures = 0
    arrow_name, old_pin = mover
    pinned = f"run at arrows/{arrow_name} at {old_pin}."
    movers: list[tuple[str, str, str, str, bool]] = [
        ("docs/claims/0099-planted-moving.md", "0099", "Supported", pinned, True),
        ("docs/claims/0098-planted-resting.md", "0098", "Stale", pinned, False),
        ("docs/claims/0097-planted-passed.md", "0097", "Superseded by 0099", pinned, False),
    ]
    targets = []
    try:
        for rel, num, status, evidence, _expect in movers:
            target = ROOT / rel
            target.write_text(
                ADVISORY_BODY.format(num=num, status=status, evidence=evidence), encoding="utf-8"
            )
            targets.append(target)
        _, moved_advice = run(ROOT)
        for rel, num, status, _evidence, should_fire in movers:
            fired = any(rel in a for a in moved_advice)
            if fired != should_fire:
                failures += 1
                verb = "did not raise" if should_fire else "wrongly raised"
                print(f"WRONG: plant {rel} ({status}) {verb} the movement advisory")
    finally:
        for target in targets:
            target.unlink()
    return failures + prove_verifications(arrow_name, old_pin, pinned)


def prove_verifications(arrow_name: str, old_pin: str, pinned: str) -> int:
    """A legal verification silences the advisory, a recorded observation is never advised, and an illegal verification is a verdict.

    A verification in the arrow's manifest answers a movement whose figures reproduced, so
    it must silence the advisory; a recorded observation is never advised; a verification
    at a commit history lacks, or older than the pin, or of a claim that is not current,
    is a verdict. The planted claims take numbers the ledger does not use and rest under
    the first question for the run, as a standing claim must, and the manifest's bytes and
    the questions file's are restored afterwards.
    """
    failures = 0
    manifest_path = ROOT / "docs/arrows" / f"{arrow_name}.md"
    original_manifest = manifest_path.read_bytes()
    questions_path = ROOT / QUESTIONS_FILE
    original_questions = questions_path.read_bytes()
    head = git("rev-parse", "HEAD")
    older = git("rev-parse", f"{old_pin}^")
    claims = ROOT / "docs/claims"
    recorded = free_number(claims, 900)
    verified = free_number(claims, int(recorded) + 1)
    absent = free_number(claims, int(verified) + 1)
    verified_claim = claims / f"{verified}-planted-verified.md"
    recorded_claim = claims / f"{recorded}-planted-recorded.md"
    try:
        verified_claim.write_text(ADVISORY_BODY.format(num=verified, status="Supported", evidence=pinned), encoding="utf-8")
        recorded_claim.write_text(
            ADVISORY_BODY.format(
                num=recorded,
                status="Supported",
                evidence=f"Recorded: one paid run, preserved as `docs/QUESTIONS.md`.\n\n{pinned}",
            ),
            encoding="utf-8",
        )
        listing = f"\n- Planted: {recorded}-planted-recorded.md and {verified}-planted-verified.md rest here for the selftest.\n"
        manifest_path.write_bytes(original_manifest.rstrip(b"\n") + f"{listing}- **Verified**: {verified} at {head}.\n".encode())
        questions_path.write_bytes(plant_under_question(original_questions, planted_homes(recorded, verified)))
        verified_problems, verified_advice = run(ROOT)
        if any(verified in a for a in verified_advice):
            failures += 1
            print("WRONG: a claim verified in its manifest at HEAD still raised the movement advisory")
        if any(recorded in a for a in verified_advice):
            failures += 1
            print("WRONG: a recorded observation raised the movement advisory")
        legal_noise = [p for p in verified_problems if verified in p or recorded in p]
        if legal_noise:
            failures += 1
            print(f"WRONG: a legal verification or recorded claim raised {legal_noise[:2]}")
        bad_lines = [
            (f"- **Verified**: {verified} at 0123456789ab.\n", "which is not a commit in this history"),
            (f"- **Verified**: {absent} at {head}.\n", f"verifies {absent}, which is not a current claim pinned to this arrow"),
        ]
        if older:
            bad_lines.append((f"- **Verified**: {verified} at {older}.\n", "which is older than the claim's pin"))
        else:
            print("older-verification plant skipped: the first evidence commit has no parent")
        for line, expect in bad_lines:
            manifest_path.write_bytes(original_manifest.rstrip(b"\n") + (listing + line).encode())
            bad_problems, _ = run(ROOT)
            if not any(expect in p for p in bad_problems):
                failures += 1
                print(f"WRONG: manifest line {line.strip()!r} did not raise {expect!r}")
    finally:
        manifest_path.write_bytes(original_manifest)
        questions_path.write_bytes(original_questions)
        verified_claim.unlink(missing_ok=True)
        recorded_claim.unlink(missing_ok=True)
    return failures


def prove_quiet_move() -> int:
    """A move in an arrow's non-evidence bytes alone raises no movement advisory."""
    quiet_mover = docs_only_moved_pin()
    if quiet_mover is None:
        print("docs-only advisory plant skipped: no arrow has moved in non-evidence bytes alone")
        return 0
    failures = 0
    arrow_name, quiet_pin = quiet_mover
    rel = "docs/claims/0096-planted-quiet.md"
    target = ROOT / rel
    target.write_text(
        ADVISORY_BODY.format(
            num="0096",
            status="Supported",
            evidence=f"run at arrows/{arrow_name} at {quiet_pin}.",
        ),
        encoding="utf-8",
    )
    try:
        _, quiet_advice = run(ROOT)
        if any(rel in a for a in quiet_advice):
            failures += 1
            print(f"WRONG: plant {rel} raised the movement advisory for a docs-only move")
    finally:
        target.unlink()
    return failures


def prove_tracked_plants() -> int:
    """Each plant the tracked-tree checks read raises its finding.

    Checks that read the tracked tree need a plant git can see, so these are added with
    intent-to-add and removed from the index again; nothing reaches a commit.
    """
    failures = 0
    for rel, content, expect in TRACKED_PLANTS:
        target = ROOT / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content, encoding="utf-8")
        try:
            track(rel)
            tracked_problems, _ = run(ROOT)
            if not any(expect in p for p in tracked_problems):
                failures += 1
                print(f"WRONG: tracked plant {rel} did not raise {expect!r}")
        finally:
            untrack(rel)
            target.unlink()
            if target.parent != ROOT and not any(target.parent.iterdir()):
                target.parent.rmdir()
    return failures


def prove_owned_citation_line() -> int:
    """A tracked line carrying a bare record number beside the same number with its owner raises nothing, so a form kept byte for byte is answered by the comment beside it."""
    rel = "docs/PLANTED-OWNED.md"
    target = ROOT / rel
    target.write_text("# Planted\n\nThe wire form is \"decision 0001\", the style's decision 0001, Planted.\n", encoding="utf-8")
    try:
        track(rel)
        noise = [p for p in run(ROOT)[0] if rel in p and "by bare number" in p]
        if not noise:
            return 0
        print(f"WRONG: an owned citation on the same line was reported as bare: {noise}")
        return 1
    finally:
        untrack(rel)
        target.unlink()


# What the proof of the byte rule plants for one run: a document a check reads itself, with the byte on its fourth
# line, and five files the rule leaves alone, one that is no text, one the attributes file declares generated, one in
# the inherited folder, one in an arrow, which the arrow's own audit reads, and one git tracks and the tree no longer
# holds.
FOREIGN = b"A line with the byte \xe9 in it, saved in a one-byte encoding.\n"
BYTE_DOCUMENT, BYTE_DECLARED, BYTE_GONE = "docs/PLANTED-BYTES.md", "docs/PLANTED-DECLARED-BYTES.md", "planted-gone.txt"
BYTE_PLANTS = {
    BYTE_DOCUMENT: b"# Planted\n\nA line.\n" + FOREIGN + b"A last line.\n",
    BYTE_DECLARED: FOREIGN,
    "planted-bytes.bin": b"\0" + FOREIGN,
    "docs/inherited/0001-planted-bytes.md": b"# 0001. Planted\n\n" + FOREIGN,
    "arrows/planted-bytes/notes.txt": FOREIGN,
    BYTE_GONE: FOREIGN,
}


def sweep_plant(rel: str) -> None:
    """Take one planted path out of the index and the tree, with every folder it emptied below the root."""
    untrack(rel)
    folder = (ROOT / rel).parent
    (ROOT / rel).unlink(missing_ok=True)
    while folder != ROOT and folder.exists() and not any(folder.iterdir()):
        folder.rmdir()
        folder = folder.parent


def prove_foreign_bytes() -> int:
    """A tracked document holding a byte outside UTF-8 is named by its file and line while the run reads on to the document's other finding, and a file that is no text, a declared one, an inherited one, an arrow's and one the tree no longer holds are named for no byte; every plant and the declaration leave."""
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
        problems, _ = run(ROOT)
        for needle in (f"{BYTE_DOCUMENT}:4: {FOREIGN_BYTE}", f"{BYTE_DOCUMENT}: not registered in the AGENTS.md index"):
            if not any(needle in p for p in problems):
                failures += broken(f"a tracked document holding a byte outside UTF-8 did not raise {needle!r}")
        named = sorted(p.split(":", 1)[0] for p in problems if FOREIGN_BYTE in p)
        if named != [BYTE_DOCUMENT]:
            failures += broken(f"the byte rule named {named}, where one document alone holds a byte it judges")
    finally:
        for rel in BYTE_PLANTS:
            sweep_plant(rel)
        if original is None:
            attributes.unlink(missing_ok=True)
        else:
            attributes.write_bytes(original)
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
        problems, advice = run(ROOT)
        noise = [p for p in problems if rel in p and "carries" in p]
        noise += [a for a in advice if rel in a and "inflated vocabulary" in a]
        if not noise:
            return 0
        print(f"WRONG: a declared file over the budget was counted or advised: {noise}")
        return 1
    finally:
        untrack(rel)
        target.unlink(missing_ok=True)
        if original is None:
            attributes.unlink(missing_ok=True)
        else:
            attributes.write_bytes(original)


def prove_record_dashes() -> int:
    """A record over the budget born in this working tree is judged; one born before the rule arrived is left to history, so the rehearsal proves that half."""
    decisions = ROOT / "docs/decisions"
    rel = f"docs/decisions/{free_number(decisions, 900)}-planted-dashes.md"
    target = ROOT / rel
    target.write_text(f"# {rel[15:19]}. Planted dashes\n\nStatus: Accepted\nDate: 2026-01-01\n\n\u2014 \u2014 \u2014\n", encoding="utf-8")
    try:
        track(rel)
        if any(f"{rel} carries 3 em dashes; the budget is {EM_DASH_BUDGET} per file" in p for p in run(ROOT)[0]):
            return 0
        print(f"WRONG: a record over the budget born now, {rel}, raised nothing")
        return 1
    finally:
        untrack(rel)
        target.unlink(missing_ok=True)


def prove_inherited_record() -> int:
    """A legal inherited record, in a registered inherited folder, passes.

    A project built from this template carries the template's records in an inherited folder,
    numbered and registered by one row, so a legal one must PASS. In such a project the folder
    is full, the row exists, and the low numbers are taken, so the plant builds only what the
    tree lacks, takes the lowest free number, and removes only what it built.
    """
    failures = 0
    agents_path = ROOT / "AGENTS.md"
    original_agents = agents_path.read_bytes()
    inherited_dir = ROOT / "docs/inherited"
    inherited_existed = inherited_dir.exists()
    inherited_dir.mkdir(exist_ok=True)
    taken = {p.name[:4] for p in inherited_dir.glob("*.md")}
    free = next(f"{n:04d}" for n in range(1, 10000) if f"{n:04d}" not in taken)
    inherited_rel = f"docs/inherited/{free}-planted-inherited.md"
    inherited = ROOT / inherited_rel
    inherited.write_text(
        f"# {free}. Planted inherited\n\nStatus: Accepted\nDate: 2026-01-01\n\n"
        "## Context\n\nx.\n\n## Decision\n\nx.\n\n## Consequences\n\nx.\n",
        encoding="utf-8",
    )
    row = b"| [docs/inherited/](docs/inherited/) | Planted: the style's records, carried whole. |\n"
    try:
        track(inherited_rel)
        if "(docs/inherited/)" not in index_rows(original_agents.decode("utf-8")):
            agents_path.write_bytes(original_agents.replace(b"| [docs/decisions/](docs/decisions/)", row + b"| [docs/decisions/](docs/decisions/)", 1))
        # The disposition check reads this plant as a record gained by a re-alignment, which its
        # own proof plants a citing record for, and the alignment rule reads it as a file no
        # alignment brought, which its own proof plants; here the plant proves the folder's legality alone.
        inherited_problems = [p for p in run(ROOT)[0] if "cited by no record" not in p and DRIFTED not in p]
        if any("inherited" in p for p in inherited_problems):
            failures += 1
            print(f"WRONG: a legal inherited record raised {[p for p in inherited_problems if 'inherited' in p][:2]}")
    finally:
        agents_path.write_bytes(original_agents)
        untrack(inherited_rel)
        inherited.unlink()
        if not inherited_existed:
            inherited_dir.rmdir()
    return failures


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
        problems, advice = run(ROOT)
        for offset, (row, needle) in enumerate(INVARIANT_PLANTS):
            where = f"docs/INVARIANTS.md:{separator + 2 + offset}:"
            if needle is not None:
                if not any(needle in p for p in problems if p.startswith(where)):
                    failures += 1
                    print(f"WRONG: invariant plant {row!r} did not raise {needle!r}")
            elif any(p.startswith(where) for p in problems):
                failures += 1
                print(f"WRONG: the legal invariant row {row!r} was reported")
        if not any("held by review alone" in a for a in advice):
            failures += 1
            print("WRONG: the review row was not advised")
        ledger.write_bytes("\n".join(line for line in lines if line != INVARIANTS_HEADER).encode("utf-8"))
        failures += expect_finding(run(ROOT)[0], f"docs/INVARIANTS.md: no table under the header {INVARIANTS_HEADER}", "a ledger without its header")
    finally:
        ledger.write_bytes(original)
    return failures


# The proof's repository keeps its project in a folder, as a seat is kept in its family's, so the workflows read
# are the ones at the repository's top and never the project's own. Each folder under its arrows folder is an
# arrow, a project kept inside that project. The workflows name five of them in the ways a step can and brush
# past the rest.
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
        plants = workflow_plants("arrows/") | {f"seat/arrows/{name}/README.md": "# Planted\n" for name in (*WORKFLOW_NAMED, *WORKFLOW_UNNAMED)}
        # A file that stands in the arrows folder itself is no arrow, and no workflow is asked to name it.
        plants["seat/arrows/notes.md"] = "# No arrow\n"
        for rel, text in plants.items():
            (top / rel).parent.mkdir(parents=True, exist_ok=True)
            (top / rel).write_bytes(text.encode())
        (top / "seat" / AUDIT_HOME).parent.mkdir(parents=True, exist_ok=True)
        (top / "seat" / AUDIT_HOME).write_bytes(Path(__file__).read_bytes())
        fixture_git(top, "add", "-A")
        fixture_git(top, "-c", "user.name=selftest", "-c", "user.email=selftest@example.invalid", "-c", "commit.gpgsign=false", "commit", "-q", "-m", "fixture")
        # The interpreter is this one and the script is this file's own copy.
        done = subprocess.run([sys.executable, AUDIT_HOME], cwd=top / "seat", env=fixture_env(), capture_output=True, text=True, encoding="utf-8", errors="replace", check=False)
    named = sorted(line.split("/: ", 1)[0].removeprefix("arrows/") for line in done.stdout.splitlines() if UNNAMED in line)
    if named == sorted(WORKFLOW_UNNAMED):
        return 0
    return broken(f"of the projects kept in the proof's repository the audit named {named or done.stderr.strip()[-200:]} as ones no workflow names, where {sorted(WORKFLOW_UNNAMED)} are")


def prove_upstream_plants() -> int:
    """A legal UPSTREAM.md passes and each rule of its schema fires.

    A project built from this template carries an UPSTREAM.md of the same kind as STATE.md, so a
    legal one must PASS and each rule of its schema must fire. The project's own file and row
    are kept and written back, because the plant borrows the path rather than owning it.
    """
    failures = 0
    agents_path = ROOT / "AGENTS.md"
    original_agents = agents_path.read_bytes()
    upstream = ROOT / "docs/UPSTREAM.md"
    original_upstream = upstream.read_bytes() if upstream.exists() else None
    upstream_row = b"| [docs/UPSTREAM.md](docs/UPSTREAM.md) | Planted: what this project has for its style. |\n"
    head_text = "# Upstream\n\nAligned to Planted at 0123456789ab.\n\nEvery entry is a lead, not a verdict.\n\n## Open\n\n"
    today_stamp = datetime.now(UTC).date().isoformat()
    parts = (
        "**What it is.** x.\n\n**How the work surfaced it.** x.\n\n"
        "**Why it is believed better.** x.\n\n**Records checked.** None.\n"
    )
    ticked = head_text.replace("at 0123456789ab.", "at `0123456789ab`.")
    at_host = head_text.replace("at 0123456789ab.", "at the host's own commit.")
    upstream_plants: list[tuple[str, str | None]] = [
        (head_text + "Nothing open.\n", None),
        ("# Upstream\n\nEvery entry is a lead, not a verdict.\n\n## Open\n\nNothing open.\n", "no Aligned line"),
        (head_text + f"### {today_stamp} Planted entry\n\nKind: defect\nPin: 0123456789ab\n\n" + parts, None),
        (head_text + "### 2026-01-01 Planted entry\n\nKind: defect\nPin: 0123456789ab\n\n" + parts, "past the 90-day horizon"),
        (head_text + f"### {today_stamp} Planted entry\n\nPin: 0123456789ab\n\n" + parts, "no Kind line"),
        (head_text + f"### {today_stamp} Planted entry\n\nKind: defect\n\n" + parts, "no Pin line"),
        (head_text + f"### {today_stamp} Planted entry\n\nKind: defect\nPin: ba9876543210\n\n" + parts, "pinned at ba9876543210 while the file is aligned at 0123456789ab"),
        (head_text + f"### {today_stamp} Planted entry\n\nKind: defect\nPin: 0123456f\n\n" + parts, "pinned at 0123456f while the file is aligned at 0123456789ab"),
        (ticked + f"### {today_stamp} Planted entry\n\nKind: defect\nPin: ba9876543210\n\n" + parts, "pinned at ba9876543210 while the file is aligned at 0123456789ab"),
        (head_text + f"### {today_stamp} Planted entry\n\nKind: defect\nPin: 0123456\n\n" + parts, None),
        (head_text + f"### {today_stamp} Planted entry\n\nKind: defect\nPin: 0123456789abcdef\n\n" + parts, None),
        (ticked + f"### {today_stamp} Planted entry\n\nKind: defect\nPin: 0123456789ab\n\n" + parts, None),
        (at_host + f"### {today_stamp} Planted entry\n\nKind: defect\nPin: 0123456789ab\n\n" + parts, None),
        (head_text + f"Nothing open.\n\n### {today_stamp} Planted entry\n\nKind: defect\nPin: 0123456789ab\n\n" + parts, "beside open entries"),
        (head_text + f"### {today_stamp} Planted entry\n\nKind: defect\nPin: 0123456789ab\n\n" + parts.replace("**What it is.** x.", "**What it is.** x, as https://example.invalid/private shows."), "an address, a URL, an email or an absolute path"),
        (head_text + f"### {today_stamp} Planted entry\n\nKind: defect\nPin: 0123456789ab\n\n" + parts.replace("**What it is.** x.", "**What it is.** x, in /home/someone/project/app."), "an address, a URL, an email or an absolute path"),
        (head_text + f"### {today_stamp} Planted entry\n\nKind: defect\nPin: 0123456789ab\n\n" + parts.replace("**What it is.** x.", "**What it is.** x, write to someone@example.invalid for the rest."), "an address, a URL, an email or an absolute path"),
        (head_text + f"### {today_stamp} Planted entry\n\nKind: defect\nPin: 0123456789ab\n\n" + parts.replace("**What it is.** x.", "**What it is.** x, write to someone@163.invalid for the rest."), "an address, a URL, an email or an absolute path"),
        (head_text + f"### {today_stamp} Planted entry\n\nKind: defect\nPin: 0123456789ab\n\n" + parts.replace("**What it is.** x.", "**What it is.** x, as esbuild@0.28.1 and @tanstack/react-query@5.105.3 in the manifest show."), None),
        (head_text + f"### {today_stamp} Planted entry\n\nKind: defect\nPin: 0123456789ab\n\n" + parts.replace("**What it is.** x.", "**What it is.** x, as some-tool@1.4.b in the lock shows."), None),
        (head_text + f"### {today_stamp} Planted entry\n\nKind: defect\nPin: 0123456789ab\n\n" + parts.replace("**What it is.** x.", "**What it is.** x, as some-tool@1.4.beta2 in the lock shows."), None),
        (head_text + f"### {today_stamp} Planted entry\n\nKind: defect\nPin: 0123456789ab\n\n" + parts.replace("**What it is.** x.", "**What it is.** x, as some-tool@1.4.rc-1 in the lock shows."), None),
        (head_text + f"### {today_stamp} Planted entry\n\nKind: defect\nPin: 0123456789ab\n\n" + parts.replace("**What it is.** x.", "**What it is.** x, write to someone@example.zz for the rest."), "an address, a URL, an email or an absolute path"),
        (head_text + f"### {today_stamp} Planted entry\n\nKind: defect\nPin: 0123456789ab\n\n" + parts.replace("**What it is.** x.", "**What it is.** x, in C:\\Users\\someone\\project."), "an address, a URL, an email or an absolute path"),
        (head_text + f"### {today_stamp} Planted entry\n\nKind: defect\nPin: 0123456789ab\n\n" + parts.replace("**What it is.** x.", "**What it is.** x, in /Volumes/shared/project/app."), "an address, a URL, an email or an absolute path"),
        (head_text + f"### {today_stamp} Planted entry\n\nKind: defect\nPin: 0123456789ab\n\n" + parts.replace("**What it is.** x.", "**What it is.** x, in /media/someone/disk/project."), "an address, a URL, an email or an absolute path"),
    ]
    try:
        if "(docs/UPSTREAM.md)" not in index_rows(original_agents.decode("utf-8")):
            agents_path.write_bytes(original_agents.replace(b"| [docs/decisions/](docs/decisions/)", upstream_row + b"| [docs/decisions/](docs/decisions/)", 1))
        for upstream_text, upstream_expect in upstream_plants:
            upstream.write_text(upstream_text, encoding="utf-8")
            upstream_problems, _ = run(ROOT)
            hits = [p for p in upstream_problems if "UPSTREAM" in p]
            if upstream_expect is None and hits:
                failures += 1
                print(f"WRONG: a legal UPSTREAM.md raised {hits[:2]}")
            if upstream_expect is not None and not any(upstream_expect in p for p in hits):
                failures += 1
                print(f"WRONG: an UPSTREAM.md plant did not raise {upstream_expect!r}")
    finally:
        agents_path.write_bytes(original_agents)
        if original_upstream is None:
            upstream.unlink(missing_ok=True)
        else:
            upstream.write_bytes(original_upstream)
    return failures


def prove_figure_pair() -> int:
    """Two claims quoting one figure at one pin with different values are reported."""
    failures = 0
    pair = [
        ("docs/claims/0094-planted-figure-a.md", "0094", "5.000"),
        ("docs/claims/0093-planted-figure-b.md", "0093", "6.000"),
    ]
    written = []
    try:
        for rel, num, value in pair:
            target = ROOT / rel
            target.write_text(
                f"# {num}. Planted figure\n\nStatus: Supported\nDate: 2026-01-01\n\n## Claim\n\nx.\n\n"
                f"## Evidence\n\nrun at arrows/planted at 0123456789ab.\n\nfigure drift: {value}\n\n## Threats\n\n- None named.\n",
                encoding="utf-8",
            )
            written.append(target)
        figure_problems, _ = run(ROOT)
        if not any("two records quote different values" in p for p in figure_problems):
            failures += 1
            print("WRONG: two claims quoting different values for one figure at one pin raised nothing")
    finally:
        for target in written:
            target.unlink()
    return failures


def prove_citation_plant() -> int:
    """A record cited without its title is reported, and the same citation with the title passes."""
    claim = ROOT / "docs/claims/0089-planted-cited.md"
    cited = ROOT / "docs/PLANTED.md"
    claim.write_text(
        "# 0089. Planted cited claim\n\nStatus: Conjecture\nDate: 2026-01-01\n\n## Claim\n\nx.\n\n"
        "## Evidence\n\nNone.\n\n## Threats\n\n- None named.\n",
        encoding="utf-8",
    )
    failures = 0
    try:
        cited.write_text("# Planted\n\nSee [claim 0089](claims/0089-planted-cited.md) in passing.\n", encoding="utf-8")
        problems, _ = run(ROOT)
        if not any("cites 0089 without its title" in p for p in problems):
            failures += 1
            print("WRONG: a claim cited without its title raised nothing")
        cited.write_text("# Planted\n\nSee [claim 0089, Planted cited claim](claims/0089-planted-cited.md) in passing.\n", encoding="utf-8")
        titled, _ = run(ROOT)
        if any("without its title" in p for p in titled):
            failures += 1
            print("WRONG: a citation carrying the claim's title was reported as bare")
    finally:
        cited.unlink(missing_ok=True)
        claim.unlink(missing_ok=True)
    return failures


# Text shaped like a key and outside the form, one way each, and text the check must leave alone.
KEY_FORM_PLANTS = (
    ("a word after the year", "It cites [planted9999word] here.", "[planted9999word] reads as a key"),
    ("a second letter after the year", "It cites [planted9999ab] here.", "[planted9999ab] reads as a key"),
    ("a capital in the name", "It cites [Planted9999] here.", "[Planted9999] reads as a key"),
    ("a hyphen in the name", "It cites [planted-author9999] here.", "[planted-author9999] reads as a key"),
    ("a word after a standard's year", "It cites [planted754-2019draft] here.", "[planted754-2019draft] reads as a key"),
    ("a hyphen after the year", "It cites [planted9999-draft] here.", "[planted9999-draft] reads as a key"),
)
KEY_FORM_LEGAL = (
    ("a key of the form", "It cites [planted9999] here."),
    ("a key with its one letter", "It cites [planted9999a] here."),
    ("a standard's designation", "It cites [planted754-2019] here."),
    ("a mention in backticks", "It names `[planted9999word]` as a shape."),
    ("a bracket that opens a link", "See [planted9999word](STATE.md) for it."),
    ("a bracket that holds no year", "An aside [sic] and a range [a1, b2] stand here."),
)
BIBLIOGRAPHY_BULLETS = (
    ("a key with a word after its year", "- **planted9999word**: Planted, P. 9999. A work. Source: reviewed.", True),
    ("a key with a capital", "- **Planted9999**: Planted, P. 9999. A work. Source: reviewed.", True),
    ("a key that is not in bold", "- planted9999: Planted, P. 9999. A work. Source: reviewed.", True),
    ("a bold key with no colon", "- **planted9999** Planted, P. 9999. A work. Source: reviewed.", True),
    ("a bullet that is prose", "- A note the file keeps at its margin.", True),
    ("a legal entry", "- **planted9999**: Planted, P. 9999. A work. Source: reviewed.", False),
    ("a legal entry with a bullet under it", "- **planted9999**: Planted, P. 9999. A work.\n  - Read in part. Source: reviewed.", False),
)


def prove_key_form() -> int:
    """Each way a key leaves the form is named, in prose and in the bibliography, what stands inside the form or cites nothing is left alone, and a record older than the rule is passed over."""
    failures = 0
    with tempfile.TemporaryDirectory() as scratch:
        root = Path(scratch)
        (root / "docs/claims").mkdir(parents=True)
        for name, prose, needle in KEY_FORM_PLANTS:
            for rel in ("README.md", "docs/claims/0001-planted.md"):
                (root / rel).write_text(f"# Planted\n\n{prose}\n", encoding="utf-8")
                problems: list[str] = []
                check_key_form(problems, root)
                failures += expect_finding(problems, f"{rel}: {needle}", f"{name} in {rel}")
                (root / rel).unlink()
        for name, prose in KEY_FORM_LEGAL:
            (root / "README.md").write_text(f"# Planted\n\n{prose}\n", encoding="utf-8")
            problems = []
            check_key_form(problems, root)
            if problems:
                failures += 1
                print(f"WRONG: {name} was named as a key outside the form: {problems[:1]}")
        (root / "README.md").write_text("# Planted\n\nIt cites [planted9999word] here, and [planted9999word] again.\n", encoding="utf-8")
        problems = []
        check_key_form(problems, root)
        if len(problems) != 1:
            failures += 1
            print(f"WRONG: one key outside the form written twice in a document was named {len(problems)} times")
        (root / "README.md").unlink()
        for name, bullet, named in BIBLIOGRAPHY_BULLETS:
            (root / "docs/BIBLIOGRAPHY.md").write_text(f"# Bibliography\n\nPlanted.\n\n{bullet}\n", encoding="utf-8")
            problems = []
            check_bibliography(problems, root)
            found = [p.split(": ", 1)[0] for p in problems if "a bullet at the margin that is no entry" in p]
            if found != (["docs/BIBLIOGRAPHY.md:5"] if named else []):
                failures += 1
                print(f"WRONG: {name} in the bibliography was {'named at ' + ', '.join(found) if found else 'passed'}")
    return failures + prove_key_form_wiring() + prove_key_form_arrival()


def prove_key_form_wiring() -> int:
    """A whole run names a key outside the form in a claim written now, so the check is one the audit runs."""
    claim = ROOT / "docs/claims" / f"{free_number(ROOT / 'docs/claims', 900)}-planted-key-form.md"
    claim.write_text(
        f"# {claim.name[:4]}. Planted key form\n\nStatus: Conjecture\nDate: 2026-01-01\n\n## Claim\n\nIt cites [planted9999word] here.\n\n"
        "## Evidence\n\nNone.\n\n## Threats\n\n- None named.\n",
        encoding="utf-8",
    )
    try:
        return expect_finding(run(ROOT)[0], f"docs/claims/{claim.name}: [planted9999word] reads as a key", "a key outside the form in a claim written now")
    finally:
        claim.unlink(missing_ok=True)


def prove_key_form_arrival() -> int:
    """A living document in history is held to the form whatever its age, and a record born before the rule arrived is passed over, since it admits no edit; a tree with no such record says so."""
    arrival = first_commit(KEY_FORM_SCOPE, "scripts/audit_inquiry.py")
    added = added_commits("docs")
    living = next(rel for rel in living_documents(ROOT) if rel in added)
    failures = expect_key_form(living, True, "a living document in history was not held to the key form")
    older = [rel for rel in sorted(added) if rel.startswith("docs/decisions/") and (ROOT / rel).is_file() and not bound_from_arrival(added[rel], arrival)]
    if not older:
        print("key form arrival case skipped: no record in this tree is older than the rule")
        return failures
    return failures + expect_key_form(older[0], False, "a record older than the rule was held to the key form")


def expect_key_form(rel: str, named: bool, wrong: str) -> int:
    """Zero when text outside the form, appended to one tracked document for one reading, is named or passed over as wanted; the bytes come back."""
    target = ROOT / rel
    original = target.read_bytes()
    try:
        target.write_bytes(original + b"\nIt cites [planted9999word] here.\n")
        problems: list[str] = []
        check_key_form(problems, ROOT)
    finally:
        target.write_bytes(original)
    if named == any(f"{rel}: [planted9999word] reads as a key" in p for p in problems):
        return 0
    print(f"WRONG: {wrong}, in {rel}")
    return 1


def prove_dense_plant() -> int:
    """A prose paragraph naming eight references is advised, and the same eight names as a list are not."""
    names = [f"`planted_{n}`" for n in range(DENSE_PARAGRAPH)]
    planted = ROOT / "docs/PLANTED.md"
    failures = 0
    # The tree may carry dense paragraphs of its own, so the plant is judged by what it adds.
    before = len(run(ROOT)[1])
    try:
        planted.write_text(f"# Planted\n\nThe planted paragraph names {', '.join(names)} in one breath.\n", encoding="utf-8")
        added = [a for a in run(ROOT)[1] if f"names {DENSE_PARAGRAPH} references" in a and "docs/PLANTED.md" in a]
        if len(run(ROOT)[1]) != before + 1 or not added:
            failures += 1
            print("WRONG: a prose paragraph naming eight references raised no advice of its own")
        planted.write_text("# Planted\n\n" + "".join(f"- {name}\n" for name in names), encoding="utf-8")
        if len(run(ROOT)[1]) != before:
            failures += 1
            print("WRONG: a list of eight names was advised as a dense paragraph")
    finally:
        planted.unlink(missing_ok=True)
    return failures


def prove_duplicate_numbers() -> int:
    """Two records sharing one number in a folder are reported, naming both."""
    twins = [ROOT / "docs/claims/0090-planted-twin-a.md", ROOT / "docs/claims/0090-planted-twin-b.md"]
    try:
        for twin in twins:
            twin.write_text(
                f"# 0090. {twin.stem[5:]}\n\nStatus: Conjecture\nDate: 2026-01-01\n\n## Claim\n\nx.\n\n"
                "## Evidence\n\nNone.\n\n## Threats\n\n- None named.\n",
                encoding="utf-8",
            )
        twin_problems, _ = run(ROOT)
        if not any("share the number 0090" in p for p in twin_problems):
            print("WRONG: two claims sharing the number 0090 raised nothing")
            return 1
    finally:
        for twin in twins:
            twin.unlink(missing_ok=True)
    return 0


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


def prove_immutability() -> int:
    """A body edit to an accepted record fails and a Status flip alone passes.

    Immutability is a fact about a record's history, so this is the one plant that cannot
    build its subject; it selects the lowest-numbered accepted record of the project's own
    that the last commit holds, by those properties and never by a number written here,
    because a project that kept its numbers after the inherited ones has no 0001.
    """
    record = accepted_record()
    if record is None:
        print("immutability plants skipped: the last commit holds no accepted record of this project's own to plant on")
        return 0
    failures = 0
    original = record.read_bytes()
    try:
        record.write_bytes(original + b"\nplanted body edit\n")
        edited_problems, _ = run(ROOT)
        if not any("edited beyond its Status line" in p for p in edited_problems):
            failures += 1
            print(f"WRONG: a body edit to {record.name} raised nothing")
        record.write_bytes(original.replace(b"Status: Accepted", b"Status: Superseded by 0099", 1))
        flipped_problems, _ = run(ROOT)
        if any("edited beyond its Status line" in p for p in flipped_problems):
            failures += 1
            print(f"WRONG: a Status flip on {record.name} was reported as an illegal edit")
    finally:
        record.write_bytes(original)
    return failures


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
        if any("edited beyond its Status line" in p for p in run(ROOT)[0]):
            return 0
        print(f"WRONG: a bullet edit to {record.name} raised nothing")
        return 1
    finally:
        record.write_bytes(original)


def prove_ignored_path() -> int:
    """A living document naming an ignored path under a folder that exists on this machine raises nothing."""
    agents = ROOT / "AGENTS.md"
    settings = ROOT / ".claude"
    created = not settings.exists()
    if created:
        settings.mkdir()
    original = agents.read_bytes()
    try:
        agents.write_bytes(original + b"\nNames `.claude/worktrees/` in passing.\n")
        if any("`.claude/worktrees/`" in p for p in run(ROOT)[0]):
            print("WRONG: an ignored path under a folder that exists on this machine was reported as one that does not exist")
            return 1
        return 0
    finally:
        agents.write_bytes(original)
        if created:
            settings.rmdir()


def prove_returned_ignore() -> int:
    """With the ignore file carrying carriage returns and a blank line, a folder the tree lacks is still reported where a living document names it with its slash and where a claim records it, a folder and a file that file covers are still left alone, and the two folders are told apart when git is asked in one call; every file comes back."""
    agents, ignore, claims = ROOT / "AGENTS.md", ROOT / ".gitignore", ROOT / "docs/claims"
    if not agents.exists() or not ignore.exists():
        print("returned ignore plant skipped: no AGENTS.md or no .gitignore in this tree")
        return 0
    number = free_number(claims, 930)
    claim = claims / f"{number}-planted-returned.md"
    original, kept = agents.read_bytes(), ignore.read_bytes()
    planted = kept.decode("utf-8").replace("\r\n", "\n").rstrip("\n") + "\n\n# Planted\ndocs/planted-covered/\ndocs/planted-covered.json\n\n"
    try:
        ignore.write_bytes(planted.replace("\n", "\r\n").encode("utf-8"))
        agents.write_bytes(original + b"\nNames `docs/planted-ghost/`, `docs/planted-covered/` and `docs/planted-covered.json` in passing.\n")
        claim.write_text(ADVISORY_BODY.format(num=number, status="Supported", evidence="Recorded: one paid run, preserved as `docs/planted-ghost-runs/`."), encoding="utf-8")
        problems = run(ROOT)[0]
        failures = expect_finding(problems, "names `docs/planted-ghost/`, which does not exist", "a folder the tree lacks, named under an ignore file with carriage returns")
        failures += expect_finding(problems, "recorded evidence names `docs/planted-ghost-runs/`, which the tree does not hold", "a folder the tree lacks, recorded under an ignore file with carriage returns")
        if any("planted-covered" in p for p in problems):
            failures += 1
            print("WRONG: a path the ignore file covers was reported under an ignore file with carriage returns")
        if ignored_many(["docs/planted-covered/", "docs/planted-ghost/"], ROOT) != {"docs/planted-covered/"}:
            failures += 1
            print("WRONG: asked in one call under an ignore file with carriage returns, a folder that file covers and a folder the tree lacks were not told apart")
        return failures
    finally:
        ignore.write_bytes(kept)
        agents.write_bytes(original)
        claim.unlink(missing_ok=True)


def prove_edition_halves() -> int:
    """The editions document, carried into a tree that holds the overlay alone and into one that holds the withheld list alone, names no path either tree lacks, while a path planted into it that both lack is reported."""
    document = ROOT / "docs/EDITIONS.md"
    if not document.exists():
        print("edition halves plant skipped: no docs/EDITIONS.md in this tree")
        return 0
    failures = 0
    ghost = "`edition/planted-ghost.txt`"
    with tempfile.TemporaryDirectory() as scratch:
        for shape, kept in (("the overlay alone", "edition/overlay/.github/workflows/ci.yml"), ("the withheld list alone", "edition/withheld.txt")):
            root = Path(scratch) / shape.replace(" ", "-")
            (root / kept).parent.mkdir(parents=True)
            (root / kept).write_bytes(b"")
            (root / "docs").mkdir()
            (root / "docs/EDITIONS.md").write_bytes(document.read_bytes() + f"\nNames {ghost} in passing.\n".encode())
            problems: list[str] = []
            check_references(problems, root)
            lacked = [p for p in problems if p.startswith("docs/EDITIONS.md:") and "which does not exist" in p]
            if not any(ghost in p for p in lacked):
                failures += broken(f"in a tree that holds {shape}, a path the tree lacks was planted in the editions document and not reported")
            if any(ghost not in p for p in lacked):
                failures += broken(f"in a tree that holds {shape}, the editions document names what the tree lacks: {[p for p in lacked if ghost not in p]}")
    return failures


def prove_manifest_edit() -> int:
    """An edit to an arrow manifest's own words passes, because a manifest is a living document and never a record."""
    manifests = sorted((ROOT / "docs/arrows").glob("*.md")) if (ROOT / "docs/arrows").exists() else []
    if not manifests:
        print("manifest edit plant skipped: no arrow manifest in this tree")
        return 0
    manifest = manifests[0]
    original = manifest.read_bytes()
    try:
        first, _, rest = original.decode("utf-8").partition("\n")
        manifest.write_bytes(f"{first} planted\n{rest}".encode())
        problems, _ = run(ROOT)
        if any(f"docs/arrows/{manifest.name}: edited beyond its Status line" in p for p in problems):
            print(f"WRONG: an edit to the manifest {manifest.name} was reported as an illegal edit to a record")
            return 1
    finally:
        manifest.write_bytes(original)
    return 0


def state_variants() -> list[tuple[str, str, str]]:
    """Each STATE.md plant made through a whole run, as a replacement pair and the finding it raises."""
    six = "".join(f"- Planted in-flight work {n} ({datetime.now(UTC).date().isoformat()})\n" for n in range(6))
    return [
        ("## Next", "## Queue", "not the four the schema fixes"),
        ("## Blocked\n", "## Blocked\n\n- Planted stale blocked work (2025-01-01)\n", f"against the {HORIZON_DAYS}-day horizon of Blocked"),
        ("## Now\n", "## Now\n\n" + six, f"entries against the cap of {NOW_CAP}"),
    ]


def prove_state_plants() -> int:
    """The state file's checks fire through a whole run on the tree's own file, and the file comes back."""
    state = ROOT / "STATE.md"
    if not state.exists():
        print("STATE plants skipped: no STATE.md in this tree")
        return 0
    failures = 0
    original = state.read_bytes()
    text = original.decode("utf-8").replace("\r\n", "\n")
    for old, new, needle in state_variants():
        if old not in text:
            print(f"WRONG: STATE.md lacks {old!r}, so its plant cannot be placed")
            failures += 1
            continue
        state.write_bytes(text.replace(old, new, 1).encode("utf-8"))
        try:
            problems, _ = run(ROOT)
        finally:
            state.write_bytes(original)
        if not any(needle in p for p in problems):
            print(f"WRONG: the STATE plant {needle!r} did not raise it")
            failures += 1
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
    today = datetime.now(UTC).date()
    binding = first_commit(STATE_AGE_SCOPE, "scripts/audit_inquiry.py")
    failures = 0
    for name, planted, needle in state_point_plants(today):
        problems: list[str] = []
        check_state_text(problems, planted, binding, today)
        if needle is not None and not any(needle in p for p in problems):
            print(f"WRONG: the STATE point plant {name} did not raise {needle!r}")
            failures += 1
        elif needle is None and problems:
            print(f"WRONG: the legal STATE file {name} raised {problems[:2]}")
            failures += 1
    return failures


def fixture_env(**extra: str) -> dict[str, str]:
    """The environment without a variable that names another repository, so a tree of a proof's own making answers for itself."""
    return {name: value for name, value in os.environ.items() if not name.startswith("GIT_")} | extra


def fixture_git(root: Path, *args: str, day: date | None = None) -> None:
    """One git call in a tree of a proof's own making, a commit dated at noon of the day given, by the clock the audit reads; a refusal stops the proof in git's own words."""
    dated = {} if day is None else dict.fromkeys(("GIT_AUTHOR_DATE", "GIT_COMMITTER_DATE"), f"{day.isoformat()}T12:00:00+0000")
    said = refusal(*args, root=root, env=fixture_env(**dated))
    if said:
        raise NotPlanted(said)


# The entries the queue-age proof plants, each beside the empty line of the section it takes the place of.
AGED_NEXT = ("- Nothing queued.", "- Planted queued work that stands")
AGED_DEFERRED = ("- Nothing deferred.", "- Planted deferred work a day short")
AGED_NOW = ("- Nothing in flight.", "- Planted in-flight work that stands")
AUDIT_HOME = "scripts/audit_inquiry.py"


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
        done = subprocess.run([sys.executable, AUDIT_HOME], cwd=root, env=fixture_env(), capture_output=True, text=True, encoding="utf-8", errors="replace", check=False)
    return [line for line in done.stdout.splitlines() if "has stood unchanged" in line]


def prove_queue_firing() -> int:
    """A queued entry a day past two horizons is named, while a deferred one a day short and one in flight are not, and an entry older than the rule is counted from the rule's arrival."""
    today = datetime.now(UTC).date()
    two = HORIZON_DAYS * 2
    stood = aged_findings([(two * 2, True, ()), (two + 1, False, (AGED_NEXT, AGED_NOW)), (two, False, (AGED_NEXT, AGED_NOW, AGED_DEFERRED))], today)
    younger = aged_findings([(two * 2, False, (AGED_NEXT,)), (HORIZON_DAYS // 3, True, (AGED_NEXT,))], today)
    if datetime.now(UTC).date() != today:
        # The day turned while the proof ran, so every age it planted is a day off; the proof starts over.
        return prove_queue_firing()
    failures = 0
    if len(stood) != 1 or f"in Next for {two + 1} days" not in stood[0]:
        failures += 1
        print(f"WRONG: of a queued entry a day past two horizons, a deferred one a day short and one in flight, the audit named {stood or 'none'}")
    if younger:
        failures += 1
        print(f"WRONG: an entry older than the rule was counted from its own first day and named: {younger}")
    return failures


# The environment of a machine whose own text encoding carries no more than ASCII, with the interpreter told not
# to rescue it, and a hyphen no single-byte encoding of the West holds, written by its number so this file stays plain.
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
        done = subprocess.run([sys.executable, AUDIT_HOME], cwd=root, env=fixture_env(), capture_output=True, text=True, encoding="utf-8", errors="replace", check=False)
    failures = sum(expect_finding(done.stdout.splitlines(), f"{rel}/: is a folder named like a markdown file", "a folder named like a markdown file") for rel in planted)
    if done.returncode != 1 or "Traceback" in done.stderr or "2 problem(s)" not in done.stdout:
        failures += broken(f"over two folders named like markdown files the audit ended with status {done.returncode} and said {(done.stderr or done.stdout).strip()[-160:]!r}")
    return failures


def prove_red_exit() -> int:
    """A copy of this audit over a folder that holds nothing else names what the folder lacks and ends with a failing status, which is all a workflow reads of a run."""
    with tempfile.TemporaryDirectory() as scratch:
        root = Path(scratch)
        (root / AUDIT_HOME).parent.mkdir(parents=True)
        (root / AUDIT_HOME).write_bytes(Path(__file__).read_bytes())
        # The interpreter is this one and the script is this file's own copy.
        done = subprocess.run([sys.executable, AUDIT_HOME], cwd=root, env=fixture_env(), capture_output=True, text=True, encoding="utf-8", errors="replace", check=False)
    failures = expect_finding(done.stdout.splitlines(), "AGENTS.md: missing living document", "a folder that holds no guide")
    failures += expect_finding(done.stdout.splitlines(), "check_state did not run: STATE.md is absent from this tree", "a folder that holds no state file")
    if done.returncode != 1 or "Traceback" in done.stderr or "problem(s)." not in done.stdout:
        failures += broken(f"over a folder that holds nothing but the audit, the run ended with status {done.returncode} and said {(done.stderr or done.stdout).strip()[-160:]!r}")
    return failures


PLAIN_LOCALE = {"PYTHONUTF8": "0", "PYTHONCOERCECLOCALE": "0", "LC_ALL": "C", "LANG": "C"}
OUTSIDE = "\u2010"


def prove_plain_locale() -> int:
    """A character the machine's own encoding lacks is read from git and printed whole, by a copy of this audit in a repository of the proof's own making."""
    record = "# 0001. Planted record\n\nStatus: Accepted\nDate: 2026-01-01\n\n## Context\n\nA planted line.\n"
    upstream = (
        "# Upstream\n\nAligned to Planted at 0123456789ab.\n\nEvery entry is a lead, not a verdict.\n\n## Open\n\n"
        f"### {datetime.now(UTC).date().isoformat()} Planted {OUTSIDE} entry\n\nPin: 0123456789ab\n\n**What it is.** x.\n"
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
        done = subprocess.run([sys.executable, AUDIT_HOME], cwd=root, env=fixture_env(**PLAIN_LOCALE), capture_output=True, text=True, encoding="utf-8", errors="replace", check=False)
    failures = 0
    for needle, did in (("edited beyond its Status line in the working tree", "read a record's change that holds"), (f"Planted {OUTSIDE} entry", "print an entry's title that holds")):
        if needle not in done.stdout:
            failures += broken(f"under a plain locale the audit did not {did} a character outside it, and said {(done.stderr or done.stdout).strip()[-160:]!r}")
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
    done = subprocess.run([sys.executable, AUDIT_HOME], cwd=project, env=fixture_env(GIT_OPTIONAL_LOCKS="0"), capture_output=True, text=True, encoding="utf-8", errors="replace", check=False)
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
            failures += broken(f"the entry {line.strip()!r} under Deferred was {'not ' if counts else ''}read as postponing the re-alignment past {ALIGNED_AT}")
        stale = [named for _, named in stale_postponements(STATE_CANON.replace("- Nothing deferred.\n", line), ALIGNED_AT)]
        if stale != ([ELSEWHERE] if ELSEWHERE in line else []):
            failures += broken(f"the entry {line.strip()!r} was read as postponing past {stale or 'no other commit'}, where {'another commit' if ELSEWHERE in line else 'none'} was due")
    if postpones(STATE_CANON.replace("- Nothing queued.\n", entry), ALIGNED_AT):
        failures += broken("an entry under Next was read as postponing a re-alignment")
    return failures


def prove_alignment() -> int:
    """A project a day past the horizon is named and one on the horizon's day is not, a postponement in writing answers it and one past another commit is named, a commit spelled anew keeps its first day and one moved to starts a new one, a project older than the rule is counted from the rule's arrival and one the rule has not reached is not counted, a commit no record names is named, each file the style carries verbatim that changed since the alignment is named and no other, but for one an open entry carries, where a word above the open entries carries none, an arrow at its host's commit is left alone, and a project whose commit carries its style's records and no upstream file is named where one that carries neither is not."""
    today = datetime.now(UTC).date()
    said = alignment_findings(today)
    if datetime.now(UTC).date() != today:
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
            failures += broken(f"of the planted project {project} the audit said {found or 'nothing'} of its alignment, where {starts or 'nothing'} was due")
    return failures + prove_postponements()


def prove_queue_age() -> int:
    """A queued entry written today passes in this tree, and the firing case runs in a repository of the proof's own making.

    A queued entry written today has no history to age it, so it must PASS; an entry that has
    stood for two horizons cannot be planted in this tree without commits, so that case is
    proven where the proof can date the commits itself.
    """
    failures = prove_queue_firing()
    state_path = ROOT / "STATE.md"
    original_state = state_path.read_bytes()
    state_text = original_state.decode("utf-8").replace("\r\n", "\n")
    fresh = state_text.replace(
        "## Next\n\n- Nothing queued.\n",
        f"## Next\n\n- Planted queued work, written today ({datetime.now(UTC).date().isoformat()})\n",
        1,
    )
    if fresh == state_text:
        print("queue age plant skipped: Next is not empty in this tree")
    else:
        try:
            state_path.write_bytes(fresh.encode("utf-8"))
            fresh_problems, _ = run(ROOT)
            if any("stood unchanged" in p for p in fresh_problems):
                failures += 1
                print("WRONG: a queued entry written today was reported as standing for two horizons")
        finally:
            state_path.write_bytes(original_state)
    return failures


def free_number(folder: Path, start: int) -> str:
    """The lowest record number from the start that no record in the folder uses, for a plant that must not collide."""
    taken = {p.name[:4] for p in folder.glob("*.md")}
    return next(f"{n:04d}" for n in range(start, 10000) if f"{n:04d}" not in taken)


def prove_template_copy() -> int:
    """A record of the project's own whose body is an inherited record's is reported, whatever its number and status."""
    decisions = ROOT / "docs/decisions"
    inherited_dir = ROOT / "docs/inherited"
    existed = inherited_dir.exists()
    inherited_dir.mkdir(exist_ok=True)
    free = free_number(inherited_dir, 1)
    own = free_number(decisions, 900)
    body = "\n\nStatus: Accepted\nDate: 2026-01-01\n\n## Decision\n\nPlanted twice.\n"
    template = inherited_dir / f"{free}-planted-template.md"
    copy = decisions / f"{own}-planted-template.md"
    try:
        template.write_text(f"# {free}. Planted template" + body, encoding="utf-8")
        copy.write_text(f"# {own}. Planted template" + body.replace("Status: Accepted", "Status: Superseded by 0999"), encoding="utf-8")
        if any(f"is the template's record docs/inherited/{template.name}" in p for p in run(ROOT)[0]):
            return 0
        print("WRONG: a record of this project's own carrying an inherited record's body raised nothing")
        return 1
    finally:
        copy.unlink(missing_ok=True)
        template.unlink(missing_ok=True)
        if not existed and not any(inherited_dir.iterdir()):
            inherited_dir.rmdir()


def prove_disposition() -> int:
    """A record the inherited folder gains with no citing record fails, and the same record cited passes.

    The firing case needs a folder that already stood in history, so it runs where the tree carries
    one, the rehearsal's child among them, and is named as skipped in the template, whose folder the
    plant builds, and in an arrow aligned at the host's own commit, which gains nothing by re-alignment.
    """
    failures = 0
    decisions = ROOT / "docs/decisions"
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
        elif aligned_at_host(ROOT):
            print("disposition firing case skipped: this arrow is aligned at the host's own commit and gains nothing by re-alignment")
        elif not any("cited by no record of this project's own" in p for p in run(ROOT)[0]):
            failures += 1
            print("WRONG: a gained record with no citing record raised nothing")
        citing.write_text(
            f"# {own}. Planted disposition\n\nStatus: Accepted\nDate: 2026-01-01\n\n## Decision\n\n"
            f"[Inherited {free}, Planted gained](../inherited/{gained.name}) bound nothing here.\n",
            encoding="utf-8",
        )
        if any("cited by no record" in p for p in run(ROOT)[0]):
            failures += 1
            print("WRONG: a gained record cited by a record of this project's own was reported as uncited")
    finally:
        citing.unlink(missing_ok=True)
        gained.unlink(missing_ok=True)
        if not existed and not any(inherited_dir.iterdir()):
            inherited_dir.rmdir()
    return failures


def body_link(text: str) -> str | None:
    """The first relative link target on a line of a record other than its Status line, or None.

    A superseded record links its superseder from its Status line, the one line every edit is legal
    on, so a plant there proves nothing about the clause that binds the body.
    """
    for line in text.splitlines():
        if line.startswith("Status:"):
            continue
        targets: list[str] = LINK.findall(CODE_SPAN.sub(" ", line))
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
            bullet, link = record_with_bullet(), record_with_link(("docs/decisions", "docs/claims"))
            chosen = (accepted_record(), bullet[0] if bullet else None, link[0] if link else None)
            for plants, record in zip(("immutability", "bullet edit", "link repair"), chosen, strict=True):
                if record == decoy:
                    failures += broken(f"the {plants} plants chose {'a staged' if staged else 'an untracked'} record, whose edit the immutability check cannot see")
        finally:
            untrack(rel)
            decoy.unlink(missing_ok=True)
    return failures


def prove_link_repair() -> int:
    """A link target repaired to one that resolves passes; a changed link text or a target that does not resolve fails; the plants land on a record the last commit holds."""
    failures = 0
    found = record_with_link(("docs/decisions", "docs/claims"))
    if found is None:
        print("link repair plants skipped: the last commit holds no record of this project's own that carries a relative link")
        return failures
    record, target = found
    original = record.read_bytes()
    text = original.decode("utf-8")
    other = "../CONVENTIONS.md" if target.split("#", 1)[0] != "../CONVENTIONS.md" else "../ARCHITECTURE.md"
    try:
        record.write_bytes(plant_link(text, target, f"]({other})").encode("utf-8"))
        if any("edited beyond its Status line" in p for p in run(ROOT)[0]):
            failures += 1
            print(f"WRONG: repairing a link target in {record.name} to one that resolves was reported as an illegal edit")
        record.write_bytes(plant_link(text, target, "](../GHOST-PLANTED.md)").encode("utf-8"))
        if not any("edited beyond its Status line" in p for p in run(ROOT)[0]):
            failures += 1
            print(f"WRONG: a link target in {record.name} pointed at a ghost raised nothing")
        record.write_bytes(plant_link(text, target, f" planted]({target})").encode("utf-8"))
        if not any("edited beyond its Status line" in p for p in run(ROOT)[0]):
            failures += 1
            print(f"WRONG: a link's text in {record.name} changed and raised nothing")
    finally:
        record.write_bytes(original)
    return failures


def prove_record_link_plant() -> int:
    """A dead link in a record of the project's own is reported, and the same link in an inherited record is not."""
    decisions = ROOT / "docs/decisions"
    inherited_dir = ROOT / "docs/inherited"
    existed = inherited_dir.exists()
    inherited_dir.mkdir(exist_ok=True)
    own = decisions / f"{free_number(decisions, 900)}-planted-dead-link.md"
    carried = inherited_dir / f"{free_number(inherited_dir, 1)}-planted-dead-link.md"
    body = "\n\nStatus: Accepted\nDate: 2026-01-01\n\n## Decision\n\nSee [gone](../GONE-PLANTED.md)"
    failures = 0
    try:
        own.write_text(f"# {own.name[:4]}. Planted dead link" + body + " here.\n", encoding="utf-8")
        carried.write_text(f"# {carried.name[:4]}. Planted dead link" + body + " there.\n", encoding="utf-8")
        problems = run(ROOT)[0]
        if not any(f"docs/decisions/{own.name}:8: links to ../GONE-PLANTED.md, which does not resolve" in p for p in problems):
            failures += 1
            print("WRONG: a dead link in a record of this project's own raised nothing")
        if any("docs/inherited/" in p and "does not resolve" in p for p in problems):
            failures += 1
            print("WRONG: a dead link in an inherited record was reported; inherited records are checked where they were written")
    finally:
        own.unlink(missing_ok=True)
        carried.unlink(missing_ok=True)
        if not existed and not any(inherited_dir.iterdir()):
            inherited_dir.rmdir()
    return failures


def prove_vocabulary_plant() -> int:
    """A banned word appended to the guide is advised, and the bytes come back."""
    agents = ROOT / "AGENTS.md"
    original = agents.read_bytes()
    agents.write_bytes(original + b"\nWe delve into it here.\n")
    try:
        if any("inflated vocabulary" in a and "'delve'" in a and "AGENTS.md" in a for a in run(ROOT)[1]):
            return 0
        print("WRONG: a banned word appended to AGENTS.md raised no vocabulary advice")
        return 1
    finally:
        agents.write_bytes(original)


def prove_splice_advice() -> int:
    """Three spliced clauses in a record main does not hold are advised, one across a wrap and one in a bullet, while the label, the list intro and a two-word label behind a list marker are not, and the record leaves."""
    decisions = ROOT / "docs/decisions"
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
        found = [a for a in run(ROOT)[1] if record.name in a and "lowercase clause" in a]
        if len(found) == 3 and f"{record.name}:8:" in found[0] and f"{record.name}:13:" in found[1] and f"{record.name}:15:" in found[2]:
            return 0
        print(f"WRONG: the planted splices were advised {len(found)} time(s) instead of once each at lines 8, 13 and 15, {found}")
        return 1
    finally:
        record.unlink()


def prove_spelling_plant() -> int:
    """A misspelling appended to the README is advised where codespell is installed, and the bytes come back."""
    readme = ROOT / "README.md"
    if shutil.which("codespell") is None:
        print("spelling plant skipped: codespell is not on PATH")
        return 0
    original = readme.read_bytes()
    readme.write_bytes(original + b"\nThe reciever waits here.\n")  # codespell:ignore reciever
    try:
        advice: list[str] = []
        advise_spelling(advice, ROOT)
        if any("reciever ==> receiver" in a for a in advice):  # codespell:ignore reciever
            return 0
        print("WRONG: a misspelling appended to README.md raised no spelling advice")
        return 1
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
        advise_spelling(advice, ROOT)
        if any("PLANTED-UNTRACKED" in a for a in advice):
            print("WRONG: a misspelling in a file git does not track was advised")
            return 1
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
            failures += 1
            print(f"WRONG: {paths} cut at {limit} characters came out as {spelling_batches(paths, limit)}")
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
            failures += 1
            print(f"WRONG: {len(paths)} path(s) of {sum(len(path) + 1 for path in paths)} characters were cut at {reach_limits(paths)}")
    try:
        advise_spelling([], ROOT, SPELLING_BATCH + 1)
    except ValueError:
        return failures
    failures += 1
    print("WRONG: a run longer than the spelling pass allows itself was taken")
    return failures


def prove_spelling_reach() -> int:
    """The spelling pass reads a tracked file under a plain name and passes over one under a hidden name or a name in the skip list, as the tool's walk did, at the pass's own limit and, in a tree short enough for one run or two, cut at half its paths' length as well, the last run read like the first."""
    failures = prove_spelling_batches() + prove_reach_limits()
    if shutil.which("codespell") is None:
        print("spelling reach plants skipped: codespell is not on PATH")
        return failures
    turned = ROOT / SPELLING_TURNED
    planted = (*(rel for rel, _ in SPELLING_REACH), SPELLING_TURNED)
    try:
        for rel in planted:
            target = ROOT / rel
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(b"The reciever waits here.\n")  # codespell:ignore reciever
            track(rel)
        # The path git tracks as a file becomes a folder on disk, which the tool would walk if it were handed it.
        turned.unlink()
        turned.mkdir()
        (turned / "notes.md").write_bytes(b"The reciever waits here.\n")  # codespell:ignore reciever
        paths = spelling_paths(set(tracked_files()) - declared_generated(), ROOT)
        if paths != sorted(paths):
            failures += 1
            print("WRONG: the paths the spelling pass reads came out of their order")
        for limit in reach_limits(paths):
            advice: list[str] = []
            advise_spelling(advice, ROOT, limit)
            for rel, read in SPELLING_REACH:
                if read != any(a.startswith(f"{rel}:1:") for a in advice):
                    failures += 1
                    print(f"WRONG: the spelling pass {'passed over' if read else 'read'} {rel}, with its runs cut at {limit} characters")
            if any(SPELLING_TURNED in a for a in advice):
                failures += 1
                print(f"WRONG: the spelling pass walked {SPELLING_TURNED}, a tracked path that is a folder on disk")
    finally:
        for rel in planted:
            untrack(rel)
        shutil.rmtree(ROOT / "planted-reach", ignore_errors=True)
        (ROOT / "zz-planted-reach.md").unlink(missing_ok=True)
    return failures


def prove_ignored_term() -> int:
    """A misspelling named in the project's own ignore file is not advised, and both files come back."""
    readme = ROOT / "README.md"
    ignore = ROOT / IGNORE_FILE
    if shutil.which("codespell") is None:
        print("ignored term plant skipped: codespell is not on PATH")
        return 0
    original = readme.read_bytes()
    had = ignore.read_bytes() if ignore.exists() else None
    readme.write_bytes(original + b"\nThe reciever waits here.\n")  # codespell:ignore reciever
    ignore.write_bytes((had or b"") + b"reciever\n")  # codespell:ignore reciever
    try:
        advice: list[str] = []
        advise_spelling(advice, ROOT)
        if any("reciever ==> receiver" in a for a in advice):  # codespell:ignore reciever
            print(f"WRONG: a misspelling named in {IGNORE_FILE} was still advised")
            return 1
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


def prove_stale_branch() -> int:
    """A local branch already merged into main is reported, and the branch is removed again."""
    if not local_main():
        print("stale branch plant skipped: no local branch named main")
        return 0
    try:
        plant_git(("branch", STALE_BRANCH, "main"), STALE_BRANCH_BACK)
        if any(f"branch {STALE_BRANCH} is already merged into main" in p for p in run(ROOT)[0]):
            return 0
        print("WRONG: a local branch already merged into main raised nothing")
        return 1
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
            failures += broken("the stale-branch proof judged a branch it could not make")
    finally:
        if refusal("rev-parse", "--verify", "--quiet", f"refs/heads/{STALE_BRANCH}"):
            failures += broken("the stale-branch proof removed a branch it did not make")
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
    """What git sees changed or untracked in the inquiry layer's tree, the arrows apart, which a proof stopped by a refusal must leave as it found it."""
    return git("status", "--porcelain", "--untracked-files=all", "--", ".", ":(exclude)arrows")


# The proofs that plant in the index, each of which an index git cannot write must stop before the audit runs.
INDEX_PROOFS = (
    prove_tracked_plants,
    prove_owned_citation_line,
    prove_record_dashes,
    prove_declared_dashes,
    prove_foreign_bytes,
    prove_inherited_record,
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
                    failures += broken(f"{proof.__name__} judged a plant the index never held")
        finally:
            if held is None:
                del os.environ["GIT_INDEX_FILE"]
            else:
                os.environ["GIT_INDEX_FILE"] = held
    if PLANTED_IN_GIT or tree_state() != before:
        failures += broken("a proof stopped by a refused plant left a file in the tree or a plant in the selftest's own count")
    return failures


def prove_refusal_words() -> int:
    """A git write git refuses comes back as the call, its exit status and git's own words, one git does comes back as nothing, and a refused plant stops its proof and is not counted as standing."""
    failures = 0
    absent = "planted-absent/never-written.md"
    said = refusal("add", "-N", "--", absent)
    if not re.fullmatch(rf"git add -N -- {re.escape(absent)} exited [1-9][0-9]*: \S.*", said) or said.endswith("git said nothing"):
        failures += broken(f"a refused git write came back as {said!r}, not as the call, its exit status and git's words")
    if refusal("rev-parse", "--git-dir"):
        failures += broken("a git call that succeeded came back as a refusal")
    try:
        track(absent)
        failures += broken("a plant git refused did not stop its proof")
    except NotPlanted as refused:
        if not str(refused).startswith(f"git add -N -- {absent} exited "):
            failures += broken(f"a refused plant stopped its proof with {str(refused)!r}, not with git's refusal")
    if PLANTED_IN_GIT:
        failures += broken(f"a plant git refused was counted as standing: {still_planted()}")
    try:
        fixture_git(ROOT, "rev-parse", "--verify", "--quiet", "refs/heads/planted-absent-branch")
        failures += broken("a call git refused in a tree of a proof's own making did not stop its proof")
    except NotPlanted:
        pass
    return failures


def prove_kept_refusal() -> int:
    """A take-back of what this run never made asks git nothing, one no proof asked for is named as such, and one git refuses is kept beside its call."""
    absent = "planted-absent/never-entered.md"
    back = ("rm", "--cached", "-q", "--", absent)
    untrack(absent)
    failures = broken("taking back a plant this run never made was kept as a refusal, so git was asked") if PLANTED_IN_GIT else 0
    PLANTED_IN_GIT[back] = ""
    try:
        if still_planted() != [f"git rm --cached -q -- {absent} was never asked"]:
            failures += broken(f"a plant no proof took back was named as {still_planted()}")
        untrack(absent)
        if not PLANTED_IN_GIT.get(back, "").startswith(f"git rm --cached -q -- {absent} exited "):
            failures += broken(f"a take-back git refused was kept as {PLANTED_IN_GIT.get(back)!r}, not beside its call in git's words")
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
            failures += broken("a plant git accepted is not in the tracked tree the audit reads")
        untrack(rel)
        if rel in tracked_files() or PLANTED_IN_GIT:
            failures += broken("a plant taken back still stands, in the index or in the selftest's own count")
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
        failures += broken(f"a refused proof beside two broken rules was counted as {counts}")
    if printed != "NOT PROVEN: refused_proof could not plant what it judges, git add -N -- planted.md exited 128: planted words\n":
        failures += broken(f"a refused proof was reported as {printed!r}")
    for (broke, unproven, planted), wanted in CLOSINGS:
        if closing(broke, unproven, planted) != wanted:
            failures += broken(f"{broke} broken, {unproven} unproven and {len(planted)} still planted closed as {closing(broke, unproven, planted)}")
    return failures + prove_exit_status()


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
        failures += broken(f"nothing broken, unproven or still planted closed as {closed(0, 0)}")
    for counts in ((1, 0), (0, 1)):
        if closed(*counts)[0] != 1:
            failures += broken(f"{counts[0]} broken and {counts[1]} unproven closed with a clean exit")
    back = ("rm", "--cached", "-q", "--", "planted-absent/still-planted.md")
    PLANTED_IN_GIT[back] = "planted words"
    try:
        status, last = closed(0, 0)
    finally:
        del PLANTED_IN_GIT[back]
    if status != 1 or not last.startswith("STILL PLANTED: planted words\n"):
        failures += broken(f"a plant git still holds closed as {(status, last)}")
    return failures


def prove_no_remote_report() -> int:
    """A repository naming no remote reports the workflow as not run; the rehearsal's child is where this fires."""
    if git("remote"):
        print("no-remote report skipped: this repository names a remote, so the rehearsal's child proves it")
        return 0
    if any("names no remote" in line for line in unrun_checks(ROOT)):
        return 0
    print("WRONG: a repository with no remote did not report the workflow as not run")
    return 1


# Every rule that binds from its arrival, with the scope sentence that dates it, beside the immutability
# scope, which the proof reports as skipped rather than passed while it has not reached history.
ANCHORED_SCOPES = (
    (RECORD_NAME_SCOPE, "filename cap"),
    (STATE_AGE_SCOPE, "queue age"),
    (DISPOSITION_SCOPE, "disposition"),
    (EM_DASH_SCOPE, "em dash budget"),
    (CHAIN_SCOPE, "chain"),
    (SCREENING_SCOPE, "screening"),
    (KEY_FORM_SCOPE, "key form"),
)


def prove_anchors() -> int:
    """Each history-reading rule's scope sentence is dated by the commit that introduced it.

    The rule is dated by its scope sentence, so the commit the search finds must be the one
    that introduced that sentence: its parent must not contain it. A history without the
    sentence yet has nothing to prove and says so.
    """
    failures = 0
    for scope, name in ANCHORED_SCOPES:
        found = git("log", "--reverse", "--format=%H", "-S", scope, "--", "scripts/audit_inquiry.py").split()
        if found and scope in git("show", f"{found[0]}^:scripts/audit_inquiry.py"):
            failures += 1
            print(f"WRONG: the {name} anchor is older than the commit that introduced the current scope")
    arrival = git("log", "--reverse", "--format=%H", "-S", IMMUTABILITY_SCOPE, "--", "scripts/audit_inquiry.py").split()
    if not arrival:
        print("anchor plant skipped: the immutability scope sentence has not reached history yet")
    elif IMMUTABILITY_SCOPE in git("show", f"{arrival[0]}^:scripts/audit_inquiry.py"):
        failures += 1
        print("WRONG: the immutability anchor is older than the commit that introduced the current scope")
    return failures


def prove_empty_tree() -> int:
    """An empty tree raises the missing-document problem rather than passing for lack of material."""
    with tempfile.TemporaryDirectory() as scratch:
        empty, _ = run(Path(scratch))
        if not any("missing living document" in p for p in empty):
            print("WRONG: an empty tree raised no missing-document problem")
            return 1
    return 0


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
        problems, _ = run(ROOT)
        if any("Working trees section" in p for p in problems):
            return 0
        print("WRONG: ignore plant did not raise the Working trees finding")
        return 1
    finally:
        ignore.write_bytes(original)


def prove_withheld_artifact() -> int:
    """A recorded artifact the ignore file keeps outside the tree is named as not run, present or absent, and never judged; one merely untracked is."""
    ignore = ROOT / ".gitignore"
    if not ignore.exists():
        print("withheld plant skipped: no .gitignore in this tree")
        return 0
    claims = ROOT / "docs/claims"
    number = free_number(claims, 930)
    claim = claims / f"{number}-planted-withheld.md"
    artifact = ROOT / "docs/planted-withheld.json"
    original = ignore.read_bytes()
    failures = 0
    try:
        claim.write_text(
            ADVISORY_BODY.format(
                num=number,
                status="Supported",
                evidence="Recorded: one paid run, preserved as `docs/planted-withheld.json` and `planted-withheld/run.json`.",
            ),
            encoding="utf-8",
        )
        artifact.write_text("{}\n", encoding="utf-8")
        failures += expect_finding(run(ROOT)[0], "`docs/planted-withheld.json`, which the tree does not hold", "a recorded artifact never added")
        ignore.write_bytes(original.rstrip(b"\n") + b"\n\n# Planted\ndocs/planted-withheld.json\nplanted-withheld/\n")
        problems, unrun = run(ROOT)[0], unrun_checks(ROOT)
        failures += expect_withheld(problems, unrun, claim.name, "`docs/planted-withheld.json`", "present on this machine")
        failures += expect_withheld(problems, unrun, claim.name, "`planted-withheld/run.json`", "absent from this machine")
        artifact.unlink()
        problems, unrun = run(ROOT)[0], unrun_checks(ROOT)
        failures += expect_withheld(problems, unrun, claim.name, "`docs/planted-withheld.json`", "absent from this machine")
    finally:
        ignore.write_bytes(original)
        artifact.unlink(missing_ok=True)
        claim.unlink(missing_ok=True)
    return failures


def expect_withheld(problems: list[str], unrun: list[str], name: str, token: str, where: str) -> int:
    """Zero when the not-run list names the withheld token for the record with where it lies and no verdict names it."""
    named = [line for line in unrun if token in line and name in line]
    judged = [p for p in problems if token in p]
    if named and all(where in line for line in named) and not judged:
        return 0
    print(f"WRONG: withheld {token} expected {where!r}: not run {named}, judged {judged}")
    return 1


def prove_withheld_link() -> int:
    """A relative link whose target the ignore file covers is named as not run, absent or present, and never a dead link."""
    ignore = ROOT / ".gitignore"
    if not ignore.exists():
        print("withheld link plant skipped: no .gitignore in this tree")
        return 0
    document = ROOT / "docs/PLANTED.md"
    target = ROOT / "planted-withheld/run.json"
    original = ignore.read_bytes()
    failures = 0
    try:
        document.write_text("# Planted\n\nSee [the run](../planted-withheld/run.json) kept outside the tree.\n", encoding="utf-8")
        ignore.write_bytes(original.rstrip(b"\n") + b"\n\n# Planted\nplanted-withheld/\n")
        problems, unrun = run(ROOT)[0], unrun_checks(ROOT)
        failures += expect_withheld(problems, unrun, "docs/PLANTED.md", "`../planted-withheld/run.json`", "absent from this machine")
        target.parent.mkdir(exist_ok=True)
        target.write_text("{}\n", encoding="utf-8")
        problems, unrun = run(ROOT)[0], unrun_checks(ROOT)
        failures += expect_withheld(problems, unrun, "docs/PLANTED.md", "`../planted-withheld/run.json`", "present on this machine")
    finally:
        ignore.write_bytes(original)
        document.unlink(missing_ok=True)
        target.unlink(missing_ok=True)
        if target.parent.exists() and not any(target.parent.iterdir()):
            target.parent.rmdir()
    return failures


def prove_withheld_symlink() -> int:
    """A recorded artifact reached through an ignored symbolic link is withheld, judged by the link git answers for, and never a verdict."""
    ignore = ROOT / ".gitignore"
    if not ignore.exists():
        print("withheld symlink plant skipped: no .gitignore in this tree")
        return 0
    link = ROOT / "docs/planted-link"
    claims = ROOT / "docs/claims"
    number = free_number(claims, 940)
    claim = claims / f"{number}-planted-linked.md"
    original = ignore.read_bytes()
    with tempfile.TemporaryDirectory() as scratch:
        (Path(scratch) / "run.json").write_text("{}\n", encoding="utf-8")
        try:
            link.symlink_to(scratch, target_is_directory=True)
        except OSError:
            print("withheld symlink plant skipped: this machine cannot create a symbolic link")
            return 0
        try:
            ignore.write_bytes(original.rstrip(b"\n") + b"\n\n# Planted\ndocs/planted-link\n")
            claim.write_text(
                ADVISORY_BODY.format(num=number, status="Supported", evidence="Recorded: one paid run, preserved as `docs/planted-link/run.json`."),
                encoding="utf-8",
            )
            problems, unrun = run(ROOT)[0], unrun_checks(ROOT)
            return expect_withheld(problems, unrun, claim.name, "`docs/planted-link/run.json`", "present on this machine")
        finally:
            ignore.write_bytes(original)
            claim.unlink(missing_ok=True)
            link.unlink(missing_ok=True)


def prove_unrun_report() -> int:
    """Hiding a check's need names the check as not run, and the file comes back."""
    state = ROOT / "STATE.md"
    if not state.exists():
        print("unrun plant skipped: no STATE.md in this tree")
        return 0
    if any("check_state did not run" in line for line in unrun_checks(ROOT)):
        print("WRONG: check_state was reported as not run while STATE.md is present")
        return 1
    original = state.read_bytes()
    state.unlink()
    try:
        if any("check_state did not run" in line for line in unrun_checks(ROOT)):
            return 0
        print("WRONG: hiding STATE.md did not report check_state as not run")
        return 1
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
    return broken(f"of four planted proofs, one on the list, one called, one defined inside another and one left out, {named} were named as never run")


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

    A plant builds whatever it names, an arrow, a manifest, a bibliography entry, rather than
    naming what this tree happens to carry, so the proof holds in a project built from this
    template that carries none of the demo. A proof git keeps from planting is named as not
    proven, in git's own words, and never counted as a broken rule, and a plant git would not
    take back is named as still planted; either one fails the command.
    """
    # A plant proves nothing in a tree that already fails, so the tree is checked first and the
    # command stops with the audit's own findings rather than counting every legal plant as a
    # broken rule.
    baseline, _ = run(ROOT)
    if baseline:
        print("the unplanted tree is not clean, so nothing can be proven until the audit passes:")
        for p in baseline[:5]:
            print(f"  {p}")
        return 1
    # Plants write into record folders a project may not have yet, a fresh inquiry among them, so
    # the folders the plants need are built here and removed again once every plant is gone.
    built_folders = [ROOT / rel for rel in ("docs/claims", "docs/arrows", "docs/reviews") if not (ROOT / rel).exists()]
    for folder in built_folders:
        folder.mkdir()
    proofs = (
        prove_refusal_words,
        prove_kept_refusal,
        prove_plant_round_trip,
        prove_proof_count,
        prove_unrun_proofs,
        prove_plant_folders,
        prove_single_plants,
        prove_orphan_plant,
        prove_legal_plants,
        prove_unlisted_claim,
        prove_review_plants,
        prove_extension_plants,
        prove_screening_plants,
        prove_counted_plants,
        prove_menu_plants,
        prove_question_plants,
        prove_shallow_read_advice,
        prove_custom_chain_advice,
        prove_standing_plants,
        prove_movement,
        prove_quiet_move,
        prove_tracked_plants,
        prove_owned_citation_line,
        prove_record_dashes,
        prove_declared_dashes,
        prove_foreign_bytes,
        prove_inherited_record,
        prove_upstream_plants,
        prove_workflow_names,
        prove_invariant_plants,
        prove_figure_pair,
        prove_citation_plant,
        prove_key_form,
        prove_dense_plant,
        prove_vocabulary_plant,
        prove_splice_advice,
        prove_spelling_plant,
        prove_untracked_spelling,
        prove_spelling_reach,
        prove_refused_index,
        prove_ignored_term,
        prove_duplicate_numbers,
        prove_landed_choice,
        prove_immutability,
        prove_bullet_edit,
        prove_manifest_edit,
        prove_link_repair,
        prove_ignored_path,
        prove_returned_ignore,
        prove_edition_halves,
        prove_record_link_plant,
        prove_state_plants,
        prove_state_points,
        prove_queue_age,
        prove_alignment,
        prove_plain_locale,
        prove_folder_named_as_file,
        prove_red_exit,
        prove_template_copy,
        prove_disposition,
        prove_anchors,
        prove_ignore_plant,
        prove_stale_branch,
        prove_refused_branch,
        prove_no_remote_report,
        prove_unrun_report,
        prove_withheld_artifact,
        prove_withheld_link,
        prove_withheld_symlink,
        prove_empty_tree,
    )
    failures, unproven = run_proofs(proofs)
    # A proof this file defines and nothing runs proves nothing and says nothing, so each one is named here and
    # counted with the rules that did not fire.
    failures += sum(broken(f"{name} is defined and nothing runs it; a proof stands on the selftest's list or is called by a proof that stands on it") for name in unrun_proofs(Path(__file__).read_text(encoding="utf-8", errors="replace")))
    for folder in built_folders:
        if not any(folder.iterdir()):
            folder.rmdir()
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
    """Audit the tree, or prove the audit."""
    speak_utf8()
    named = folders_named_as_files()
    if named:
        print("\n".join(named))
        print(f"\n{len(named)} problem(s).")
        return 1
    if "--selftest" in sys.argv:
        return selftest()
    with run_memory():
        problems, advice = run(ROOT)
        advise_spelling(advice, ROOT)
        unrun = unrun_checks(ROOT)
    if unrun:
        print(f"{len(unrun)} check(s) did not run on this tree, each named with what it needs:")
        for item in unrun:
            print(f"  {item}")
    if advice:
        print(f"advisory, {len(advice)} item(s), decides nothing and gates nothing:")
        for item in advice:
            print(f"  {item}")
    if problems:
        for problem in problems:
            print(problem)
        print(f"\n{len(problems)} problem(s).")
        return 1
    print("The inquiry agrees with its own rules.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
