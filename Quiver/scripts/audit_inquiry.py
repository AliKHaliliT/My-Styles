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
import contextlib
import fnmatch
import functools
import io
import os
import posixpath
import re
import shutil
import subprocess
import sys
import tempfile
from collections.abc import Callable, Generator, Mapping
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
# What wrote an entry is its writer's own affair, and a tool that signs for its user gives it away. A paragraph
# that opens as a signature does is one, whatever mark, rule or picture stands before the words. The same words
# inside a sentence, on a line a paragraph wraps onto or at the head of a list's item are the entry's own.
UPSTREAM_SIGNATURE = re.compile(
    r"\n[ \t]*\n(?![ \t]*[-*+] )[\W_]*((?:generated|created|written|drafted|made|sent|posted|authored|powered) (?:by|with|using|from|via)\b|(?:co-authored|signed-off|assisted)-by:)",
    re.IGNORECASE,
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
# The item wraps like any list item, so the space on either side of the word may be a line break, as in a pin.
VERIFIED = re.compile(r"\b(\d{4})\s+at\s+([0-9a-f]{7,40})\b")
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
    # A call with nothing to hand git still hands it that, an input that ends at once, so git never waits on the
    # input of whoever runs the audit.
    done = subprocess.run(
        ["git", *args], cwd=ROOT, input=stdin, capture_output=True, text=True, encoding="utf-8", errors="replace", check=False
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
    sections = re.findall(r"^## (.*)$", text, re.MULTILINE)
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


def capital_twins(paths: list[str]) -> dict[str, str]:
    """Each file or folder that meets another once capitals are put aside, by the one it meets; nothing below such a folder is named beside it."""
    held: dict[str, str] = {}
    twins: dict[str, str] = {}
    for path in paths:
        parts = path.split("/")
        for depth, _ in enumerate(parts, 1):
            name = "/".join(parts[:depth])
            first = held.setdefault(name.lower(), name)
            if first != name:
                twins[name] = first
                break
    return twins


def check_capitals(problems: list[str], root: Path) -> None:
    """No two tracked names differ in capitals alone, because a system that keeps one of the two checks out a tree with a file of it missing, and Linux, where the workflow runs, keeps both."""
    if root != ROOT:
        return
    for twin, first in capital_twins([path for path in tracked_files() if not path.startswith("arrows/")]).items():
        problems.append(f"{twin}: {first} differs from it in capitals alone, and Windows and macOS take the two for one; rename one of them")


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
# carries so, the audit, the edition tool, the save tool and the folder of the style's records.
FROZEN_ROW = re.compile(r"^\| \[[^\]]+\]\((?P<path>[^)]+)\) \|.*Frozen; do not edit\.", re.MULTILINE)
FROZEN_TOOLS = ("scripts/audit_inquiry.py", "scripts/cut_edition.py", "scripts/save_work.py", "docs/inherited")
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
    """The files the style carries verbatim stand as the alignment left them, each document the guide's index marked frozen at that commit, beside the audit, the edition tool, the save tool and the inherited folder, but for a change an open entry of the upstream file names, which is how a project carries a repair its template has not landed."""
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


def entry_leaks(title: str, chunk: str) -> list[str]:
    """What an upstream entry gives away that a tool can decide, an address in its title or its text and a paragraph that opens by saying what wrote it."""
    leaks: list[str] = []
    hit = UPSTREAM_ADDRESS.search(title + "\n" + chunk)
    if hit:
        leaks.append(f"carries {hit.group(0)!r}, an address, a URL, an email or an absolute path; an entry names none, because it is written to leave the repository")
    signed = UPSTREAM_SIGNATURE.search(chunk)
    if signed:
        leaks.append(f"opens a paragraph with {signed.group(1)!r}, which says what wrote it; an entry says nothing of that, because whoever helps the style owes it no account of how they work")
    return leaks


def check_upstream_entry(problems: list[str], entry: re.Match[str], chunk: str, today: date, file_pin: str) -> None:
    """One upstream entry carries its kind, the pin its file is aligned to, its four parts, a date within the horizon, and nothing a tool can see it give away."""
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
    problems.extend(f"{label}: {leak}" for leak in entry_leaks(entry.group(2), chunk))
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
    # Every diff read here is asked over this tree's own docs folder, so what stands after that folder's own path
    # is the path within it, whatever the folders above it are named.
    below = path[len(git("rev-parse", "--show-prefix") + "docs/"):]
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
    check_review_slice(problems, rel, path, slice_text)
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
    linked = [t for t in LINK.findall(slice_text) if t.split("#", 1)[0].endswith(".md")]
    return [t for t in linked if posixpath.dirname(posixpath.normpath(posixpath.join(home, t))) == home]


def check_review_slice(problems: list[str], rel: str, path: Path, slice_text: str) -> None:
    """The Slice names the prior pass it extends, and that pass exists, or it says First pass; that pass is a review record the Slice links and no other document."""
    if "First pass" in slice_text:
        return
    prior = extended_passes(rel, slice_text)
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
    for key, (standing, checked) in found.items():
        if standing == "preprint" and checked is not None and (today - checked).days > HORIZON_DAYS:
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
                problems.append(f"{path.relative_to(root).as_posix()}: cited key [{cited}] not in the bibliography")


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


def check_arrow_workflows(problems: list[str], root: Path) -> None:
    """Every arrow the repository tracks is named by a workflow of the repository, since an arrow's own workflow runs nowhere; the arrows are this tree's own, so another root is asked nothing."""
    if root != ROOT:
        return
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
    """The latest verification pin per claim number that the arrow's manifest records, each Verified item read through the lines it is wrapped onto."""
    manifest = root / "docs/arrows" / f"{arrow}.md"
    if not manifest.exists():
        return {}
    item: list[str] = []
    inside = False
    for line in manifest.read_text(encoding="utf-8", errors="replace").split("\n"):
        inside = line.startswith("- **Verified**:") or (inside and line.startswith("  "))
        if inside:
            item.append(line)
    return dict(VERIFIED.findall("\n".join(item)))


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
    check_capitals(problems, root)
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
    check_arrow_workflows(problems, root)
    check_pins(problems, advice, root)
    return problems, advice


# A well-formed reading, the smallest pass the rulebook allows; each point of a pass changes one thing in it.
REVIEW_TEMPLATE = (
    "# Planted pass\n\nDate: 2026-01-01\nPath: reading\n\n## Slice\n\nFirst pass over the planted slice of question 1.\n\n"
    "## Chain\n\n- Scope: ran by the owner, the planted slice.\n- Read: ran by the agent, the one work whole.\n"
    "- Checks: ran by the agent, every key resolves, none retracted.\n- Fold: ran by the agent, the ledger did not move.\n\n"
    "## Found\n\n- [planted9999] full\n\n## Changed\n\nNothing in the ledger.\n\n## Left out\n\nEvery database.\n"
)
# The reading with a Boundary it does not owe, for the lines no reading may carry.
BOUNDED_READING = REVIEW_TEMPLATE.replace("## Found", "## Boundary\n\n{line}\n\n## Found")
READ_LINE = "- Read: ran by the agent, the one work whole.\n"

# A well-formed paper review, every block a sampled pass can run; each point of it changes one line a block owes.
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


def changed(template: str, changes: tuple[str, ...]) -> str:
    """A well-formed pass with each pair of its changes made, the old words for the new, each of which must stand in it."""
    for old, new in zip(changes[::2], changes[1::2], strict=True):
        if old not in template:
            raise AssertionError(f"a plant changes words its template does not hold: {old!r}")
        template = template.replace(old, new)
    return template


# A well-formed systematic review, every block of the counted search with the two logs it links; each point of it changes one thing in it.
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

# The claim the depth advisory's plants share; its threats vary per plant.
SHALLOW_CLAIM = (
    "# {num}. Planted shallow claim\n\nStatus: Supported\nDate: 2026-01-01\n\n"
    "## Claim\n\nx.\n\n## Evidence\n\nThe work says so in its abstract [planted9999].\n\n## Threats\n\n{threats}\n"
)

# The well-formed pass cites this key, planted in the bibliography for the review plants alone.
PLANTED_ENTRY = b"- **planted9999**: Planted, P. 9999. A work entered by the selftest and removed after it. Source: reviewed.\n"
# A second planted work, cited as a seed the planted pass never entered.
PLANTED_SEED = b"- **planted8888**: Planted, P. 8888. A seed entered by the selftest and removed after it. Source: reviewed.\n"


# The claim body the advisory plants share; status and evidence vary per plant.
ADVISORY_BODY = (
    "# {num}. Planted advisory\n\nStatus: {status}\nDate: 2026-01-01\n\n"
    "## Claim\n\nx.\n\n## Evidence\n\n{evidence}\n\n## Threats\n\n- None named.\n"
)


def prove_plant_folders() -> int:
    """A plant builds the folders the tree lacks and takes them away with it, and leaves standing a folder that stood before it."""
    stood = ROOT / "planted-stood"
    failures = 0
    try:
        stood.mkdir()
        for rel, built in (("planted-absent/deep/note.md", "planted-absent"), ("planted-stood/deep/note.md", "planted-stood/deep")):
            with planted_files({rel: b"A planted line.\n"}):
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


SCREENING_LOG = (
    "# Screening of the planted pass\n\nDate: 2026-01-01\n\nPass: [the planted pass](../reviews/2026-01-01-planted-logged.md)\n\n"
    "{header}\n| --- | --- | --- | --- | --- |\n{rows}"
)
ONE_PASSED = "| abstract | 10.1/planted | Planted 9999 | included |  |\n"


# The points of the rules for one pass, each read without a run from a pass of the proof's own making: a
# well-formed pass changed at one point, the old words for the new, and what its rules are then due to say, each
# finding by the words it opens with after the record's name. A pass with nothing due is one the rules must take.
PASS_POINT = "docs/reviews/2026-01-02-planted-point.md"
# The rows of one planted log, at every edge of a row's shape: three pass the abstract stage, with an empty cell
# and with spaces after the last bar among them, and the rest are an exclusion, a row of the full-text stage, and
# four that are no rows, indented, with words after the last bar, or with a decision or a stage off the list.
PASS_ROWS = (
    "| abstract |  | Planted with no id | included |  |\n"
    "| abstract | 10.2/planted |  | unsure | not sure |\n"
    "| abstract | 10.3/planted | Planted third | included | fits |  \n"
    "| abstract | 10.4/planted | Planted fourth | excluded | off topic |\n"
    "| full | 10.1/planted | Planted first | included |  |\n"
    " | abstract | 10.5/planted | Planted indented | included |  |\n"
    "| abstract | 10.6/planted | Planted trailing | included |  | and more\n"
    "| abstract | 10.7/planted | Planted maybe | perhaps |  |\n"
    "| title | 10.8/planted | Planted staged | included |  |\n"
)
PASS_POINTS: tuple[tuple[str, str, tuple[str, ...], tuple[str, ...]], ...] = (
    ("a pass with no Slice", REVIEW_TEMPLATE, ("## Slice", "## Part"), ("section '## Slice' missing", "the Slice names no question by number", "the Slice names the prior pass it extends or says First pass", "the Slice names the date it extends from, as from YYYY-MM-DD, set before the day the prior pass ran by the lag of the index searched")),
    ("a pass with no Found", REVIEW_TEMPLATE, ("## Found", "## Finds"), ("section '## Found' missing", "Read ran and Found names no work")),
    ("a pass with no Changed", REVIEW_TEMPLATE, ("## Changed", "## Changes"), ("section '## Changed' missing",)),
    ("a pass with nothing Left out", REVIEW_TEMPLATE, ("## Left out", "## Left"), ("section '## Left out' missing",)),
    ("a pass dated in its words alone", REVIEW_TEMPLATE, ("Date: 2026-01-01\n", "The Date: 2026-01-01 stands here.\n"), ("no Date line",)),
    ("a type named inside a line", REVIEW_TEMPLATE, ("Path: reading\n", "The Path: reading\n"), ("names no type the rulebook lists",)),
    ("a type with spaces after it", REVIEW_TEMPLATE, ("Path: reading\n", "Path: reading  \n"), ()),
    ("a note in the chain that names a block inside its line", REVIEW_TEMPLATE, ("- Read: ran by the agent, the one work whole.\n", "- Read: ran by the agent, the one work whole.\nA note - Browse: ran by the agent, around the slice.\n"), ()),
    ("a line of the chain with a colon in its words", REVIEW_TEMPLATE, ("- Read: ran by the agent, the one work whole.\n", "- Read: ran by the agent, one work: the whole of it.\n"), ()),
    ("an item of the chain's list that is no line of it", REVIEW_TEMPLATE, ("- Read: ran by the agent, the one work whole.\n", "- A note with no state\n- Read: ran by the agent, the one work whole.\n"), ()),
    ("a line of the chain with no block before its colon", REVIEW_TEMPLATE, ("- Read: ran by the agent, the one work whole.\n", "- Read: ran by the agent, the one work whole.\n- : ran by the agent, nothing.\n"), ()),
    ("a line of the chain with nothing after its colon", REVIEW_TEMPLATE, ("- Read: ran by the agent, the one work whole.\n", "- Read: \n"), ("block Read says no state", "is named a reading and its chain did not run Read, which that type cannot go without")),
    ("a block the owner ran", REVIEW_TEMPLATE, ("- Read: ran by the agent,", "- Read: ran by the owner,"), ()),
    ("a block handed over and returned", REVIEW_TEMPLATE, ("- Read: ran by the agent,", "- Read: handed to the owner, returned,"), ()),
    ("a skip with a reason of three letters", REVIEW_TEMPLATE, ("- Read: ran by the agent, the one work whole.\n", "- Read: ran by the agent, the one work whole.\n- Fetch: skipped, dry.\n"), ()),
    ("a skip with a reason of two letters", REVIEW_TEMPLATE, ("- Read: ran by the agent, the one work whole.\n", "- Read: ran by the agent, the one work whole.\n- Fetch: skipped, no.\n"), ("block Fetch is skipped without a reason",)),
    ("a key of each shape at each depth", REVIEW_TEMPLATE, ("- [planted9999] full", "- [a1999] full\n- [ab12019] abstract\n- [x-2019] secondary\n- [ieee754-2019] full\n- [ab-2019] abstract\n- [abc1999d] secondary  "), ()),
    ("a depth with words after it", REVIEW_TEMPLATE, ("- [planted9999] full", "- [planted9999] full, read twice"), ("Found names [planted9999] without its depth", "Read ran and Found names no work")),
    ("a depth inside a line", REVIEW_TEMPLATE, ("- [planted9999] full", "See - [planted9999] full"), ("Found names [planted9999] without its depth", "Read ran and Found names no work")),
    ("a depth that is no depth", REVIEW_TEMPLATE, ("- [planted9999] full", "- [planted9999] skimmed"), ("Found names [planted9999] without its depth", "Read ran and Found names no work")),
    ("a key whose name ends in a digit", REVIEW_TEMPLATE, ("- [planted9999] full", "- [planted99999] full"), ()),
    ("a key that opens with a digit", REVIEW_TEMPLATE, ("- [planted9999] full", "- [9planted1999] full"), ("Read ran and Found names no work",)),
    ("a table with a key of each shape", REVIEW_TEMPLATE, ("- [planted9999] full", "| Key | Depth | Facet |\n| --- | --- | --- |\n| [a1999] | full | x |\n| [ab12019] | full | x |\n| [x-2019] | full | x |\n| [ieee754-2019] | full | x |\n| [ab-2019] | full | x |\n| [abc1999d] | full | x |"), ()),
    ("a table row that opens with another cell", REVIEW_TEMPLATE, ("- [planted9999] full", "| Key | Depth |\n| --- | --- |\n| x | [planted9999] | full |"), ("Found names [planted9999] without its depth", "Read ran and Found names no work")),
    ("a table row with a depth that is none", REVIEW_TEMPLATE, ("- [planted9999] full", "| Key | Depth |\n| --- | --- |\n| [planted9999] | skimmed |"), ("Found names [planted9999] without its depth", "Read ran and Found names no work")),
    ("a mapping study whose facet touches its bars", COUNTED_TEMPLATE, ("Path: systematic review", "Path: mapping study", "- [planted9999] full", "| [planted9999] | full |x|"), ()),
    ("a mapping study whose facet is one letter before its bar", COUNTED_TEMPLATE, ("Path: systematic review", "Path: mapping study", "- [planted9999] full", "| [planted9999] | full | x|"), ()),
    ("a mapping study with two empty facets", COUNTED_TEMPLATE, ("Path: systematic review", "Path: mapping study", "- [planted9999] full", "| [planted9999] | full |  |  |"), ("a mapping study writes Found as a table, the key, its depth and the facets it classified by",)),
    ("a mapping study with a facet of spaces", COUNTED_TEMPLATE, ("Path: systematic review", "Path: mapping study", "- [planted9999] full", "| [planted9999] | full |   |"), ("a mapping study writes Found as a table, the key, its depth and the facets it classified by",)),
    ("a mapping study with a depth and no facet", COUNTED_TEMPLATE, ("Path: systematic review", "Path: mapping study", "- [planted9999] full", "| [planted9999] | full |"), ("a mapping study writes Found as a table, the key, its depth and the facets it classified by",)),
    ("a funnel inside a line", COUNTED_TEMPLATE, ("Flow: retrieved 1, screened 1, entered 1, read in full 1", "Its Flow: retrieved 1, screened 1, entered 1, read in full 1"), ("the Boundary carries a line Flow: retrieved N, screened N, entered N, read in full N before its Completeness line",)),
    ("a funnel with words after it", COUNTED_TEMPLATE, ("Flow: retrieved 1, screened 1, entered 1, read in full 1", "Flow: retrieved 1, screened 1, entered 1, read in full 1 in all"), ("the Boundary carries a line Flow: retrieved N, screened N, entered N, read in full N before its Completeness line",)),
    ("a funnel with spaces after it", COUNTED_TEMPLATE, ("Flow: retrieved 1, screened 1, entered 1, read in full 1", "Flow: retrieved 1, screened 1, entered 1, read in full 1  "), ()),
    ("a funnel with no number retrieved", COUNTED_TEMPLATE, ("retrieved 1,", "retrieved ,"), ("the Boundary carries a line Flow: retrieved N, screened N, entered N, read in full N before its Completeness line",)),
    ("a funnel with no number screened", COUNTED_TEMPLATE, ("screened 1,", "screened ,"), ("the Boundary carries a line Flow: retrieved N, screened N, entered N, read in full N before its Completeness line",)),
    ("a funnel with no number entered", COUNTED_TEMPLATE, ("entered 1,", "entered ,"), ("the Boundary carries a line Flow: retrieved N, screened N, entered N, read in full N before its Completeness line",)),
    ("a funnel with no number read in full", COUNTED_TEMPLATE, ("read in full 1", "read in full "), ("the Boundary carries a line Flow: retrieved N, screened N, entered N, read in full N before its Completeness line",)),
    ("a funnel of two digits", COUNTED_TEMPLATE, ("Flow: retrieved 1, screened 1, entered 1, read in full 1", "Flow: retrieved 12, screened 1, entered 1, read in full 1"), ()),
    ("a funnel that falls at each step", COUNTED_TEMPLATE, ("Flow: retrieved 1, screened 1, entered 1, read in full 1", "Flow: retrieved 3, screened 1, entered 1, read in full 1"), ()),
    ("a funnel that rises at its last step", COUNTED_TEMPLATE, ("Flow: retrieved 1, screened 1, entered 1, read in full 1", "Flow: retrieved 3, screened 1, entered 1, read in full 2"), ("the funnel never rises, retrieved 3, screened 1, entered 1, read in full 2", "the funnel says read in full 2 but Found marks 1 key(s) full")),
    ("a funnel that rises at its second step", COUNTED_TEMPLATE, ("Flow: retrieved 1, screened 1, entered 1, read in full 1", "Flow: retrieved 3, screened 1, entered 2, read in full 1"), ("the funnel never rises, retrieved 3, screened 1, entered 2, read in full 1", "the funnel says entered 2 but Found names 1 key(s)")),
    ("seeds named inside a line", PAPER_TEMPLATE, ("Seeds: 1 named, [planted9999]", "The Seeds: 1 named, [planted9999]"), ("the seeds were named and the Boundary carries no line Seeds: N named, followed by the seeds' keys",)),
    ("seeds with no number named", PAPER_TEMPLATE, ("Seeds: 1 named, [planted9999]", "Seeds:  named, [planted9999]"), ("the seeds were named and the Boundary carries no line Seeds: N named, followed by the seeds' keys",)),
    ("no seed named and none listed", PAPER_TEMPLATE, ("Seeds: 1 named, [planted9999]", "Seeds: 0 named"), ()),
    ("seeds of each shape, mis-chosen", PAPER_TEMPLATE, ("Seeds: 1 named, [planted9999]", "Seeds: 7 named, [planted9999], [a1999] (mis-chosen), [ab12019] (mis-chosen), [x-2019] (mis-chosen), [ieee754-2019] (mis-chosen), [ab-2019] (mis-chosen), [abc1999d] (mis-chosen)"), ()),
    ("a seed marked in other words", PAPER_TEMPLATE, ("Seeds: 1 named, [planted9999]", "Seeds: 2 named, [planted9999], [planted8888] (mischosen)"), ("seed [planted8888] is not among the keys Found names",)),
    ("seeds tested inside a line", COUNTED_TEMPLATE, ("Seeds: 1 fixed, 1 indexed, 1 found, [planted9999]", "The Seeds: 1 fixed, 1 indexed, 1 found, [planted9999]"), ("the seeds were named and the Boundary carries no line Seeds: N fixed, N indexed, N found, followed by the seeds' keys",)),
    ("seeds tested with no number fixed", COUNTED_TEMPLATE, ("Seeds: 1 fixed, 1 indexed, 1 found, [planted9999]", "Seeds:  fixed, 1 indexed, 1 found, [planted9999]"), ("the seeds were named and the Boundary carries no line Seeds: N fixed, N indexed, N found, followed by the seeds' keys",)),
    ("seeds tested with no number indexed", COUNTED_TEMPLATE, ("Seeds: 1 fixed, 1 indexed, 1 found, [planted9999]", "Seeds: 1 fixed,  indexed, 1 found, [planted9999]"), ("the seeds were named and the Boundary carries no line Seeds: N fixed, N indexed, N found, followed by the seeds' keys",)),
    ("seeds tested with no number found", COUNTED_TEMPLATE, ("Seeds: 1 fixed, 1 indexed, 1 found, [planted9999]", "Seeds: 1 fixed, 1 indexed,  found, [planted9999]"), ("the seeds were named and the Boundary carries no line Seeds: N fixed, N indexed, N found, followed by the seeds' keys",)),
    ("seeds tested that fall at each step", COUNTED_TEMPLATE, ("Seeds: 1 fixed, 1 indexed, 1 found, [planted9999]", "Seeds: 1 fixed, 1 indexed, 0 found, [planted9999]"), ()),
    ("seeds tested that rise at the last step", COUNTED_TEMPLATE, ("Seeds: 1 fixed, 1 indexed, 1 found, [planted9999]", "Seeds: 1 fixed, 0 indexed, 1 found, [planted9999]"), ("the seeds never rise, fixed 1, indexed 0, found 1",)),
    ("a round with words after it", PAPER_TEMPLATE, ("Round 1: from 1, candidates 4, new 1", "Round 1: from 1, candidates 4, new 1 or so"), ("the citations ran and the Boundary counts each round on a line Round N: from N, candidates N, new N",)),
    ("a round with spaces after it", PAPER_TEMPLATE, ("Round 1: from 1, candidates 4, new 1", "Round 1: from 1, candidates 4, new 1  "), ()),
    ("a round with no number", PAPER_TEMPLATE, ("Round 1: from 1,", "Round : from 1,"), ("the citations ran and the Boundary counts each round on a line Round N: from N, candidates N, new N",)),
    ("a round with no number it started from", PAPER_TEMPLATE, ("Round 1: from 1,", "Round 1: from ,"), ("the citations ran and the Boundary counts each round on a line Round N: from N, candidates N, new N",)),
    ("a round with no number of candidates", PAPER_TEMPLATE, ("candidates 4, new 1", "candidates , new 1"), ("the citations ran and the Boundary counts each round on a line Round N: from N, candidates N, new N",)),
    ("a round with no number entered", PAPER_TEMPLATE, ("candidates 4, new 1", "candidates 4, new "), ("the citations ran and the Boundary counts each round on a line Round N: from N, candidates N, new N",)),
    ("a round that enters all it found", PAPER_TEMPLATE, ("candidates 4, new 1", "candidates 4, new 4"), ()),
    ("a round quoted in the Boundary's words after the last", COUNTED_TEMPLATE, ("Round 1: from 1, candidates 3, new 0\n", "Round 1: from 1, candidates 3, new 0\nAn earlier Round 9: from 1, candidates 1, new 5\n"), ()),
    ("an exhausted boundary whose last round entered ten", COUNTED_TEMPLATE, ("candidates 3, new 0", "candidates 30, new 10"), ("a boundary is exhausted only where the chain ran the systematic review's core whole, none of it skipped or pending, and its last round of citations entered nothing",)),
    ("a query of one letter", PAPER_TEMPLATE, ("Query: \"planted combination\" in the planted index on 2026-01-01, top 20 read\n", "Query: x in the planted index on 2026-01-01, top 20 read\n"), ()),
    ("a query run in an index of one letter", PAPER_TEMPLATE, ("Query: \"planted combination\" in the planted index on 2026-01-01, top 20 read\n", "Query: \"planted combination\" in x on 2026-01-01, top 20 read\n"), ()),
    ("a query with no number read", PAPER_TEMPLATE, ("Query: \"planted combination\" in the planted index on 2026-01-01, top 20 read\n", "Query: \"planted combination\" in the planted index on 2026-01-01, top  read\n"), ("the Boundary writes a query off its form",)),
    ("a query with words after it", PAPER_TEMPLATE, ("Query: \"planted combination\" in the planted index on 2026-01-01, top 20 read\n", "Query: \"planted combination\" in the planted index on 2026-01-01, top 20 read, and more\n"), ("the Boundary writes a query off its form",)),
    ("a query with spaces after it", PAPER_TEMPLATE, ("Query: \"planted combination\" in the planted index on 2026-01-01, top 20 read\n", "Query: \"planted combination\" in the planted index on 2026-01-01, top 20 read  \n"), ()),
    ("a query on a day of one digit", PAPER_TEMPLATE, ("Query: \"planted combination\" in the planted index on 2026-01-01, top 20 read\n", "Query: \"planted combination\" in the planted index on 2026-1-01, top 20 read\n"), ("the Boundary writes a query off its form",)),
    ("a query that opens with a space too many", PAPER_TEMPLATE, ("Query: \"planted combination\" in the planted index on 2026-01-01, top 20 read\n", "Query:  \"planted combination\" in the planted index on 2026-01-01, top 20 read\n"), ("the Boundary writes a query off its form",)),
    ("a stopping rule inside a line", PAPER_TEMPLATE, ("- Triage: ran", "- Grey scan: ran by the agent, two sources.\n- Triage: ran", "Query: \"planted combination\" in the planted index on 2026-01-01, top 20 read\n", "Query: \"planted combination\" in the planted index on 2026-01-01, top 20 read\nThe Grey stop: twenty consecutive results with nothing new.\n"), ("the grey scan ran and the Boundary carries no line Grey stop: with the stopping rule it ran under",)),
    ("a stopping rule of one letter", PAPER_TEMPLATE, ("- Triage: ran", "- Grey scan: ran by the agent, two sources.\n- Triage: ran", "Query: \"planted combination\" in the planted index on 2026-01-01, top 20 read\n", "Query: \"planted combination\" in the planted index on 2026-01-01, top 20 read\nGrey stop: x\n"), ()),
    ("a stopping rule of spaces", PAPER_TEMPLATE, ("- Triage: ran", "- Grey scan: ran by the agent, two sources.\n- Triage: ran", "Query: \"planted combination\" in the planted index on 2026-01-01, top 20 read\n", "Query: \"planted combination\" in the planted index on 2026-01-01, top 20 read\nGrey stop:  \n"), ("the grey scan ran and the Boundary carries no line Grey stop: with the stopping rule it ran under",)),
    ("a difference quoted inside a line", PAPER_TEMPLATE, ("- [planted9999]: does the planted thing another way.\n", "- [planted9999]: does the planted thing another way.\nAs said - [planted8888]: elsewhere.\n"), ()),
    ("a difference with nothing after its colon", PAPER_TEMPLATE, ("- [planted9999]: does the planted thing another way.\n", "- [planted9999]: does the planted thing another way.\n- [planted8888]:\n"), ("the difference line of [planted8888] names a work Found does not",)),
    ("differences from works of each shape that Found does not name", PAPER_TEMPLATE, ("- [planted9999]: does the planted thing another way.\n", "- [planted9999]: does the planted thing another way.\n- [a1999]: differs.\n- [ab12019]: differs.\n- [x-2019]: differs.\n- [ieee754-2019]: differs.\n- [ab-2019]: differs.\n- [abc1999d]: differs.\n"), ("the difference line of [a1999] names a work Found does not", "the difference line of [ab12019] names a work Found does not", "the difference line of [x-2019] names a work Found does not", "the difference line of [ieee754-2019] names a work Found does not", "the difference line of [ab-2019] names a work Found does not", "the difference line of [abc1999d] names a work Found does not")),
    ("a difference from a work read at second hand, its text pending", PAPER_TEMPLATE, ("- [planted9999] full\n\n## Differences\n\n- [planted9999]: does the planted thing another way.\n", "- [planted9999] secondary\n\n## Differences\n\n- [planted9999]: the full text is pending.\n"), ()),
    ("each line a block owes written as an item of a list", COUNTED_TEMPLATE, ("Nearest review: none found, the planted slice has none.", "- Nearest review: none found, the planted slice has none.", "Seeds: 1 fixed, 1 indexed, 1 found, [planted9999]", "* Seeds: 1 fixed, 1 indexed, 1 found, [planted9999]", "Screening: [the log](../screening/2026-01-01-planted-log.md)", "- Screening: [the log](../screening/2026-01-01-planted-log.md)", "Round 1: from 1,", "-  In the index: Round 1: from 1,", "Flow: retrieved 1, screened 1, entered 1, read in full 1", "- Flow: retrieved 1, screened 1, entered 1, read in full 1", "Completeness: exhausted", "- Completeness: exhausted"), ("the Boundary writes its Nearest review line as an item of a list", "the Boundary writes its Seeds line as an item of a list", "the Boundary writes its Screening line as an item of a list", "the Boundary writes its Round 1 line as an item of a list", "the Boundary writes its Flow line as an item of a list", "the Boundary writes its Completeness line as an item of a list", "the Boundary carries a line Nearest review: [key] with what this pass adds, or Nearest review: none found", "the seeds were named and the Boundary carries no line Seeds: N fixed, N indexed, N found, followed by the seeds' keys", "the citations ran and the Boundary counts each round on a line Round N: from N, candidates N, new N", "the Boundary carries a line Flow: retrieved N, screened N, entered N, read in full N before its Completeness line", "the screen ran and the Boundary carries no line Screening: [the log](../screening/YYYY-MM-DD-title.md)", "the completeness check ran and the Boundary ends with no line Completeness: exhausted or Completeness: judgment")),
    ("a query and a stopping rule written as items of a list", PAPER_TEMPLATE, ("- Triage: ran", "- Grey scan: ran by the agent, two sources.\n- Triage: ran", "Query: \"planted combination\" in the planted index on 2026-01-01, top 20 read\n", "- Query: \"planted combination\" in the planted index on 2026-01-01, top 20 read\n- Grey stop: twenty consecutive results with nothing new.\n"), ("the Boundary writes its Query line as an item of a list", "the Boundary writes its Grey stop line as an item of a list", "the quick search ran and the Boundary writes each query on a line Query: <as typed> in <where> on YYYY-MM-DD, top N read", "the grey scan ran and the Boundary carries no line Grey stop: with the stopping rule it ran under")),
    ("an owed line behind a dash with no space", PAPER_TEMPLATE, ("Seeds: 1 named, [planted9999]", "-Seeds: 1 named, [planted9999]"), ("the seeds were named and the Boundary carries no line Seeds: N named, followed by the seeds' keys",)),
    ("an owed line behind two labels", PAPER_TEMPLATE, ("Seeds: 1 named, [planted9999]", "Seeds: 1 named, [planted9999]\n- In the index: at noon: Seeds: 1 named, [planted9999]"), ()),
    ("an owed line under an item of a list", PAPER_TEMPLATE, ("Seeds: 1 named, [planted9999]", "Seeds: 1 named, [planted9999]\n- A note on the seeds\nIn full: Seeds: 1 named, [planted9999]"), ()),
    ("an owed line behind an empty label", PAPER_TEMPLATE, ("Seeds: 1 named, [planted9999]", "- : Seeds: 1 named, [planted9999]"), ("the Boundary writes its Seeds line as an item of a list", "the seeds were named and the Boundary carries no line Seeds: N named, followed by the seeds' keys")),
    ("a round with no number written as an item of a list", PAPER_TEMPLATE, ("Round 1: from 1, candidates 4, new 1", "Round 1: from 1, candidates 4, new 1\n- Round : from 1, candidates 1, new 0"), ()),
    ("a nearest review inside a line", PAPER_TEMPLATE, ("Nearest review: none found, the planted slice has none.", "The Nearest review: none found, the planted slice has none."), ("the Boundary carries a line Nearest review: [key] with what this pass adds, or Nearest review: none found",)),
    ("no nearest review, in two words", PAPER_TEMPLATE, ("Nearest review: none found, the planted slice has none.", "Nearest review: none found"), ()),
    ("no nearest review, in a longer word", PAPER_TEMPLATE, ("Nearest review: none found, the planted slice has none.", "Nearest review: none foundered here."), ("the Boundary carries a line Nearest review: [key] with what this pass adds, or Nearest review: none found",)),
    ("a nearest review by its key alone", PAPER_TEMPLATE, ("Nearest review: none found, the planted slice has none.", "Nearest review: [planted9999]"), ()),
    ("a nearest review with a key shaped a1999", PAPER_TEMPLATE, ("Nearest review: none found, the planted slice has none.", "Nearest review: [a1999], which this pass extends."), ()),
    ("a nearest review with a key shaped ab12019", PAPER_TEMPLATE, ("Nearest review: none found, the planted slice has none.", "Nearest review: [ab12019], which this pass extends."), ()),
    ("a nearest review with a key shaped x-2019", PAPER_TEMPLATE, ("Nearest review: none found, the planted slice has none.", "Nearest review: [x-2019], which this pass extends."), ()),
    ("a nearest review with a key shaped ieee754-2019", PAPER_TEMPLATE, ("Nearest review: none found, the planted slice has none.", "Nearest review: [ieee754-2019], which this pass extends."), ()),
    ("a nearest review with a key shaped ab-2019", PAPER_TEMPLATE, ("Nearest review: none found, the planted slice has none.", "Nearest review: [ab-2019], which this pass extends."), ()),
    ("a nearest review with a key shaped abc1999d", PAPER_TEMPLATE, ("Nearest review: none found, the planted slice has none.", "Nearest review: [abc1999d], which this pass extends."), ()),
    ("a nearest review with a key whose name ends in a digit", PAPER_TEMPLATE, ("Nearest review: none found, the planted slice has none.", "Nearest review: [planted99999], which this pass extends."), ()),
    ("a screening line inside a line", COUNTED_TEMPLATE, ("Screening: [the log](../screening/2026-01-01-planted-log.md)", "The Screening: [the log](../screening/2026-01-01-planted-log.md)"), ("the screen ran and the Boundary carries no line Screening: [the log](../screening/YYYY-MM-DD-title.md)",)),
    ("a screening line with words after it", COUNTED_TEMPLATE, ("Screening: [the log](../screening/2026-01-01-planted-log.md)", "Screening: [the log](../screening/2026-01-01-planted-log.md) and more"), ("the screen ran and the Boundary carries no line Screening: [the log](../screening/YYYY-MM-DD-title.md)",)),
    ("a screening line with spaces after it", COUNTED_TEMPLATE, ("Screening: [the log](../screening/2026-01-01-planted-log.md)", "Screening: [the log](../screening/2026-01-01-planted-log.md)  "), ()),
    ("a screening line whose link has no words", COUNTED_TEMPLATE, ("Screening: [the log](../screening/2026-01-01-planted-log.md)", "Screening: [](../screening/2026-01-01-planted-log.md)"), ("the screen ran and the Boundary carries no line Screening: [the log](../screening/YYYY-MM-DD-title.md)",)),
    ("a screening line whose link has no target", COUNTED_TEMPLATE, ("Screening: [the log](../screening/2026-01-01-planted-log.md)", "Screening: [the log]()"), ("the screen ran and the Boundary carries no line Screening: [the log](../screening/YYYY-MM-DD-title.md)",)),
    ("a screening line whose target holds a space", COUNTED_TEMPLATE, ("Screening: [the log](../screening/2026-01-01-planted-log.md)", "Screening: [the log](../screening/2026-01-01 planted-log.md)"), ("the screen ran and the Boundary carries no line Screening: [the log](../screening/YYYY-MM-DD-title.md)",)),
    ("a screening log read through an anchor", COUNTED_TEMPLATE, ("Screening: [the log](../screening/2026-01-01-planted-log.md)", "Screening: [the log](../screening/2026-01-01-planted-log.md#rows)"), ()),
    ("a screening log of many rows", COUNTED_TEMPLATE, ("Screening: [the log](../screening/2026-01-01-planted-log.md)", "Screening: [the log](../screening/2026-01-01-planted-rows.md)", "Flow: retrieved 1, screened 1, entered 1, read in full 1", "Flow: retrieved 9, screened 3, entered 1, read in full 1"), ()),
    ("a screening log of many rows, counted one short", COUNTED_TEMPLATE, ("Screening: [the log](../screening/2026-01-01-planted-log.md)", "Screening: [the log](../screening/2026-01-01-planted-rows.md)", "Flow: retrieved 1, screened 1, entered 1, read in full 1", "Flow: retrieved 9, screened 2, entered 1, read in full 1"), ("the funnel says screened 2 but the log passes 3 record(s) at the abstract stage",)),
    ("a screening log with no row", COUNTED_TEMPLATE, ("Screening: [the log](../screening/2026-01-01-planted-log.md)", "Screening: [the log](../screening/2026-01-01-planted-empty.md)", "Flow: retrieved 1, screened 1, entered 1, read in full 1", "Flow: retrieved 9, screened 5, entered 1, read in full 1"), ()),
    ("a completeness line inside a line", COUNTED_TEMPLATE, ("Completeness: exhausted", "Its Completeness: judgment"), ("the completeness check ran and the Boundary ends with no line Completeness: exhausted or Completeness: judgment",)),
    ("a completeness line with words after it", COUNTED_TEMPLATE, ("Completeness: exhausted", "Completeness: judgment, mostly"), ("the completeness check ran and the Boundary ends with no line Completeness: exhausted or Completeness: judgment",)),
    ("a completeness line with spaces after it", COUNTED_TEMPLATE, ("Completeness: exhausted", "Completeness: exhausted  "), ()),
    ("a pass that serves two questions, one of them unasked", REVIEW_TEMPLATE, ("of question 1.", "of question 1 and question 12."), ("serves question 12, which docs/QUESTIONS.md does not ask",)),
    ("a pass that serves a question in capitals", REVIEW_TEMPLATE, ("of question 1.", "of Question 1."), ()),
    ("a pass that serves a question inside a longer word", REVIEW_TEMPLATE, ("of question 1.", "of subquestion 1."), ("the Slice names no question by number",)),
    ("a pass that serves a question whose number runs into a word", REVIEW_TEMPLATE, ("of question 1.", "of question 1a."), ("the Slice names no question by number",)),
    ("a pass that extends another from a day before it", REVIEW_TEMPLATE, ("Date: 2026-01-01", "Date: 2026-01-02", "First pass over the planted slice of question 1.", "Extends [the prior pass](2025-12-01-planted-prior.md) over the planted slice of question 1 from 2025-11-01."), ()),
    ("a pass that extends another from the day it ran", REVIEW_TEMPLATE, ("Date: 2026-01-01", "Date: 2026-01-02", "First pass over the planted slice of question 1.", "Extends [the prior pass](2025-12-01-planted-prior.md) over the planted slice of question 1 from 2025-12-01."), ("extends from 2025-12-01, on or after 2025-12-01, the day the prior pass ran",)),
    ("a pass that extends another from a day that is none", REVIEW_TEMPLATE, ("Date: 2026-01-01", "Date: 2026-01-02", "First pass over the planted slice of question 1.", "Extends [the prior pass](2025-12-01-planted-prior.md) over the planted slice of question 1 from 2025-13-01."), ("extends from 2025-13-01, which is not a date",)),
    ("a pass that extends another, its day inside a longer word", REVIEW_TEMPLATE, ("Date: 2026-01-01", "Date: 2026-01-02", "First pass over the planted slice of question 1.", "Extends [the prior pass](2025-12-01-planted-prior.md) over the planted slice of question 1 therefrom 2025-11-01."), ("the Slice names the date it extends from, as from YYYY-MM-DD, set before the day the prior pass ran by the lag of the index searched",)),
    ("a pass that extends another, its day run into a digit", REVIEW_TEMPLATE, ("Date: 2026-01-01", "Date: 2026-01-02", "First pass over the planted slice of question 1.", "Extends [the prior pass](2025-12-01-planted-prior.md) over the planted slice of question 1 from 2025-11-011."), ("the Slice names the date it extends from, as from YYYY-MM-DD, set before the day the prior pass ran by the lag of the index searched",)),
    ("a pass that extends one the folder lacks", REVIEW_TEMPLATE, ("Date: 2026-01-01", "Date: 2026-01-02", "First pass over the planted slice of question 1.", "Extends [the prior pass](2025-12-01-planted-nowhere.md) over the planted slice of question 1 from 2025-11-01."), ("extends 2025-12-01-planted-nowhere.md, which does not exist",)),
    ("a pass that extends another through an anchor", REVIEW_TEMPLATE, ("Date: 2026-01-01", "Date: 2026-01-02", "First pass over the planted slice of question 1.", "Extends [the prior pass](2025-12-01-planted-prior.md#found) over the planted slice of question 1 from 2025-11-01."), ()),
    ("a pass that links a document of another folder and no pass", REVIEW_TEMPLATE, ("Date: 2026-01-01", "Date: 2026-01-02", "First pass over the planted slice of question 1.", "Follows [the questions](../QUESTIONS.md) over the planted slice of question 1 from 2025-11-01."), ("the Slice names the prior pass it extends or says First pass",)),
    ("a fetch pending for a work read by its abstract", REVIEW_TEMPLATE, ("- Read: ran by the agent, the one work whole.\n", "- Fetch: handed to the owner, pending, [planted9999].\n- Read: ran by the agent, the one work whole.\n", "- [planted9999] full", "- [planted9999] abstract"), ()),
    ("a fetch pending for a work Found does not name", REVIEW_TEMPLATE, ("- Read: ran by the agent, the one work whole.\n", "- Fetch: handed to the owner, pending, [planted8888].\n- Read: ran by the agent, the one work whole.\n"), ("the fetch of [planted8888] is pending, and Found does not hold it below full depth",)),
    ("a fetch pending whose key stands in a code span", REVIEW_TEMPLATE, ("- Read: ran by the agent, the one work whole.\n", "- Fetch: handed to the owner, pending, `[planted9999]`.\n- Read: ran by the agent, the one work whole.\n", "- [planted9999] full", "- [planted9999] abstract"), ("a fetch is pending and its line names no key",)),
    ("a second reader whose log stands in another folder", COUNTED_TEMPLATE, ("../screening/2026-01-01-planted-log-second-look.md", "../QUESTIONS.md"), ("the second reader ran and its line links no log the screening folder holds",)),
    ("a second reader whose log the folder lacks", COUNTED_TEMPLATE, ("../screening/2026-01-01-planted-log-second-look.md", "../screening/2026-01-01-planted-nowhere.md"), ("the second reader ran and its line links no log the screening folder holds",)),
    ("a second reader whose log is read through an anchor", COUNTED_TEMPLATE, ("planted-log-second-look.md", "planted-log-second-look.md#rows"), ()),
    ("checks handed over and returned with no word of retraction", REVIEW_TEMPLATE, ("- Checks: ran by the agent, every key resolves, none retracted.", "- Checks: handed to the owner, returned, every key resolves."), ("the Checks line answers for retraction, none retracted or the key and the day its publisher withdrew it",)),
    ("checks still pending with no word of retraction", REVIEW_TEMPLATE, ("- Checks: ran by the agent, every key resolves, none retracted.", "- Checks: handed to the owner, pending."), ()),
    ("checks that name a retracted key", REVIEW_TEMPLATE, ("none retracted.", "[planted9999] retracted on 2025-01-01."), ()),
    ("an owed line quoted inside a line", PAPER_TEMPLATE, ("Seeds: 1 named, [planted9999]", "Seeds: 1 named, [planted9999]\nAs counted - Seeds: 1 named, [planted9999] - above."), ()),
    ("a fetch pending for a key between two code spans", REVIEW_TEMPLATE, ("- Read: ran by the agent, the one work whole.\n", "- Fetch: handed to the owner, pending, `first` [planted9999] `second`.\n- Read: ran by the agent, the one work whole.\n", "- [planted9999] full", "- [planted9999] abstract"), ()),
    ("a fetch pending for a key between two empty code spans", REVIEW_TEMPLATE, ("- Read: ran by the agent, the one work whole.\n", "- Fetch: handed to the owner, pending, `` [planted9999] ``.\n- Read: ran by the agent, the one work whole.\n", "- [planted9999] full", "- [planted9999] abstract"), ()),
    ("a fetch pending for a key between an empty fence and a fence", REVIEW_TEMPLATE, ("- Read: ran by the agent, the one work whole.\n", "- Fetch: handed to the owner, pending, `````` [planted9999] ```x```.\n- Read: ran by the agent, the one work whole.\n", "- [planted9999] full", "- [planted9999] abstract"), ()),
    ("a counted pass whose Found holds a stray mark on two of its lines", COUNTED_TEMPLATE, ("- [planted9999] full", "A stray ` mark.\n- [planted9999] full\nAnother ` mark."), ()),
    ("a counted pass whose Found shows the form of a key in a fenced block", COUNTED_TEMPLATE, ("- [planted9999] full", "- [planted9999] full\n\n```text\n[planted8888] is the form of a key.\n```"), ()),
    ("a second reader whose log's name holds a space", COUNTED_TEMPLATE, ("../screening/2026-01-01-planted-log-second-look.md", "../screening/2026-01-01 planted spaced.md"), ("the second reader ran and its line links no log the screening folder holds",)),
    ("seeds tested, none fixed and none listed", COUNTED_TEMPLATE, ("Seeds: 1 fixed, 1 indexed, 1 found, [planted9999]", "Seeds: 0 fixed, 0 indexed, 0 found"), ()),
    ("the reading as it stands", REVIEW_TEMPLATE, (), ()),
    ("a pass with no date", REVIEW_TEMPLATE, ("Date: 2026-01-01\n", ""), ("no Date line",)),
    ("a pass with no Chain", REVIEW_TEMPLATE, ("## Chain", "## Links"), ("section '## Chain' missing", "block Scope did not run", "block Checks did not run", "block Fold did not run", "is named a reading and its chain did not run Read, which that type cannot go without")),
    ("a pass that names no type", REVIEW_TEMPLATE, ("Path: reading\n", ""), ("names no type the rulebook lists",)),
    ("a pass of a type the rulebook lacks", REVIEW_TEMPLATE, ("Path: reading", "Path: scoping read"), ("names no type the rulebook lists",)),
    ("a chain that names a block of its own", REVIEW_TEMPLATE, ("- Read: ran by the agent, the one work whole.\n", "- Read: ran by the agent, the one work whole.\n- Browse: ran by the agent, around the slice.\n"), ("the chain names Browse, which is no block of the rulebook",)),
    ("a block that says no state", REVIEW_TEMPLATE, ("- Read: ran by the agent,", "- Read: ran,"), ("block Read says no state", "is named a reading and its chain did not run Read, which that type cannot go without")),
    ("a block skipped with no reason", REVIEW_TEMPLATE, ("- Read: ran by the agent, the one work whole.\n", "- Read: ran by the agent, the one work whole.\n- Fetch: skipped.\n"), ("block Fetch is skipped without a reason",)),
    ("a chain with no Scope", REVIEW_TEMPLATE, ("- Scope: ran by the owner, the planted slice.\n", ""), ("block Scope did not run",)),
    ("a chain with no Fold", REVIEW_TEMPLATE, ("- Fold: ran by the agent, the ledger did not move.\n", ""), ("block Fold did not run",)),
    ("a chain with no Checks", REVIEW_TEMPLATE, ("- Checks: ran by the agent, every key resolves, none retracted.\n", ""), ("block Checks did not run",)),
    ("a chain whose Checks were skipped", REVIEW_TEMPLATE, ("- Checks: ran by the agent, every key resolves, none retracted.", "- Checks: skipped, no time this pass."), ("block Checks did not run",)),
    ("checks that say nothing of retraction", REVIEW_TEMPLATE, (", none retracted.", "."), ("the Checks line answers for retraction, none retracted or the key and the day its publisher withdrew it",)),
    ("a reading named a paper review", REVIEW_TEMPLATE, ("Path: reading", "Path: paper review"), ("is named a paper review and its chain did not run Seeds, Reviews, Citations, Quick search, Triage, Novelty hunt, which that type cannot go without; the chain as it ran is one of reading, custom",)),
    ("a reading that entered nothing", REVIEW_TEMPLATE, ("- [planted9999] full", "Nothing was entered."), ("Read ran and Found names no work",)),
    ("a key written with no depth", REVIEW_TEMPLATE, ("- [planted9999] full", "[planted9999], read in full."), ("Found names [planted9999] without its depth", "Read ran and Found names no work")),
    ("a key in a table with no depth", REVIEW_TEMPLATE, ("- [planted9999] full", "| Key | Facet |\n| --- | --- |\n| [planted9999] | x |"), ("Found names [planted9999] without its depth", "Read ran and Found names no work")),
    ("a reading whose Found is a table", REVIEW_TEMPLATE, ("- [planted9999] full", "| Key | Depth | Facet |\n| --- | --- | --- |\n| [planted9999] | full | x |"), ()),
    ("a pass that extends one it does not link", REVIEW_TEMPLATE, ("First pass over the planted slice of question 1.", "Extends an earlier pass of question 1."), ("the Slice names the prior pass it extends or says First pass", "the Slice names the date it extends from, as from YYYY-MM-DD, set before the day the prior pass ran by the lag of the index searched")),
    ("a pass that extends one the folder lacks, with no day", REVIEW_TEMPLATE, ("First pass over the planted slice of question 1.", "Extends [an earlier pass](2025-01-01-nothing-here.md) of question 1."), ("extends 2025-01-01-nothing-here.md, which does not exist", "the Slice names the date it extends from, as from YYYY-MM-DD, set before the day the prior pass ran by the lag of the index searched")),
    ("a pass that serves no question", REVIEW_TEMPLATE, ("the planted slice of question 1.", "the planted slice."), ("the Slice names no question by number",)),
    ("a pass that serves a question the file does not ask", REVIEW_TEMPLATE, ("of question 1.", "of question 99."), ("serves question 99, which docs/QUESTIONS.md does not ask",)),
    ("a reading that counts a funnel", REVIEW_TEMPLATE, ("## Found", "## Boundary\n\nFlow: retrieved 1, screened 1, entered 1, read in full 1\n\n## Found"), ("counts a funnel, and a funnel is counted by a string search that was screened",)),
    ("a reading that says its boundary is exhausted", REVIEW_TEMPLATE, ("## Found", "## Boundary\n\nCompleteness: exhausted\n\n## Found"), ("a boundary is exhausted only where the chain ran the systematic review's core whole, none of it skipped or pending, and its last round of citations entered nothing",)),
    ("a reading that writes a query off its form", REVIEW_TEMPLATE, ("## Found", "## Boundary\n\nQuery: a planted one, top 20\n\n## Found"), ("the Boundary writes a query off its form",)),
    ("a reading that writes a query in its form", REVIEW_TEMPLATE, ("## Found", "## Boundary\n\nQuery: \"planted combination\" in the planted index on 2026-01-01, top 20 read\n\n## Found"), ()),
    ("a fetch pending for a work read in full", REVIEW_TEMPLATE, ("- Read: ran by the agent, the one work whole.\n", "- Fetch: handed to the owner, pending, [planted9999].\n- Read: ran by the agent, the one work whole.\n"), ("the fetch of [planted9999] is pending, and Found does not hold it below full depth",)),
    ("a fetch pending that names no key", REVIEW_TEMPLATE, ("- Read: ran by the agent, the one work whole.\n", "- Fetch: handed to the owner, pending, one paper.\n- Read: ran by the agent, the one work whole.\n"), ("a fetch is pending and its line names no key",)),
    ("the paper review as it stands", PAPER_TEMPLATE, (), ()),
    ("a paper review with no nearest review", PAPER_TEMPLATE, ("Nearest review: none found, the planted slice has none.\n", ""), ("the Boundary carries a line Nearest review: [key] with what this pass adds, or Nearest review: none found",)),
    ("a nearest review named in words", PAPER_TEMPLATE, ("Nearest review: none found, the planted slice has none.", "Nearest review: a survey somebody wrote."), ("the Boundary carries a line Nearest review: [key] with what this pass adds, or Nearest review: none found",)),
    ("a nearest review by its key with what the pass adds", PAPER_TEMPLATE, ("Nearest review: none found, the planted slice has none.", "Nearest review: [planted9999], which covered the slice to 2025; this pass adds the year since."), ()),
    ("a paper review with no seeds line", PAPER_TEMPLATE, ("Seeds: 1 named, [planted9999]\n", ""), ("the seeds were named and the Boundary carries no line Seeds: N named, followed by the seeds' keys",)),
    ("a paper review whose seeds are counted as a tested search counts them", PAPER_TEMPLATE, ("Seeds: 1 named, [planted9999]", "Seeds: 1 fixed, 1 indexed, 1 found, [planted9999]"), ("the seeds were named and the Boundary carries no line Seeds: N named, followed by the seeds' keys",)),
    ("two seeds counted and one named", PAPER_TEMPLATE, ("Seeds: 1 named, [planted9999]", "Seeds: 2 named, [planted9999]"), ("the seeds line says 2 named but names 1 key(s)",)),
    ("a seed Found does not name", PAPER_TEMPLATE, ("Seeds: 1 named, [planted9999]", "Seeds: 1 named, [planted8888]"), ("seed [planted8888] is not among the keys Found names",)),
    ("a seed marked mis-chosen that Found names", PAPER_TEMPLATE, ("Seeds: 1 named, [planted9999]", "Seeds: 1 named, [planted9999] (mis-chosen)"), ("seed [planted9999] is marked mis-chosen and still among the keys Found names",)),
    ("two seeds, one mis-chosen and left out of Found", PAPER_TEMPLATE, ("Seeds: 1 named, [planted9999]", "Seeds: 2 named, [planted9999], [planted8888] (mis-chosen)"), ()),
    ("the seeds line written as an item of a list", PAPER_TEMPLATE, ("Seeds: 1 named, [planted9999]", "- Seeds: 1 named, [planted9999]"), ("the Boundary writes its Seeds line as an item of a list", "the seeds were named and the Boundary carries no line Seeds: N named, followed by the seeds' keys")),
    ("a round written as an item of a list behind a label", PAPER_TEMPLATE, ("Round 1: from 1,", "- Citations, in the planted index: Round 1: from 1,"), ("the Boundary writes its Round 1 line as an item of a list", "the rounds are numbered from one in the order they ran, and round 2 stands where round 1 belongs")),
    ("a paper review with no rounds", PAPER_TEMPLATE, ("Round 1: from 1, candidates 4, new 1\nRound 2: from 1, candidates 2, new 0\n", ""), ("the citations ran and the Boundary counts each round on a line Round N: from N, candidates N, new N",)),
    ("a round whose candidates are a word", PAPER_TEMPLATE, ("candidates 4, new 1", "candidates four, new 1"), ("the citations ran and the Boundary counts each round on a line Round N: from N, candidates N, new N",)),
    ("a third round where the second belongs", PAPER_TEMPLATE, ("Round 2: from 1,", "Round 3: from 1,"), ("the rounds are numbered from one in the order they ran, and round 3 stands where round 2 belongs",)),
    ("a round that enters more than it found", PAPER_TEMPLATE, ("candidates 4, new 1", "candidates 4, new 5"), ("round 1 entered 5 of 4 candidates",)),
    ("a round that enters nothing before the last", PAPER_TEMPLATE, ("candidates 4, new 1", "candidates 4, new 0"), ("round 1 entered nothing and another round follows it",)),
    ("a quick search with no query", PAPER_TEMPLATE, ("Query: \"planted combination\" in the planted index on 2026-01-01, top 20 read\n", ""), ("the quick search ran and the Boundary writes each query on a line Query: <as typed> in <where> on YYYY-MM-DD, top N read",)),
    ("a query with no index and no day", PAPER_TEMPLATE, ("Query: \"planted combination\" in the planted index on 2026-01-01, top 20 read\n", "Query: planted combination, top 20\n"), ("the Boundary writes a query off its form",)),
    ("a second query off its form", PAPER_TEMPLATE, ("Query: \"planted combination\" in the planted index on 2026-01-01, top 20 read\n", "Query: \"planted combination\" in the planted index on 2026-01-01, top 20 read\nQuery: a second one, top 20\n"), ("the Boundary writes a query off its form",)),
    ("a novelty hunt with no Differences", PAPER_TEMPLATE, ("## Differences", "## Neighbors"), ("the novelty hunt ran and the record has no section '## Differences'",)),
    ("a difference from a work Found does not name", PAPER_TEMPLATE, ("- [planted9999]: does", "- [planted8888]: does"), ("the difference line of [planted8888] names a work Found does not",)),
    ("a difference that rests on an abstract", PAPER_TEMPLATE, ("- [planted9999] full", "- [planted9999] abstract"), ("the difference line of [planted9999] rests on a work read at abstract depth",)),
    ("a difference from a work whose full text is pending", PAPER_TEMPLATE, ("- [planted9999] full\n\n## Differences\n\n- [planted9999]: does", "- [planted9999] abstract\n\n## Differences\n\n- [planted9999]: the full text is pending, and by its abstract it does"), ()),
    ("a grey scan with no stopping rule", PAPER_TEMPLATE, ("- Triage: ran", "- Grey scan: ran by the agent, two sources.\n- Triage: ran"), ("the grey scan ran and the Boundary carries no line Grey stop: with the stopping rule it ran under",)),
    ("a grey scan with its stopping rule", PAPER_TEMPLATE, ("- Triage: ran", "- Grey scan: ran by the agent, two sources.\n- Triage: ran", "Query: \"planted combination\" in the planted index on 2026-01-01, top 20 read\n", "Query: \"planted combination\" in the planted index on 2026-01-01, top 20 read\nGrey stop: twenty consecutive results with nothing new.\n"), ()),
    ("a paper review with no novelty hunt", PAPER_TEMPLATE, ("- Novelty hunt: ran by the agent, one neighbor.\n", ""), ("is named a paper review and its chain did not run Novelty hunt, which that type cannot go without; the chain as it ran is one of reading, feasibility scan, custom",)),
    ("the systematic review as it stands", COUNTED_TEMPLATE, (), ()),
    ("a rapid review with its concessions written", COUNTED_TEMPLATE, ("Path: systematic review", "Path: rapid review", "- Second reader: ran by the agent, the same record in [the second log](../screening/2026-01-01-planted-log-second-look.md).\n", "- Second reader: skipped, one reader screened.\n", "- Citations: ran by the agent, one round.\n", "- Citations: skipped, the date left no time.\n", "- Completeness check: ran by the agent, against the planted list.\n", "- Completeness check: skipped, no list was at hand.\n", "Round 1: from 1, candidates 3, new 0\n", "", "Completeness: exhausted", "Completeness: judgment"), ()),
    ("a rapid review with no line for its second reader", COUNTED_TEMPLATE, ("Path: systematic review", "Path: rapid review", "- Second reader: ran by the agent, the same record in [the second log](../screening/2026-01-01-planted-log-second-look.md).\n", "- Second reader: skipped, one reader screened.\n", "- Citations: ran by the agent, one round.\n", "- Citations: skipped, the date left no time.\n", "- Completeness check: ran by the agent, against the planted list.\n", "- Completeness check: skipped, no list was at hand.\n", "Round 1: from 1, candidates 3, new 0\n", "", "Completeness: exhausted", "Completeness: judgment", "- Second reader: skipped, one reader screened.\n", ""), ("a rapid review writes a line for every block of the systematic review's core, run or skipped with its reason, and Second reader has none",)),
    ("a systematic review whose second reader was skipped", COUNTED_TEMPLATE, ("- Second reader: ran by the agent, the same record in [the second log](../screening/2026-01-01-planted-log-second-look.md).\n", "- Second reader: skipped, no second reader was at hand.\n"), ("is named a systematic review and its chain did not run Second reader, which that type cannot go without", "a boundary is exhausted only where the chain ran the systematic review's core whole, none of it skipped or pending, and its last round of citations entered nothing")),
    ("an exhausted boundary whose second reader is still out", COUNTED_TEMPLATE, ("- Second reader: ran by the agent, the same record in [the second log](../screening/2026-01-01-planted-log-second-look.md).\n", "- Second reader: handed to the owner, pending, the same record.\n"), ("a boundary is exhausted only where the chain ran the systematic review's core whole, none of it skipped or pending, and its last round of citations entered nothing",)),
    ("a second reader that links no log", COUNTED_TEMPLATE, ("- Second reader: ran by the agent, the same record in [the second log](../screening/2026-01-01-planted-log-second-look.md).\n", "- Second reader: ran by the agent, a sample of one.\n"), ("the second reader ran and its line links no log the screening folder holds",)),
    ("an exhausted boundary whose last round entered one", COUNTED_TEMPLATE, ("candidates 3, new 0", "candidates 3, new 1"), ("a boundary is exhausted only where the chain ran the systematic review's core whole, none of it skipped or pending, and its last round of citations entered nothing",)),
    ("an exhausted boundary with no round", COUNTED_TEMPLATE, ("Round 1: from 1, candidates 3, new 0\n", ""), ("the citations ran and the Boundary counts each round on a line Round N: from N, candidates N, new N", "a boundary is exhausted only where the chain ran the systematic review's core whole, none of it skipped or pending, and its last round of citations entered nothing")),
    ("a completeness check with no line", COUNTED_TEMPLATE, ("Completeness: exhausted\n", ""), ("the completeness check ran and the Boundary ends with no line Completeness: exhausted or Completeness: judgment",)),
    ("a counted search with no funnel", COUNTED_TEMPLATE, ("Flow: retrieved 1, screened 1, entered 1, read in full 1\n", ""), ("the Boundary carries a line Flow: retrieved N, screened N, entered N, read in full N before its Completeness line",)),
    ("a funnel that rises at its first step", COUNTED_TEMPLATE, ("Flow: retrieved 1, screened 1,", "Flow: retrieved 1, screened 2,"), ("the funnel never rises, retrieved 1, screened 2, entered 1, read in full 1", "the funnel says screened 2 but the log passes 1 record(s) at the abstract stage")),
    ("a funnel that enters none where Found names one", COUNTED_TEMPLATE, ("Flow: retrieved 1, screened 1, entered 1, read in full 1", "Flow: retrieved 3, screened 1, entered 0, read in full 0"), ("the funnel says entered 0 but Found names 1 key(s)", "the funnel says read in full 0 but Found marks 1 key(s) full")),
    ("a funnel that reads none in full where Found marks one", COUNTED_TEMPLATE, ("read in full 1", "read in full 0"), ("the funnel says read in full 0 but Found marks 1 key(s) full",)),
    ("a tested search whose seeds are only named", COUNTED_TEMPLATE, ("Seeds: 1 fixed, 1 indexed, 1 found, [planted9999]", "Seeds: 1 named, [planted9999]"), ("the seeds were named and the Boundary carries no line Seeds: N fixed, N indexed, N found, followed by the seeds' keys",)),
    ("seeds tested that rise at their second step", COUNTED_TEMPLATE, ("Seeds: 1 fixed, 1 indexed, 1 found,", "Seeds: 1 fixed, 2 indexed, 1 found,"), ("the seeds never rise, fixed 1, indexed 2, found 1",)),
    ("a screen with no screening line", COUNTED_TEMPLATE, ("Screening: [the log](../screening/2026-01-01-planted-log.md)\n", ""), ("the screen ran and the Boundary carries no line Screening: [the log](../screening/YYYY-MM-DD-title.md)",)),
    ("a screening line that links nothing", COUNTED_TEMPLATE, ("Screening: [the log](../screening/2026-01-01-planted-log.md)", "Screening: none"), ("the screen ran and the Boundary carries no line Screening: [the log](../screening/YYYY-MM-DD-title.md)",)),
    ("a screening log the folder lacks", COUNTED_TEMPLATE, ("Screening: [the log](../screening/2026-01-01-planted-log.md)", "Screening: [the log](../screening/2025-01-01-nothing-here.md)"), ("names a screening log ../screening/2025-01-01-nothing-here.md, which does not exist",)),
    ("a screening log outside the screening folder", COUNTED_TEMPLATE, ("Screening: [the log](../screening/2026-01-01-planted-log.md)", "Screening: [the log](../QUESTIONS.md)"), ("the screening log ../QUESTIONS.md lives outside docs/screening/, the one folder that holds one",)),
    ("a mapping study whose Found is a list", COUNTED_TEMPLATE, ("Path: systematic review", "Path: mapping study"), ("a mapping study writes Found as a table, the key, its depth and the facets it classified by",)),
    ("a mapping study whose Found is a table", COUNTED_TEMPLATE, ("Path: systematic review", "Path: mapping study", "- [planted9999] full", "| Key | Depth | Facet |\n| --- | --- | --- |\n| [planted9999] | full | x |"), ()),
    ("a multivocal review with no grey scan", COUNTED_TEMPLATE, ("Path: systematic review", "Path: multivocal review"), ("is named a multivocal review and its chain did not run Grey scan, which that type cannot go without", "a multivocal review writes Found as a table, the key, its depth and the facets it classified by")),
    ("a multivocal review whose Found is a list", COUNTED_TEMPLATE, ("- Citations: ran by the agent, one round.\n", "- Grey scan: ran by the agent, two sources.\n- Citations: ran by the agent, one round.\n", "Round 1: from 1,", "Grey stop: twenty consecutive results with nothing new.\nRound 1: from 1,", "Path: systematic review", "Path: multivocal review"), ("a multivocal review writes Found as a table, the key, its depth and the facets it classified by",)),
    ("a multivocal review whose Found is a table", COUNTED_TEMPLATE, ("- Citations: ran by the agent, one round.\n", "- Grey scan: ran by the agent, two sources.\n- Citations: ran by the agent, one round.\n", "Round 1: from 1,", "Grey stop: twenty consecutive results with nothing new.\nRound 1: from 1,", "Path: systematic review", "Path: multivocal review", "- [planted9999] full", "| Key | Depth | Facet |\n| --- | --- | --- |\n| [planted9999] | full | x |"), ()),
    ("a systematic review with no line for its second reader", COUNTED_TEMPLATE, ("- Second reader: ran by the agent, the same record in [the second log](../screening/2026-01-01-planted-log-second-look.md).\n", ""), ("is named a systematic review and its chain did not run Second reader, which that type cannot go without", "a systematic review writes a line for every block of the systematic review's core, run or skipped with its reason, and Second reader has none", "a boundary is exhausted only where the chain ran the systematic review's core whole, none of it skipped or pending, and its last round of citations entered nothing")),
    ("a mapping study with no line for its second reader", COUNTED_TEMPLATE, ("Path: systematic review", "Path: mapping study", "- Second reader: ran by the agent, the same record in [the second log](../screening/2026-01-01-planted-log-second-look.md).\n", ""), ("a mapping study writes a line for every block of the systematic review's core, run or skipped with its reason, and Second reader has none", "a mapping study writes Found as a table, the key, its depth and the facets it classified by", "a boundary is exhausted only where the chain ran the systematic review's core whole, none of it skipped or pending, and its last round of citations entered nothing")),
    ("a multivocal review with no line for its second reader", COUNTED_TEMPLATE, ("Path: systematic review", "Path: multivocal review", "- Second reader: ran by the agent, the same record in [the second log](../screening/2026-01-01-planted-log-second-look.md).\n", ""), ("is named a multivocal review and its chain did not run Grey scan, which that type cannot go without", "a multivocal review writes a line for every block of the systematic review's core, run or skipped with its reason, and Second reader has none", "a multivocal review writes Found as a table, the key, its depth and the facets it classified by", "a boundary is exhausted only where the chain ran the systematic review's core whole, none of it skipped or pending, and its last round of citations entered nothing")),
    ("a tertiary review with no line for its second reader", COUNTED_TEMPLATE, ("Path: systematic review", "Path: tertiary review", "- Second reader: ran by the agent, the same record in [the second log](../screening/2026-01-01-planted-log-second-look.md).\n", ""), ("a tertiary review writes a line for every block of the systematic review's core, run or skipped with its reason, and Second reader has none", "a boundary is exhausted only where the chain ran the systematic review's core whole, none of it skipped or pending, and its last round of citations entered nothing")),
    ("a custom pass that ran the counted search", COUNTED_TEMPLATE, ("Path: systematic review", "Path: custom"), ()),
    ("a custom pass that counts a funnel with no screen", COUNTED_TEMPLATE, ("Path: systematic review", "Path: custom", "- Screen: ran by the agent, one record.\n", ""), ("counts a funnel, and a funnel is counted by a string search that was screened", "a boundary is exhausted only where the chain ran the systematic review's core whole, none of it skipped or pending, and its last round of citations entered nothing")),
    ("a custom pass that counts a funnel with no string search", COUNTED_TEMPLATE, ("Path: systematic review", "Path: custom", "- String search: ran by the agent, one string in one index.\n", ""), ("the seeds were named and the Boundary carries no line Seeds: N named, followed by the seeds' keys", "counts a funnel, and a funnel is counted by a string search that was screened", "a boundary is exhausted only where the chain ran the systematic review's core whole, none of it skipped or pending, and its last round of citations entered nothing")),
    ("a boundary of judgment whose second reader is still out", COUNTED_TEMPLATE, ("- Second reader: ran by the agent, the same record in [the second log](../screening/2026-01-01-planted-log-second-look.md).\n", "- Second reader: handed to the owner, pending, the same record.\n", "Completeness: exhausted", "Completeness: judgment"), ()),
    ("a string search handed over and returned", COUNTED_TEMPLATE, ("- String search: ran by the agent, one string in one index.\n", "- String search: handed to the owner, returned, one string in a licensed index.\n"), ()),
    ("a pass that extends another and names no day", REVIEW_TEMPLATE, ("Date: 2026-01-01", "Date: 2026-01-02", "First pass over the planted slice of question 1.", "Extends [the prior pass](2025-12-01-planted-prior.md) over the planted slice of question 1."), ("the Slice names the date it extends from, as from YYYY-MM-DD, set before the day the prior pass ran by the lag of the index searched",)),
    ("a pass that extends another, a document of another kind linked beside it", REVIEW_TEMPLATE, ("Date: 2026-01-01", "Date: 2026-01-02", "First pass over the planted slice of question 1.", "Extends [the prior pass](2025-12-01-planted-prior.md) over the planted slice of question 1 from 2025-11-01. Its questions stand in [the questions file](../QUESTIONS.md)."), ()),
    ("a pass that extends a file of its folder that is no record", REVIEW_TEMPLATE, ("Date: 2026-01-01", "Date: 2026-01-02", "First pass over the planted slice of question 1.", "Extends the reading kept in [the notes](notes.txt) over the planted slice of question 1 from 2025-11-01."), ("the Slice names the prior pass it extends or says First pass",)),
    ("a feasibility scan with every block of its core", PAPER_TEMPLATE, ("Path: paper review", "Path: feasibility scan"), ()),
    ("a feasibility scan that ran no reviews", PAPER_TEMPLATE, ("Path: paper review", "Path: feasibility scan", "- Reviews: ran by the agent, none stands near.\n", ""), ("is named a feasibility scan and its chain did not run Reviews, which that type cannot go without",)),
    ("a feasibility scan that ran no quick search", PAPER_TEMPLATE, ("Path: paper review", "Path: feasibility scan", "- Quick search: ran by the agent, one query.\n", ""), ("is named a feasibility scan and its chain did not run Quick search, which that type cannot go without",)),
    ("a feasibility scan that ran no triage", PAPER_TEMPLATE, ("Path: paper review", "Path: feasibility scan", "- Triage: ran by the agent, one core work.\n", ""), ("is named a feasibility scan and its chain did not run Triage, which that type cannot go without; the chain as it ran is one of reading, novelty check, custom",)),
    ("a feasibility scan that read nothing", PAPER_TEMPLATE, ("Path: paper review", "Path: feasibility scan", "- Read: ran by the agent, the core work whole.\n", ""), ("is named a feasibility scan and its chain did not run Read, which that type cannot go without",)),
    ("a paper review that ran no seeds", PAPER_TEMPLATE, ("- Seeds: ran by the owner, one work.\n", ""), ("is named a paper review and its chain did not run Seeds, which that type cannot go without",)),
    ("a paper review that ran no reviews", PAPER_TEMPLATE, ("- Reviews: ran by the agent, none stands near.\n", ""), ("is named a paper review and its chain did not run Reviews, which that type cannot go without",)),
    ("a paper review that ran no citations", PAPER_TEMPLATE, ("- Citations: ran by the agent, two rounds.\n", ""), ("is named a paper review and its chain did not run Citations, which that type cannot go without",)),
    ("a paper review that ran no quick search", PAPER_TEMPLATE, ("- Quick search: ran by the agent, one query.\n", ""), ("is named a paper review and its chain did not run Quick search, which that type cannot go without",)),
    ("a paper review that ran no triage", PAPER_TEMPLATE, ("- Triage: ran by the agent, one core work.\n", ""), ("is named a paper review and its chain did not run Triage, which that type cannot go without",)),
    ("a paper review that read nothing", PAPER_TEMPLATE, ("- Read: ran by the agent, the core work whole.\n", ""), ("is named a paper review and its chain did not run Read, which that type cannot go without",)),
    ("a tertiary review with every block of its core", COUNTED_TEMPLATE, ("Path: systematic review", "Path: tertiary review"), ()),
    ("a tertiary review with Reviews skipped", COUNTED_TEMPLATE, ("Path: systematic review", "Path: tertiary review", "- Reviews: ran by the agent, none stands near.\n", "- Reviews: skipped, the date left no time.\n"), ("is named a tertiary review and its chain did not run Reviews, which that type cannot go without", "a boundary is exhausted only where the chain ran the systematic review's core whole, none of it skipped or pending, and its last round of citations entered nothing")),
    ("a tertiary review with Seeds skipped", COUNTED_TEMPLATE, ("Path: systematic review", "Path: tertiary review", "- Seeds: ran by the owner, one work.\n", "- Seeds: skipped, the date left no time.\n"), ("is named a tertiary review and its chain did not run Seeds, which that type cannot go without", "a boundary is exhausted only where the chain ran the systematic review's core whole, none of it skipped or pending, and its last round of citations entered nothing")),
    ("a tertiary review with String search skipped", COUNTED_TEMPLATE, ("Path: systematic review", "Path: tertiary review", "- String search: ran by the agent, one string in one index.\n", "- String search: skipped, the date left no time.\n"), ("is named a tertiary review and its chain did not run String search, which that type cannot go without", "the seeds were named and the Boundary carries no line Seeds: N named, followed by the seeds' keys", "counts a funnel, and a funnel is counted by a string search that was screened", "a boundary is exhausted only where the chain ran the systematic review's core whole, none of it skipped or pending, and its last round of citations entered nothing")),
    ("a tertiary review with Screen skipped", COUNTED_TEMPLATE, ("Path: systematic review", "Path: tertiary review", "- Screen: ran by the agent, one record.\n", "- Screen: skipped, the date left no time.\n"), ("is named a tertiary review and its chain did not run Screen, which that type cannot go without", "counts a funnel, and a funnel is counted by a string search that was screened", "a boundary is exhausted only where the chain ran the systematic review's core whole, none of it skipped or pending, and its last round of citations entered nothing")),
    ("a tertiary review with Read skipped", COUNTED_TEMPLATE, ("Path: systematic review", "Path: tertiary review", "- Read: ran by the agent, the one work whole.\n", "- Read: skipped, the date left no time.\n"), ("is named a tertiary review and its chain did not run Read, which that type cannot go without", "a boundary is exhausted only where the chain ran the systematic review's core whole, none of it skipped or pending, and its last round of citations entered nothing")),
    ("a type named on the line above the date", REVIEW_TEMPLATE, ("Date: 2026-01-01\nPath: reading\n", "Path: reading\nDate: 2026-01-01\n"), ()),
    ("a completeness line with a line of text straight after it", COUNTED_TEMPLATE, ("Completeness: exhausted\n", "Completeness: exhausted\nA closing note on the boundary.\n"), ()),
    ("a mapping study whose table marks an abstract and a work at second hand", COUNTED_TEMPLATE, ("Path: systematic review", "Path: mapping study", "- [planted9999] full", "| Key | Depth | Facet |\n| --- | --- | --- |\n| [planted9999] | full | x |\n| [planted8888] | abstract | y |\n| [planted7777] | secondary | z |", "Flow: retrieved 1, screened 1, entered 1, read in full 1", "Flow: retrieved 9, screened 3, entered 3, read in full 1", "Screening: [the log](../screening/2026-01-01-planted-log.md)", "Screening: [the log](../screening/2026-01-01-planted-rows.md)"), ()),
    ("a counted search with one work read in full and one by its abstract", COUNTED_TEMPLATE, ("- [planted9999] full", "- [planted9999] full\n- [planted8888] abstract", "Flow: retrieved 1, screened 1, entered 1, read in full 1", "Flow: retrieved 9, screened 3, entered 2, read in full 1", "Screening: [the log](../screening/2026-01-01-planted-log.md)", "Screening: [the log](../screening/2026-01-01-planted-rows.md)"), ()),
    ("a screening line that closes its link twice", COUNTED_TEMPLATE, ("Screening: [the log](../screening/2026-01-01-planted-log.md)", "Screening: [the log](../screening/2026-01-01-planted-log.md))"), ("the screen ran and the Boundary carries no line Screening: [the log](../screening/YYYY-MM-DD-title.md)",)),
    ("a Boundary whose words name its own heading", PAPER_TEMPLATE, ("The planted work and its citations in one index.\n", "The planted work, as ## Boundary asks of it, in one index.\n"), ()),
    ("an exhausted boundary beside a block its type does not ask for, skipped", COUNTED_TEMPLATE, ("- Checks: ran", "- Fetch: skipped, the copy was in hand.\n- Checks: ran"), ()),
    ("a custom pass that read nothing and entered nothing", REVIEW_TEMPLATE, ("Path: reading", "Path: custom", "- Read: ran by the agent, the one work whole.\n", "", "- [planted9999] full", "Nothing was entered."), ()),
)


def pass_desk() -> dict[str, str]:
    """The files the points of a pass are read beside, in a folder of the proof's own making: a pass to extend, the two logs a counted pass links, a log whose name holds a space, the log of rows at every edge, a log with no row, and a document of another folder."""
    log = SCREENING_LOG.format(header=LOG_HEADER, rows=ONE_PASSED)
    return {
        "docs/reviews/2025-12-01-planted-prior.md": REVIEW_TEMPLATE.replace("Date: 2026-01-01", "Date: 2025-12-01"),
        "docs/screening/2026-01-01-planted-log.md": log,
        "docs/screening/2026-01-01-planted-log-second-look.md": log,
        "docs/screening/2026-01-01 planted spaced.md": log,
        "docs/screening/2026-01-01-planted-rows.md": SCREENING_LOG.format(header=LOG_HEADER, rows=PASS_ROWS),
        "docs/screening/2026-01-01-planted-empty.md": SCREENING_LOG.format(header=LOG_HEADER, rows=""),
        "docs/QUESTIONS.md": "# Questions\n",
    }


def read_as(said: list[str], due: tuple[str, ...]) -> bool:
    """Whether the lines said are the lines due, one for one, each due line given by the words it opens with."""
    left = list(said)
    for start in sorted(due, key=len, reverse=True):
        match = next((line for line in left if line.startswith(start)), None)
        if match is None:
            return False
        left.remove(match)
    return not left


def prove_pass_points() -> int:
    """Each point of the rules for one pass, read without a run from a pass of the proof's own making, raises its findings and no other, and a pass the rules must take raises none."""
    failures = 0
    with tempfile.TemporaryDirectory() as scratch:
        desk = Path(scratch)
        for rel, text in pass_desk().items():
            (desk / rel).parent.mkdir(parents=True, exist_ok=True)
            (desk / rel).write_text(text, encoding="utf-8")
        for name, template, changes, due in PASS_POINTS:
            problems: list[str] = []
            check_review(problems, PASS_POINT, desk / PASS_POINT, changed(template, changes), [1])
            said = [problem.removeprefix(f"{PASS_POINT}: ") for problem in problems]
            if not read_as(said, due):
                failures += broken(f"of {name} the rules of a pass said {said or 'nothing'}, where {list(due) or 'nothing'} was due")
    return failures


# The points of the rule that holds the guide's table of types to this audit's own, each read without a run from
# a guide of the proof's own making: the table written from this audit's table, changed at one point, the old
# words for the new, and what the rule is then due to say after the guide's name.
MENU_POINTS: tuple[tuple[str, tuple[str, ...], tuple[str, ...]], ...] = (
    ("the table as the audit holds it", (), ()),
    ("a row that opens past the margin", ("| Reading | The works are in hand | Read | What those works say |", " | Reading | The works are in hand | Read | What those works say |"), ("the table of types does not list reading, a type this audit holds a record to",)),
    ("a row with words after its last bar", ("| Reading | The works are in hand | Read | What those works say |", "| Reading | The works are in hand | Read | What those works say | and more"), ("the table of types does not list reading, a type this audit holds a record to",)),
    ("a row with spaces after its last bar", ("| Reading | The works are in hand | Read | What those works say |", "| Reading | The works are in hand | Read | What those works say |  "), ()),
    ("a row with two spaces after its type", ("| Reading | The works are in hand | Read | What those works say |", "| Reading  | The works are in hand | Read | What those works say |"), ("the table of types does not list reading, a type this audit holds a record to",)),
    ("a type named by one capital letter", ("| Custom | No type above fits | None | Only what its blocks bought |", "| X | No type at all | Read | Nothing |\n| Custom | No type above fits | None | Only what its blocks bought |"), ()),
    ("a type of two words the audit does not know", ("| Custom | No type above fits | None | Only what its blocks bought |", "| Browse freely | No type at all | Read | Nothing |\n| Custom | No type above fits | None | Only what its blocks bought |"), ("the table of types lists browse freely, a type this audit does not know",)),
    ("a row that says nothing of when", ("| Reading | The works are in hand | Read | What those works say |", "| Reading |  | Read | What those works say |"), ()),
    ("a row that says nothing of what it may say", ("| Reading | The works are in hand | Read | What those works say |", "| Reading | The works are in hand | Read |  |"), ()),
    ("a row with no core written", ("| Custom | No type above fits | None | Only what its blocks bought |", "| Custom | No type above fits |  | Only what its blocks bought |"), ("the table gives the custom another core than this audit holds it to, none",)),
    ("a core named in another order", ("Citations or Quick search, Read, Novelty hunt", "Novelty hunt, Read, Quick search or Citations"), ()),
    ("a core with a block too many", ("| Reading | The works are in hand | Read | What those works say |", "| Reading | The works are in hand | Read, Fetch | What those works say |"), ("the table gives the reading another core than this audit holds it to, Read",)),
    ("a core with either of two blocks where one is due", ("| Reading | The works are in hand | Read | What those works say |", "| Reading | The works are in hand | Read or Fetch | What those works say |"), ("the table gives the reading another core than this audit holds it to, Read",)),
    ("the table under another heading", ("## The types", "## The kinds"), ("the table of types does not list custom, a type this audit holds a record to", "the table of types does not list feasibility scan, a type this audit holds a record to", "the table of types does not list mapping study, a type this audit holds a record to", "the table of types does not list multivocal review, a type this audit holds a record to", "the table of types does not list novelty check, a type this audit holds a record to", "the table of types does not list paper review, a type this audit holds a record to", "the table of types does not list rapid review, a type this audit holds a record to", "the table of types does not list reading, a type this audit holds a record to", "the table of types does not list systematic review, a type this audit holds a record to", "the table of types does not list tertiary review, a type this audit holds a record to")),
    ("a type of one word the audit does not know", ("| Custom | No type above fits | None | Only what its blocks bought |", "| Browse | Nothing fits | Read | What it likes |\n| Custom | No type above fits | None | Only what its blocks bought |"), ("the table of types lists browse, a type this audit does not know",)),
)


def menu_guide() -> str:
    """A guide whose table of types is this audit's own, a row for each type with its core, the header above them and a section after."""
    cells = {"reading": ("The works are in hand", "What those works say"), "custom": ("No type above fits", "Only what its blocks bought")}
    rows = "".join(
        f"| {name.capitalize()} | {cells.get(name, ('A planted purpose', ''))[0]} | {', '.join(' or '.join(group) for group in core) or 'None'} | {cells.get(name, ('', 'A planted say'))[1]} |\n"
        for name, core in CORES.items()
    )
    return f"# Planted guide\n\n## The types\n\nThe planted table of types.\n\n| Type | Ask for it when | Core blocks | What it may say |\n| --- | --- | --- | --- |\n{rows}\n## After the table\n\nNothing more.\n"


def prove_menu_points() -> int:
    """Each point of the rule for the guide's table of types, read without a run from a guide of the proof's own making, raises its findings and no other, a table the rule must take raises none, and a tree with no guide is held to no table."""
    failures = 0
    with tempfile.TemporaryDirectory() as scratch:
        desk = Path(scratch)
        (desk / "docs").mkdir()
        unguided: list[str] = []
        check_path_menu(unguided, desk)
        if unguided:
            failures += broken(f"a tree with no guide of a pass was held to a table of types: {unguided[:2]}")
        for name, changes, due in MENU_POINTS:
            (desk / "docs/PASSES.md").write_text(changed(menu_guide(), changes), encoding="utf-8")
            problems: list[str] = []
            check_path_menu(problems, desk)
            said = [problem.removeprefix("docs/PASSES.md: ") for problem in problems]
            if not read_as(said, due):
                failures += broken(f"of {name} the rule of the table of types said {said or 'nothing'}, where {list(due) or 'nothing'} was due")
    return failures


# The points of the rules for the questions file and for the numbered records, each read without a run over a
# desk of the proof's own making: a questions file with an aim, a question a claim serves, one not yet conjectured
# and one withdrawn by its record, with that claim and that record. A point is the desk's files changed, a path to
# its new text or to nothing where the file goes, and what the two rules are then due to say.
LEDGER_DESK: dict[str, str] = {
    "docs/QUESTIONS.md": "# Questions\n\nThe planted aim, and what would answer it.\n\n## Open\n\n### 1. Does the planted thing hold?\n\n[Claim 0001](claims/0001-planted-holds.md) says so.\n\n### 2. Does the other hold?\n\nNot yet conjectured.\n\n### 3. Did the third matter?\n\nWithdrawn by [decision 0001](decisions/0001-planted-withdrawal.md).\n\n## Notes\n\nA closing section that asks nothing.\n",
    "docs/claims/0001-planted-holds.md": "# 0001. Planted holds\n\nStatus: Supported\nDate: 2026-01-01\n\n## Claim\n\nIt holds.\n\n## Evidence\n\nA planted run.\n\n## Threats\n\nNone known.\n",
    "docs/decisions/0001-planted-withdrawal.md": "# 0001. Planted withdrawal\n\nStatus: Accepted\nDate: 2026-01-01\n\n## Decision\n\nThe third question is withdrawn.\n",
}
LEDGER_POINTS: tuple[tuple[str, dict[str, str | None], tuple[str, ...]], ...] = (
    ("the desk as it stands", {}, ()),
    ("a questions file with no aim", {"docs/QUESTIONS.md": "# Questions\n\n## Open\n\n### 1. Does the planted thing hold?\n\n[Claim 0001](claims/0001-planted-holds.md) says so.\n\n### 2. Does the other hold?\n\nNot yet conjectured.\n\n### 3. Did the third matter?\n\nWithdrawn by [decision 0001](decisions/0001-planted-withdrawal.md).\n\n## Notes\n\nA closing section that asks nothing.\n"}, ("docs/QUESTIONS.md: opens with no aim",)),
    ("a questions file whose aim is spaces", {"docs/QUESTIONS.md": "# Questions\n\n   \n\n## Open\n\n### 1. Does the planted thing hold?\n\n[Claim 0001](claims/0001-planted-holds.md) says so.\n\n### 2. Does the other hold?\n\nNot yet conjectured.\n\n### 3. Did the third matter?\n\nWithdrawn by [decision 0001](decisions/0001-planted-withdrawal.md).\n\n## Notes\n\nA closing section that asks nothing.\n"}, ("docs/QUESTIONS.md: opens with no aim",)),
    ("a questions file that asks nothing", {"docs/QUESTIONS.md": "# Questions\n\nThe planted aim.\n\n## Open\n\nNothing yet.\n"}, ("docs/QUESTIONS.md: asks no question", "docs/claims/0001-planted-holds.md: is linked from no question in docs/QUESTIONS.md")),
    ("questions numbered with a gap", {"docs/QUESTIONS.md": "# Questions\n\nThe planted aim, and what would answer it.\n\n## Open\n\n### 1. Does the planted thing hold?\n\n[Claim 0001](claims/0001-planted-holds.md) says so.\n\n### 2. Does the other hold?\n\nNot yet conjectured.\n\n### 4. Did the third matter?\n\nWithdrawn by [decision 0001](decisions/0001-planted-withdrawal.md).\n\n## Notes\n\nA closing section that asks nothing.\n"}, ("docs/QUESTIONS.md: questions are numbered 1, 2, 4",)),
    ("questions numbered from two", {"docs/QUESTIONS.md": "# Questions\n\nThe planted aim, and what would answer it.\n\n## Open\n\n### 2. Does the planted thing hold?\n\n[Claim 0001](claims/0001-planted-holds.md) says so.\n\n### 2. Does the other hold?\n\nNot yet conjectured.\n\n### 3. Did the third matter?\n\nWithdrawn by [decision 0001](decisions/0001-planted-withdrawal.md).\n\n## Notes\n\nA closing section that asks nothing.\n"}, ("docs/QUESTIONS.md: questions are numbered 2, 2, 3",)),
    ("a question numbered twice", {"docs/QUESTIONS.md": "# Questions\n\nThe planted aim, and what would answer it.\n\n## Open\n\n### 1. Does the planted thing hold?\n\n[Claim 0001](claims/0001-planted-holds.md) says so.\n\n### 1. Does the other hold?\n\nNot yet conjectured.\n\n### 3. Did the third matter?\n\nWithdrawn by [decision 0001](decisions/0001-planted-withdrawal.md).\n\n## Notes\n\nA closing section that asks nothing.\n"}, ("docs/QUESTIONS.md: questions are numbered 1, 1, 3",)),
    ("a question's heading quoted inside a line", {"docs/QUESTIONS.md": "# Questions\n\nThe planted aim, and what would answer it.\n\n## Open\n\n### 1. Does the planted thing hold?\n\n[Claim 0001](claims/0001-planted-holds.md) says so.\n\n### 2. Does the other hold?\n\nNot yet conjectured.\n\n### 3. Did the third matter?\n\nWithdrawn by [decision 0001](decisions/0001-planted-withdrawal.md).\n\n## Notes\n\nAs ### 9. Something quoted says, nothing is asked here.\n"}, ()),
    ("a heading with no number", {"docs/QUESTIONS.md": "# Questions\n\nThe planted aim, and what would answer it.\n\n## Open\n\n### 1. Does the planted thing hold?\n\n[Claim 0001](claims/0001-planted-holds.md) says so.\n\n### 2. Does the other hold?\n\nNot yet conjectured.\n\n### 3. Did the third matter?\n\nWithdrawn by [decision 0001](decisions/0001-planted-withdrawal.md).\n\n## Notes\n\n### . A heading with no number\n\nNothing is asked here.\n"}, ()),
    ("a numbered heading with no words", {"docs/QUESTIONS.md": "# Questions\n\nThe planted aim, and what would answer it.\n\n## Open\n\n### 1. Does the planted thing hold?\n\n[Claim 0001](claims/0001-planted-holds.md) says so.\n\n### 2. Does the other hold?\n\nNot yet conjectured.\n\n### 3. Did the third matter?\n\nWithdrawn by [decision 0001](decisions/0001-planted-withdrawal.md).\n\n## Notes\n\n### 4. \n\nNothing is asked here.\n"}, ()),
    ("a tenth question", {"docs/QUESTIONS.md": "# Questions\n\nThe planted aim, and what would answer it.\n\n## Open\n\n### 1. Does the planted thing hold?\n\n[Claim 0001](claims/0001-planted-holds.md) says so.\n\n### 2. Does the other hold?\n\nNot yet conjectured.\n\n### 3. Did the third matter?\n\nWithdrawn by [decision 0001](decisions/0001-planted-withdrawal.md).\n\n### 4. Planted question 4?\n\nNot yet conjectured.\n\n### 5. Planted question 5?\n\nNot yet conjectured.\n\n### 6. Planted question 6?\n\nNot yet conjectured.\n\n### 7. Planted question 7?\n\nNot yet conjectured.\n\n### 8. Planted question 8?\n\nNot yet conjectured.\n\n### 9. Planted question 9?\n\nNot yet conjectured.\n\n### 10. Planted question 10?\n\nNot yet conjectured.\n\n## Notes\n\nA closing section that asks nothing.\n"}, ()),
    ("a question with nothing under it", {"docs/QUESTIONS.md": "# Questions\n\nThe planted aim, and what would answer it.\n\n## Open\n\n### 1. Does the planted thing hold?\n\n[Claim 0001](claims/0001-planted-holds.md) says so.\n\n### 2. Does the other hold?\n\n### 3. Did the third matter?\n\nWithdrawn by [decision 0001](decisions/0001-planted-withdrawal.md).\n\n## Notes\n\nA closing section that asks nothing.\n"}, ("docs/QUESTIONS.md: question 2 names no claim",)),
    ("a question that names no claim and says so in other words", {"docs/QUESTIONS.md": "# Questions\n\nThe planted aim, and what would answer it.\n\n## Open\n\n### 1. Does the planted thing hold?\n\n[Claim 0001](claims/0001-planted-holds.md) says so.\n\n### 2. Does the other hold?\n\nNothing is conjectured.\n\n### 3. Did the third matter?\n\nWithdrawn by [decision 0001](decisions/0001-planted-withdrawal.md).\n\n## Notes\n\nA closing section that asks nothing.\n"}, ("docs/QUESTIONS.md: question 2 names no claim",)),
    ("a question withdrawn with no record", {"docs/QUESTIONS.md": "# Questions\n\nThe planted aim, and what would answer it.\n\n## Open\n\n### 1. Does the planted thing hold?\n\n[Claim 0001](claims/0001-planted-holds.md) says so.\n\n### 2. Does the other hold?\n\nNot yet conjectured.\n\n### 3. Did the third matter?\n\nWithdrawn.\n\n## Notes\n\nA closing section that asks nothing.\n"}, ("docs/QUESTIONS.md: question 3 is withdrawn without the record that withdrew it",)),
    ("a question withdrawn by an inherited record", {"docs/QUESTIONS.md": "# Questions\n\nThe planted aim, and what would answer it.\n\n## Open\n\n### 1. Does the planted thing hold?\n\n[Claim 0001](claims/0001-planted-holds.md) says so.\n\n### 2. Does the other hold?\n\nNot yet conjectured.\n\n### 3. Did the third matter?\n\nWithdrawn by [inherited 0005](inherited/0005-planted-2nd.md).\n\n## Notes\n\nA closing section that asks nothing.\n"}, ()),
    ("a question withdrawn by a record with no name after its number", {"docs/QUESTIONS.md": "# Questions\n\nThe planted aim, and what would answer it.\n\n## Open\n\n### 1. Does the planted thing hold?\n\n[Claim 0001](claims/0001-planted-holds.md) says so.\n\n### 2. Does the other hold?\n\nNot yet conjectured.\n\n### 3. Did the third matter?\n\nWithdrawn by [decision 0001](decisions/0001-.md).\n\n## Notes\n\nA closing section that asks nothing.\n"}, ("docs/QUESTIONS.md: question 3 is withdrawn without the record that withdrew it",)),
    ("a question withdrawn by a record read through an anchor", {"docs/QUESTIONS.md": "# Questions\n\nThe planted aim, and what would answer it.\n\n## Open\n\n### 1. Does the planted thing hold?\n\n[Claim 0001](claims/0001-planted-holds.md) says so.\n\n### 2. Does the other hold?\n\nNot yet conjectured.\n\n### 3. Did the third matter?\n\nWithdrawn by [decision 0001](decisions/0001-planted-withdrawal.md#decision).\n\n## Notes\n\nA closing section that asks nothing.\n"}, ()),
    ("a question withdrawn by a record read through an empty anchor", {"docs/QUESTIONS.md": "# Questions\n\nThe planted aim, and what would answer it.\n\n## Open\n\n### 1. Does the planted thing hold?\n\n[Claim 0001](claims/0001-planted-holds.md) says so.\n\n### 2. Does the other hold?\n\nNot yet conjectured.\n\n### 3. Did the third matter?\n\nWithdrawn by [decision 0001](decisions/0001-planted-withdrawal.md#).\n\n## Notes\n\nA closing section that asks nothing.\n"}, ()),
    ("a question withdrawn by a record whose anchor holds a space", {"docs/QUESTIONS.md": "# Questions\n\nThe planted aim, and what would answer it.\n\n## Open\n\n### 1. Does the planted thing hold?\n\n[Claim 0001](claims/0001-planted-holds.md) says so.\n\n### 2. Does the other hold?\n\nNot yet conjectured.\n\n### 3. Did the third matter?\n\nWithdrawn by [decision 0001](decisions/0001-planted-withdrawal.md#the decision).\n\n## Notes\n\nA closing section that asks nothing.\n"}, ("docs/QUESTIONS.md: question 3 is withdrawn without the record that withdrew it",)),
    ("a question withdrawn by a record of another folder", {"docs/QUESTIONS.md": "# Questions\n\nThe planted aim, and what would answer it.\n\n## Open\n\n### 1. Does the planted thing hold?\n\n[Claim 0001](claims/0001-planted-holds.md) says so.\n\n### 2. Does the other hold?\n\nNot yet conjectured.\n\n### 3. Did the third matter?\n\nWithdrawn by [a claim](claims/0001-planted-holds.md).\n\n## Notes\n\nA closing section that asks nothing.\n"}, ("docs/QUESTIONS.md: question 3 is withdrawn without the record that withdrew it",)),
    ("a question withdrawn by a record a folder above", {"docs/QUESTIONS.md": "# Questions\n\nThe planted aim, and what would answer it.\n\n## Open\n\n### 1. Does the planted thing hold?\n\n[Claim 0001](claims/0001-planted-holds.md) says so.\n\n### 2. Does the other hold?\n\nNot yet conjectured.\n\n### 3. Did the third matter?\n\nWithdrawn by [decision 0001](../decisions/0001-planted-withdrawal.md).\n\n## Notes\n\nA closing section that asks nothing.\n"}, ()),
    ("a claim linked through an anchor", {"docs/QUESTIONS.md": "# Questions\n\nThe planted aim, and what would answer it.\n\n## Open\n\n### 1. Does the planted thing hold?\n\n[Claim 0001](claims/0001-planted-holds.md#evidence) says so.\n\n### 2. Does the other hold?\n\nNot yet conjectured.\n\n### 3. Did the third matter?\n\nWithdrawn by [decision 0001](decisions/0001-planted-withdrawal.md).\n\n## Notes\n\nA closing section that asks nothing.\n"}, ()),
    ("a claim linked through an empty anchor", {"docs/QUESTIONS.md": "# Questions\n\nThe planted aim, and what would answer it.\n\n## Open\n\n### 1. Does the planted thing hold?\n\n[Claim 0001](claims/0001-planted-holds.md#) says so.\n\n### 2. Does the other hold?\n\nNot yet conjectured.\n\n### 3. Did the third matter?\n\nWithdrawn by [decision 0001](decisions/0001-planted-withdrawal.md).\n\n## Notes\n\nA closing section that asks nothing.\n"}, ()),
    ("two claims linked with nothing between the links, the first through an anchor", {"docs/QUESTIONS.md": "# Questions\n\nThe planted aim, and what would answer it.\n\n## Open\n\n### 1. Does the planted thing hold?\n\n[0001](claims/0001-planted-holds.md#evidence)[0002](claims/0002-planted-also.md) say so.\n\n### 2. Does the other hold?\n\nNot yet conjectured.\n\n### 3. Did the third matter?\n\nWithdrawn by [decision 0001](decisions/0001-planted-withdrawal.md).\n\n## Notes\n\nA closing section that asks nothing.\n", "docs/claims/0002-planted-also.md": "# 0002. Planted also\n\nStatus: Supported\nDate: 2026-01-01\n\n## Claim\n\nIt holds.\n\n## Evidence\n\nA planted run.\n\n## Threats\n\nNone known.\n"}, ()),
    ("a claim linked through an anchor that holds a space", {"docs/QUESTIONS.md": "# Questions\n\nThe planted aim, and what would answer it.\n\n## Open\n\n### 1. Does the planted thing hold?\n\n[Claim 0001](claims/0001-planted-holds.md#the evidence) says so.\n\n### 2. Does the other hold?\n\nNot yet conjectured.\n\n### 3. Did the third matter?\n\nWithdrawn by [decision 0001](decisions/0001-planted-withdrawal.md).\n\n## Notes\n\nA closing section that asks nothing.\n"}, ("docs/QUESTIONS.md: question 1 names no claim", "docs/claims/0001-planted-holds.md: is linked from no question in docs/QUESTIONS.md")),
    ("a claim linked from a folder above", {"docs/QUESTIONS.md": "# Questions\n\nThe planted aim, and what would answer it.\n\n## Open\n\n### 1. Does the planted thing hold?\n\n[Claim 0001](../claims/0001-planted-holds.md) says so.\n\n### 2. Does the other hold?\n\nNot yet conjectured.\n\n### 3. Did the third matter?\n\nWithdrawn by [decision 0001](decisions/0001-planted-withdrawal.md).\n\n## Notes\n\nA closing section that asks nothing.\n"}, ()),
    ("a claim linked by a name with no words after its number", {"docs/QUESTIONS.md": "# Questions\n\nThe planted aim, and what would answer it.\n\n## Open\n\n### 1. Does the planted thing hold?\n\n[Claim 0001](claims/0001-.md) says so.\n\n### 2. Does the other hold?\n\nNot yet conjectured.\n\n### 3. Did the third matter?\n\nWithdrawn by [decision 0001](decisions/0001-planted-withdrawal.md).\n\n## Notes\n\nA closing section that asks nothing.\n"}, ("docs/QUESTIONS.md: question 1 names no claim", "docs/claims/0001-planted-holds.md: is linked from no question in docs/QUESTIONS.md")),
    ("a claim linked by a number of three digits", {"docs/QUESTIONS.md": "# Questions\n\nThe planted aim, and what would answer it.\n\n## Open\n\n### 1. Does the planted thing hold?\n\n[Claim 001](claims/001-planted-holds.md) says so.\n\n### 2. Does the other hold?\n\nNot yet conjectured.\n\n### 3. Did the third matter?\n\nWithdrawn by [decision 0001](decisions/0001-planted-withdrawal.md).\n\n## Notes\n\nA closing section that asks nothing.\n"}, ("docs/QUESTIONS.md: question 1 names no claim", "docs/claims/0001-planted-holds.md: is linked from no question in docs/QUESTIONS.md")),
    ("a claim whose name holds a digit, linked from the second question", {"docs/QUESTIONS.md": "# Questions\n\nThe planted aim, and what would answer it.\n\n## Open\n\n### 1. Does the planted thing hold?\n\n[Claim 0001](claims/0001-planted-holds.md) says so.\n\n### 2. Does the other hold?\n\n[Claim 0002](claims/0002-planted-2nd.md) says so.\n\n### 3. Did the third matter?\n\nWithdrawn by [decision 0001](decisions/0001-planted-withdrawal.md).\n\n## Notes\n\nA closing section that asks nothing.\n", "docs/claims/0002-planted-2nd.md": "# 0002. Planted second\n\nStatus: Supported\nDate: 2026-01-01\n\n## Claim\n\nIt holds.\n\n## Evidence\n\nA planted run.\n\n## Threats\n\nNone known.\n"}, ()),
    ("a claim no question links", {"docs/claims/0002-planted-alone.md": "# 0002. Planted alone\n\nStatus: Supported\nDate: 2026-01-01\n\n## Claim\n\nIt holds.\n\n## Evidence\n\nA planted run.\n\n## Threats\n\nNone known.\n"}, ("docs/claims/0002-planted-alone.md: is linked from no question in docs/QUESTIONS.md",)),
    ("a superseded claim no question links", {"docs/claims/0002-planted-old.md": "# 0002. Planted old\n\nStatus: Superseded by 0001\nDate: 2026-01-01\n\n## Claim\n\nIt holds.\n\n## Evidence\n\nA planted run.\n\n## Threats\n\nNone known.\n"}, ()),
    ("a claim linked from the closing section alone", {"docs/QUESTIONS.md": "# Questions\n\nThe planted aim, and what would answer it.\n\n## Open\n\n### 1. Does the planted thing hold?\n\n[Claim 0001](claims/0001-planted-holds.md) says so.\n\n### 2. Does the other hold?\n\nNot yet conjectured.\n\n### 3. Did the third matter?\n\nWithdrawn by [decision 0001](decisions/0001-planted-withdrawal.md).\n\n## Notes\n\nSee [claim 0002](claims/0002-planted-noted.md).\n", "docs/claims/0002-planted-noted.md": "# 0002. Planted noted\n\nStatus: Supported\nDate: 2026-01-01\n\n## Claim\n\nIt holds.\n\n## Evidence\n\nA planted run.\n\n## Threats\n\nNone known.\n"}, ("docs/claims/0002-planted-noted.md: is linked from no question in docs/QUESTIONS.md",)),
    ("a claim that is a conjecture with no evidence", {"docs/claims/0001-planted-holds.md": "# 0001. Planted holds\n\nStatus: Conjecture\nDate: 2026-01-01\n\n## Claim\n\nIt holds.\n\n## Evidence\n\nNone.\n\n## Threats\n\nNone known.\n"}, ()),
    ("a conjecture that carries evidence", {"docs/claims/0001-planted-holds.md": "# 0001. Planted holds\n\nStatus: Conjecture\nDate: 2026-01-01\n\n## Claim\n\nIt holds.\n\n## Evidence\n\nA planted run.\n\n## Threats\n\nNone known.\n"}, ("docs/claims/0001-planted-holds.md: a Conjecture carries evidence",)),
    ("a supported claim with no evidence", {"docs/claims/0001-planted-holds.md": "# 0001. Planted holds\n\nStatus: Supported\nDate: 2026-01-01\n\n## Claim\n\nIt holds.\n\n## Evidence\n\nNone.\n\n## Threats\n\nNone known.\n"}, ("docs/claims/0001-planted-holds.md: a settled claim has no evidence",)),
    ("a refuted claim that says what would reopen it", {"docs/claims/0001-planted-holds.md": "# 0001. Planted holds\n\nStatus: Refuted\nDate: 2026-01-01\n\n## Claim\n\nIt holds.\n\n## Evidence\n\nA planted run.\n\n## Threats\n\nA new run would reopen it.\n"}, ()),
    ("a refuted claim with no word of reopening", {"docs/claims/0001-planted-holds.md": "# 0001. Planted holds\n\nStatus: Refuted\nDate: 2026-01-01\n\n## Claim\n\nIt holds.\n\n## Evidence\n\nA planted run.\n\n## Threats\n\nNone known.\n"}, ("docs/claims/0001-planted-holds.md: a Refuted claim names no reopening condition",)),
    ("a stale claim", {"docs/claims/0001-planted-holds.md": "# 0001. Planted holds\n\nStatus: Stale\nDate: 2026-01-01\n\n## Claim\n\nIt holds.\n\n## Evidence\n\nA planted run.\n\n## Threats\n\nNone known.\n"}, ()),
    ("a superseded claim with no evidence", {"docs/claims/0001-planted-holds.md": "# 0001. Planted holds\n\nStatus: Superseded by 0002\nDate: 2026-01-01\n\n## Claim\n\nIt holds.\n\n## Evidence\n\nNone.\n\n## Threats\n\nNone known.\n"}, ()),
    ("a claim superseded by a number of three digits", {"docs/claims/0001-planted-holds.md": "# 0001. Planted holds\n\nStatus: Superseded by 002\nDate: 2026-01-01\n\n## Claim\n\nIt holds.\n\n## Evidence\n\nA planted run.\n\n## Threats\n\nNone known.\n"}, ("docs/claims/0001-planted-holds.md: no legal Status line",)),
    ("a claim superseded by a number of five digits", {"docs/claims/0001-planted-holds.md": "# 0001. Planted holds\n\nStatus: Superseded by 00002\nDate: 2026-01-01\n\n## Claim\n\nIt holds.\n\n## Evidence\n\nA planted run.\n\n## Threats\n\nNone known.\n"}, ("docs/claims/0001-planted-holds.md: no legal Status line",)),
    ("a claim whose status runs on", {"docs/claims/0001-planted-holds.md": "# 0001. Planted holds\n\nStatus: Supported by the evidence\nDate: 2026-01-01\n\n## Claim\n\nIt holds.\n\n## Evidence\n\nA planted run.\n\n## Threats\n\nNone known.\n"}, ("docs/claims/0001-planted-holds.md: no legal Status line",)),
    ("a claim whose status stands inside a line", {"docs/claims/0001-planted-holds.md": "# 0001. Planted holds\n\nIts Status: Supported\nDate: 2026-01-01\n\n## Claim\n\nIt holds.\n\n## Evidence\n\nA planted run.\n\n## Threats\n\nNone known.\n"}, ("docs/claims/0001-planted-holds.md: no legal Status line",)),
    ("a claim with a status off the list", {"docs/claims/0001-planted-holds.md": "# 0001. Planted holds\n\nStatus: Proven\nDate: 2026-01-01\n\n## Claim\n\nIt holds.\n\n## Evidence\n\nA planted run.\n\n## Threats\n\nNone known.\n"}, ("docs/claims/0001-planted-holds.md: no legal Status line",)),
    ("a claim with no date", {"docs/claims/0001-planted-holds.md": "# 0001. Planted holds\n\nStatus: Supported\n\n## Claim\n\nIt holds.\n\n## Evidence\n\nA planted run.\n\n## Threats\n\nNone known.\n"}, ("docs/claims/0001-planted-holds.md: no Date line",)),
    ("a claim with no Claim section", {"docs/claims/0001-planted-holds.md": "# 0001. Planted holds\n\nStatus: Supported\nDate: 2026-01-01\n\n## Statement\n\nIt holds.\n\n## Evidence\n\nA planted run.\n\n## Threats\n\nNone known.\n"}, ("docs/claims/0001-planted-holds.md: section '## Claim' missing",)),
    ("a claim with no Evidence section", {"docs/claims/0001-planted-holds.md": "# 0001. Planted holds\n\nStatus: Supported\nDate: 2026-01-01\n\n## Claim\n\nIt holds.\n\n## Proof\n\nA planted run.\n\n## Threats\n\nNone known.\n"}, ("docs/claims/0001-planted-holds.md: section '## Evidence' missing",)),
    ("a claim with no Threats section", {"docs/claims/0001-planted-holds.md": "# 0001. Planted holds\n\nStatus: Supported\nDate: 2026-01-01\n\n## Claim\n\nIt holds.\n\n## Evidence\n\nA planted run.\n\n## Risks\n\nNone known.\n"}, ("docs/claims/0001-planted-holds.md: section '## Threats' missing",)),
    ("a decision superseded by another", {"docs/decisions/0001-planted-withdrawal.md": "# 0001. Planted withdrawal\n\nStatus: Superseded by 0002\nDate: 2026-01-01\n\n## Decision\n\nThe third question is withdrawn.\n"}, ()),
    ("a decision superseded by nothing named", {"docs/decisions/0001-planted-withdrawal.md": "# 0001. Planted withdrawal\n\nStatus: Superseded by \nDate: 2026-01-01\n\n## Decision\n\nThe third question is withdrawn.\n"}, ("docs/decisions/0001-planted-withdrawal.md: no legal Status line",)),
    ("a decision whose status runs on", {"docs/decisions/0001-planted-withdrawal.md": "# 0001. Planted withdrawal\n\nStatus: Accepted in part\nDate: 2026-01-01\n\n## Decision\n\nThe third question is withdrawn.\n"}, ("docs/decisions/0001-planted-withdrawal.md: no legal Status line",)),
    ("a decision whose status stands inside a line", {"docs/decisions/0001-planted-withdrawal.md": "# 0001. Planted withdrawal\n\nIts Status: Accepted\nDate: 2026-01-01\n\n## Decision\n\nThe third question is withdrawn.\n"}, ("docs/decisions/0001-planted-withdrawal.md: no legal Status line",)),
    ("a decision with no date", {"docs/decisions/0001-planted-withdrawal.md": "# 0001. Planted withdrawal\n\nStatus: Accepted\n\n## Decision\n\nThe third question is withdrawn.\n"}, ("docs/decisions/0001-planted-withdrawal.md: no Date line",)),
    ("an inherited record with a claim's status", {"docs/inherited/0005-planted-2nd.md": "# 0001. Planted withdrawal\n\nStatus: Supported\nDate: 2026-01-01\n\n## Decision\n\nThe third question is withdrawn.\n"}, ("docs/inherited/0005-planted-2nd.md: no legal Status line",)),
    ("a record with no name after its number", {"docs/decisions/0002-.md": "# 0001. Planted withdrawal\n\nStatus: Accepted\nDate: 2026-01-01\n\n## Decision\n\nThe third question is withdrawn.\n"}, ("docs/decisions/0002-.md: name breaks NNNN-kebab-title.md",)),
    ("a record named past its ending", {"docs/decisions/0002-planted.md.old.md": "# 0001. Planted withdrawal\n\nStatus: Accepted\nDate: 2026-01-01\n\n## Decision\n\nThe third question is withdrawn.\n"}, ("docs/decisions/0002-planted.md.old.md: name breaks NNNN-kebab-title.md",)),
    ("a record named with a capital", {"docs/decisions/0002-Planted.md": "# 0001. Planted withdrawal\n\nStatus: Accepted\nDate: 2026-01-01\n\n## Decision\n\nThe third question is withdrawn.\n"}, ("docs/decisions/0002-Planted.md: name breaks NNNN-kebab-title.md",)),
    ("a record named with digits and hyphens", {"docs/decisions/0002-planted-2nd-take.md": "# 0001. Planted withdrawal\n\nStatus: Accepted\nDate: 2026-01-01\n\n## Decision\n\nThe third question is withdrawn.\n"}, ()),
    ("a record with a number of three digits", {"docs/decisions/002-planted.md": "# 0001. Planted withdrawal\n\nStatus: Accepted\nDate: 2026-01-01\n\n## Decision\n\nThe third question is withdrawn.\n"}, ("docs/decisions/002-planted.md: name breaks NNNN-kebab-title.md",)),
    ("two decisions under one number", {"docs/decisions/0001-planted-twin.md": "# 0001. Planted withdrawal\n\nStatus: Accepted\nDate: 2026-01-01\n\n## Decision\n\nThe third question is withdrawn.\n"}, ("docs/decisions/: 0001-planted-twin.md and 0001-planted-withdrawal.md share the number 0001; renumber the newer record",)),
    ("two inherited records under one number", {"docs/inherited/0001-planted-first.md": "# 0001. Planted withdrawal\n\nStatus: Accepted\nDate: 2026-01-01\n\n## Decision\n\nThe third question is withdrawn.\n", "docs/inherited/0001-planted-twin.md": "# 0001. Planted withdrawal\n\nStatus: Accepted\nDate: 2026-01-01\n\n## Decision\n\nThe third question is withdrawn.\n"}, ("docs/inherited/: 0001-planted-first.md and 0001-planted-twin.md share the number 0001; recopy the folder whole from the template",)),
    ("two claims under one number", {"docs/claims/0001-planted-twin.md": "# 0001. Planted holds\n\nStatus: Supported\nDate: 2026-01-01\n\n## Claim\n\nIt holds.\n\n## Evidence\n\nA planted run.\n\n## Threats\n\nNone known.\n"}, ("docs/claims/: 0001-planted-holds.md and 0001-planted-twin.md share the number 0001; renumber the newer record",)),
    ("a decision and a claim under one number", {}, ()),
    ("a question whose section names a heading inside a line", {"docs/QUESTIONS.md": "# Questions\n\nThe planted aim, and what would answer it.\n\n## Open\n\n### 1. Does the planted thing hold?\n\nAs ## Open says, [Claim 0001](claims/0001-planted-holds.md) says so.\n\n### 2. Does the other hold?\n\nNot yet conjectured.\n\n### 3. Did the third matter?\n\nWithdrawn by [decision 0001](decisions/0001-planted-withdrawal.md).\n\n## Notes\n\nA closing section that asks nothing.\n"}, ()),
    ("an aim on the line under the title", {"docs/QUESTIONS.md": "# Questions\nThe planted aim, and what would answer it.\n\n## Open\n\n### 1. Does the planted thing hold?\n\n[Claim 0001](claims/0001-planted-holds.md) says so.\n\n### 2. Does the other hold?\n\nNot yet conjectured.\n\n### 3. Did the third matter?\n\nWithdrawn by [decision 0001](decisions/0001-planted-withdrawal.md).\n\n## Notes\n\nA closing section that asks nothing.\n"}, ()),
    ("a tree with no questions file", {"docs/QUESTIONS.md": None}, ()),
    ("a conjecture whose threats name the Evidence heading", {"docs/claims/0001-planted-holds.md": "# 0001. Planted holds\n\nStatus: Conjecture\nDate: 2026-01-01\n\n## Claim\n\nIt holds.\n\n## Evidence\n\nNone.\n\n## Threats\n\nAs ## Evidence says, nothing stands under it yet.\n"}, ()),
)


def prove_ledger_points() -> int:
    """Each point of the rules for the questions file and the numbered records, read without a run over a desk of the proof's own making, raises its findings and no other, and a desk the rules must take raises none; the questions a desk asks are read by their numbers, and none where it has no questions file."""
    failures = 0
    with tempfile.TemporaryDirectory() as scratch:
        desk = Path(scratch)
        unasked = asked_questions(desk)
        (desk / "docs").mkdir()
        (desk / QUESTIONS_FILE).write_text(LEDGER_DESK[QUESTIONS_FILE], encoding="utf-8")
        if unasked or asked_questions(desk) != [1, 2, 3]:
            failures += broken(f"the questions a desk asks were read as {unasked} with no questions file and {asked_questions(desk)} with its three")
    for name, changes, due in LEDGER_POINTS:
        with tempfile.TemporaryDirectory() as scratch:
            desk = Path(scratch)
            for rel, text in (LEDGER_DESK | changes).items():
                if text is not None:
                    (desk / rel).parent.mkdir(parents=True, exist_ok=True)
                    (desk / rel).write_text(text, encoding="utf-8")
            problems: list[str] = []
            check_questions(problems, desk)
            check_records(problems, desk)
        if not read_as(problems, due):
            failures += broken(f"of {name} the rules of the questions and the records said {problems or 'nothing'}, where {list(due) or 'nothing'} was due")
    return failures


# The points of the rules for the living documents, each read without a run over a desk of the proof's own
# making. The desk's documents are written out by name, since a desk cut from this audit's own list would follow
# it, and with them stand an upstream file, a manifest, a guide whose index has a row for each, and a state file.
LIVING_NAMES = (
    "AGENTS.md", "README.md", "STATE.md", "docs/QUESTIONS.md", "docs/ARCHITECTURE.md", "docs/BIBLIOGRAPHY.md", "docs/CONVENTIONS.md", "docs/LIVING.md", "docs/RECORDS.md", "docs/REVIEWS.md", "docs/SOURCES.md", "docs/PROSE.md", "docs/BASELINE.md", "docs/INVARIANTS.md",
)
LIVING_GUIDE = "# Planted guide\n\n## Documentation index\n\n| Document | What it is |\n| --- | --- |\n" + "".join(f"| [{rel}]({rel}) | Planted. |\n" for rel in (*LIVING_NAMES[1:], "docs/UPSTREAM.md")) + "| [docs/arrows/](docs/arrows/) | The manifests. |\n\n## Commands\n\nNone.\n"
# Two thousand and one words, and two thousand, written out for the same reason.
PAST_BUDGET, AT_BUDGET = "word " * 2001, "word " * 2000


def living_desk() -> dict[str, str]:
    """The files of the desk the living documents' points are read over."""
    desk = {rel: f"# Planted {rel}\n\nA planted line.\n" for rel in (*LIVING_NAMES, "docs/UPSTREAM.md", "docs/arrows/planted.md")}
    return desk | {"AGENTS.md": LIVING_GUIDE, "STATE.md": STATE_CANON}


def past_budget(rel: str) -> str:
    """One of the desk's documents a word past the budget, in the shape its own rules ask of it."""
    if rel == "STATE.md":
        return STATE_CANON.replace("- Nothing in flight.", f"- {PAST_BUDGET}(2099-01-01)")
    return LIVING_GUIDE + "\n" + PAST_BUDGET + "\n" if rel == "AGENTS.md" else f"# Planted\n\n{PAST_BUDGET}\n"


def living_points() -> list[tuple[str, dict[str, str | None], tuple[str, ...]]]:
    """Each point as its name, the desk's files changed, a path to its new text or to nothing where the file goes, and what the rules are then due to say."""
    row = "| [{0}]({0}) | Planted. |\n"
    folder = "| [docs/arrows/](docs/arrows/) | The manifests. |\n"
    unlisted = LIVING_GUIDE.replace(row.format("docs/PROSE.md"), "")
    return [
        ("the desk as it stands", {}, ()),
        ("a desk that holds no living document", dict.fromkeys(LIVING_NAMES), ("AGENTS.md: missing living document", "README.md: missing living document", "STATE.md: missing living document", "docs/QUESTIONS.md: missing living document", "docs/ARCHITECTURE.md: missing living document", "docs/BIBLIOGRAPHY.md: missing living document", "docs/CONVENTIONS.md: missing living document", "docs/LIVING.md: missing living document", "docs/RECORDS.md: missing living document", "docs/REVIEWS.md: missing living document", "docs/SOURCES.md: missing living document", "docs/PROSE.md: missing living document", "docs/BASELINE.md: missing living document", "docs/INVARIANTS.md: missing living document", "docs/UPSTREAM.md: not registered in the AGENTS.md index", "docs/arrows/planted.md: not registered in the AGENTS.md index")),
        ("every document a word past two thousand", {rel: past_budget(rel) for rel in living_desk()}, ("AGENTS.md: 2010 words of prose, budget is 2000", "docs/ARCHITECTURE.md: 2003 words of prose, budget is 2000", "docs/CONVENTIONS.md: 2003 words of prose, budget is 2000", "docs/LIVING.md: 2003 words of prose, budget is 2000", "docs/RECORDS.md: 2003 words of prose, budget is 2000", "docs/REVIEWS.md: 2003 words of prose, budget is 2000", "docs/SOURCES.md: 2003 words of prose, budget is 2000", "docs/PROSE.md: 2003 words of prose, budget is 2000", "docs/BASELINE.md: 2003 words of prose, budget is 2000", "docs/arrows/planted.md: 2003 words of prose, budget is 2000")),
        ("a document of two thousand words", {"docs/PROSE.md": AT_BUDGET + "\n"}, ()),
        ("a document of two thousand and one words", {"docs/PROSE.md": PAST_BUDGET + "\n"}, ("docs/PROSE.md: 2001 words of prose, budget is 2000",)),
        ("a document whose table and fenced block run long", {"docs/PROSE.md": "# Planted\n\n| " + PAST_BUDGET + "|\n\n```text\n" + PAST_BUDGET + "\n```\n\nA line of prose.\n"}, ()),
        ("a document with a fence that never closes", {"docs/PROSE.md": "# Planted\n\nA line.\n\n```text\n" + PAST_BUDGET + "\n"}, ()),
        ("documents with no row in the index", {"AGENTS.md": unlisted.replace(row.format("README.md"), "").replace(row.format("STATE.md"), "")}, ("STATE.md: not registered in the AGENTS.md index", "docs/PROSE.md: not registered in the AGENTS.md index")),
        ("a document named in the guide's words and in no row", {"AGENTS.md": unlisted.replace("None.\n", "See (docs/PROSE.md) in passing.\n")}, ("docs/PROSE.md: not registered in the AGENTS.md index",)),
        ("a document under docs/ that the list does not name, with its row", {"docs/EXTRA.md": "# Planted\n\nA line.\n", "AGENTS.md": LIVING_GUIDE.replace(folder, row.format("docs/EXTRA.md") + folder)}, ()),
        ("a document under docs/ that the list does not name, with no row", {"docs/EXTRA.md": "# Planted\n\nA line.\n"}, ("docs/EXTRA.md: not registered in the AGENTS.md index",)),
        ("a manifest where the index has no row for the folder", {"AGENTS.md": LIVING_GUIDE.replace(folder, "")}, ("docs/arrows/planted.md: not registered in the AGENTS.md index",)),
        ("a manifest with a row of its own", {"AGENTS.md": LIVING_GUIDE.replace(folder, row.format("docs/arrows/planted.md"))}, ()),
        ("a manifest past two thousand words", {"docs/arrows/planted.md": f"# Planted\n\n{PAST_BUDGET}\n"}, ("docs/arrows/planted.md: 2003 words of prose, budget is 2000",)),
        ("a guide with no index", {"AGENTS.md": "# Planted guide\n\nNo index here.\n"}, ("STATE.md: not registered in the AGENTS.md index", "docs/QUESTIONS.md: not registered in the AGENTS.md index", "docs/ARCHITECTURE.md: not registered in the AGENTS.md index", "docs/BIBLIOGRAPHY.md: not registered in the AGENTS.md index", "docs/CONVENTIONS.md: not registered in the AGENTS.md index", "docs/LIVING.md: not registered in the AGENTS.md index", "docs/RECORDS.md: not registered in the AGENTS.md index", "docs/REVIEWS.md: not registered in the AGENTS.md index", "docs/SOURCES.md: not registered in the AGENTS.md index", "docs/PROSE.md: not registered in the AGENTS.md index", "docs/BASELINE.md: not registered in the AGENTS.md index", "docs/INVARIANTS.md: not registered in the AGENTS.md index", "docs/UPSTREAM.md: not registered in the AGENTS.md index", "docs/arrows/planted.md: not registered in the AGENTS.md index")),
        ("a desk with no guide", {"AGENTS.md": None}, ("AGENTS.md: missing living document", "STATE.md: not registered in the AGENTS.md index", "docs/QUESTIONS.md: not registered in the AGENTS.md index", "docs/ARCHITECTURE.md: not registered in the AGENTS.md index", "docs/BIBLIOGRAPHY.md: not registered in the AGENTS.md index", "docs/CONVENTIONS.md: not registered in the AGENTS.md index", "docs/LIVING.md: not registered in the AGENTS.md index", "docs/RECORDS.md: not registered in the AGENTS.md index", "docs/REVIEWS.md: not registered in the AGENTS.md index", "docs/SOURCES.md: not registered in the AGENTS.md index", "docs/PROSE.md: not registered in the AGENTS.md index", "docs/BASELINE.md: not registered in the AGENTS.md index", "docs/INVARIANTS.md: not registered in the AGENTS.md index", "docs/UPSTREAM.md: not registered in the AGENTS.md index", "docs/arrows/planted.md: not registered in the AGENTS.md index")),
        ("a file under docs/ that is no markdown", {"docs/notes.txt": "A planted note.\n"}, ()),
        ("a state file out of its schema", {"STATE.md": STATE_CANON.replace("## Next", "## Queue")}, ("STATE.md: sections are ['Now', 'Queue', 'Deferred', 'Blocked'], not the four the schema fixes",)),
        ("an index whose own words name its heading", {"AGENTS.md": LIVING_GUIDE.replace("## Documentation index\n\n", "## Documentation index\n\nThe rows under ## Documentation index register a document.\n\n")}, ()),
    ]


def prove_living_points() -> int:
    """Each point of the rules for the living documents, read without a run over a desk of the proof's own making, raises its findings and no other: every document the list names is missed where the desk lacks it, a document is held to the budget at two thousand words and one unless the rule spares it, a table and a fenced block are not counted, a document is registered by a row of the index and a manifest by its folder's, and the state file is held to its schema."""
    failures = 0
    for name, changes, due in living_points():
        with tempfile.TemporaryDirectory() as scratch:
            desk = Path(scratch)
            for rel, text in (living_desk() | changes).items():
                if text is not None:
                    (desk / rel).parent.mkdir(parents=True, exist_ok=True)
                    (desk / rel).write_text(text, encoding="utf-8")
            problems: list[str] = []
            check_living(problems, desk)
        if not read_as(problems, due):
            failures += broken(f"of {name} the rules of the living documents said {problems or 'nothing'}, where {list(due) or 'nothing'} was due")
    return failures


# The points of the rules for the bibliography, for a cited key and for the standing of a source, each read
# without a run over a desk of the proof's own making: a bibliography with a floor and an entry of each shape of
# key and each standing, a supported claim, and a living document that cites them. A point is the desk's files
# changed, and what the rules are then due to say, a finding as it stands and an advice behind the word advised.
# The days are written as marks and set when the proof runs, today, ninety days ago and ninety-one.
SOURCE_DESK: dict[str, str] = {
    "docs/BIBLIOGRAPHY.md": "# Bibliography\n\nEvidence floor: grey, third tier\n\n- **planted9999**: Planted, P. 9999. A reviewed work. Source: reviewed.\n- **a1999**: A, A. 1999. A name of one letter. Source: reviewed.\n- **ab12019**: Ab, A. 2019. A digit in the name. Source: preprint, checked {today}.\n- **x-2019**: X. 2019. A standard of one letter. Source: grey, first tier.\n- **ieee754-2019**: IEEE. 2019. A standard,\n  its entry run onto a second line. Source: grey, second tier.\n- **ab-2019**: Ab. 2019. A standard. Source: grey, third tier.\n- **abc1999d**: Abc, D. 1999. A work withdrawn. Source: retracted, noticed 2026-01-01.\n",
    "docs/claims/0001-planted-holds.md": "# 0001. Planted holds\n\nStatus: Supported\nDate: 2026-01-01\n\n## Claim\n\nIt holds.\n\n## Evidence\n\nA reviewed work says so [planted9999].\n\n## Threats\n\nNone known.\n",
    "docs/PROSE.md": "# Planted prose\n\nThe works [planted9999], [a1999], [ab12019], [x-2019], [ieee754-2019], [ab-2019] and [abc1999d] are cited here.\n",
}
SOURCE_POINTS: tuple[tuple[str, dict[str, str | None], tuple[str, ...]], ...] = (
    ("the desk as it stands", {}, ()),
    ("a bullet at the margin that is no entry", {"docs/BIBLIOGRAPHY.md": "# Bibliography\n\nEvidence floor: grey, third tier\n\n- **planted9999**: Planted, P. 9999. A reviewed work. Source: reviewed.\n- A loose bullet\n- **a1999**: A, A. 1999. A name of one letter. Source: reviewed.\n- **ab12019**: Ab, A. 2019. A digit in the name. Source: preprint, checked {today}.\n- **x-2019**: X. 2019. A standard of one letter. Source: grey, first tier.\n- **ieee754-2019**: IEEE. 2019. A standard,\n  its entry run onto a second line. Source: grey, second tier.\n- **ab-2019**: Ab. 2019. A standard. Source: grey, third tier.\n- **abc1999d**: Abc, D. 1999. A work withdrawn. Source: retracted, noticed 2026-01-01.\n"}, ("docs/BIBLIOGRAPHY.md:6: a bullet at the margin that is no entry, so no check reads it",)),
    ("an entry whose key is not in bold", {"docs/BIBLIOGRAPHY.md": "# Bibliography\n\nEvidence floor: grey, third tier\n\n- **planted9999**: Planted, P. 9999. A reviewed work. Source: reviewed.\n- a1999: A, A. 1999. A name of one letter. Source: reviewed.\n- **ab12019**: Ab, A. 2019. A digit in the name. Source: preprint, checked {today}.\n- **x-2019**: X. 2019. A standard of one letter. Source: grey, first tier.\n- **ieee754-2019**: IEEE. 2019. A standard,\n  its entry run onto a second line. Source: grey, second tier.\n- **ab-2019**: Ab. 2019. A standard. Source: grey, third tier.\n- **abc1999d**: Abc, D. 1999. A work withdrawn. Source: retracted, noticed 2026-01-01.\n"}, ("docs/BIBLIOGRAPHY.md:6: a bullet at the margin that is no entry, so no check reads it", "docs/PROSE.md: cited key [a1999] not in the bibliography")),
    ("an entry whose key has no colon", {"docs/BIBLIOGRAPHY.md": "# Bibliography\n\nEvidence floor: grey, third tier\n\n- **planted9999**: Planted, P. 9999. A reviewed work. Source: reviewed.\n- **a1999** A, A. 1999. A name of one letter. Source: reviewed.\n- **ab12019**: Ab, A. 2019. A digit in the name. Source: preprint, checked {today}.\n- **x-2019**: X. 2019. A standard of one letter. Source: grey, first tier.\n- **ieee754-2019**: IEEE. 2019. A standard,\n  its entry run onto a second line. Source: grey, second tier.\n- **ab-2019**: Ab. 2019. A standard. Source: grey, third tier.\n- **abc1999d**: Abc, D. 1999. A work withdrawn. Source: retracted, noticed 2026-01-01.\n"}, ("docs/BIBLIOGRAPHY.md:6: a bullet at the margin that is no entry, so no check reads it", "docs/PROSE.md: cited key [a1999] not in the bibliography")),
    ("an entry with no standing", {"docs/BIBLIOGRAPHY.md": "# Bibliography\n\nEvidence floor: grey, third tier\n\n- **planted9999**: Planted, P. 9999. A reviewed work.\n- **a1999**: A, A. 1999. A name of one letter. Source: reviewed.\n- **ab12019**: Ab, A. 2019. A digit in the name. Source: preprint, checked {today}.\n- **x-2019**: X. 2019. A standard of one letter. Source: grey, first tier.\n- **ieee754-2019**: IEEE. 2019. A standard,\n  its entry run onto a second line. Source: grey, second tier.\n- **ab-2019**: Ab. 2019. A standard. Source: grey, third tier.\n- **abc1999d**: Abc, D. 1999. A work withdrawn. Source: retracted, noticed 2026-01-01.\n"}, ("docs/BIBLIOGRAPHY.md: [planted9999] closes with no standing",)),
    ("an entry whose standing is not its last words", {"docs/BIBLIOGRAPHY.md": "# Bibliography\n\nEvidence floor: grey, third tier\n\n- **planted9999**: Planted, P. 9999. Source: reviewed. A reviewed work.\n- **a1999**: A, A. 1999. A name of one letter. Source: reviewed.\n- **ab12019**: Ab, A. 2019. A digit in the name. Source: preprint, checked {today}.\n- **x-2019**: X. 2019. A standard of one letter. Source: grey, first tier.\n- **ieee754-2019**: IEEE. 2019. A standard,\n  its entry run onto a second line. Source: grey, second tier.\n- **ab-2019**: Ab. 2019. A standard. Source: grey, third tier.\n- **abc1999d**: Abc, D. 1999. A work withdrawn. Source: retracted, noticed 2026-01-01.\n"}, ("docs/BIBLIOGRAPHY.md: [planted9999] closes with no standing",)),
    ("an entry whose standing has spaces after it", {"docs/BIBLIOGRAPHY.md": "# Bibliography\n\nEvidence floor: grey, third tier\n\n- **planted9999**: Planted, P. 9999. A reviewed work. Source: reviewed.  \n- **a1999**: A, A. 1999. A name of one letter. Source: reviewed.\n- **ab12019**: Ab, A. 2019. A digit in the name. Source: preprint, checked {today}.\n- **x-2019**: X. 2019. A standard of one letter. Source: grey, first tier.\n- **ieee754-2019**: IEEE. 2019. A standard,\n  its entry run onto a second line. Source: grey, second tier.\n- **ab-2019**: Ab. 2019. A standard. Source: grey, third tier.\n- **abc1999d**: Abc, D. 1999. A work withdrawn. Source: retracted, noticed 2026-01-01.\n"}, ()),
    ("an entry of a fourth tier", {"docs/BIBLIOGRAPHY.md": "# Bibliography\n\nEvidence floor: grey, third tier\n\n- **planted9999**: Planted, P. 9999. A reviewed work. Source: reviewed.\n- **a1999**: A, A. 1999. A name of one letter. Source: reviewed.\n- **ab12019**: Ab, A. 2019. A digit in the name. Source: preprint, checked {today}.\n- **x-2019**: X. 2019. A standard of one letter. Source: grey, first tier.\n- **ieee754-2019**: IEEE. 2019. A standard,\n  its entry run onto a second line. Source: grey, second tier.\n- **ab-2019**: Ab. 2019. A standard. Source: grey, fourth tier.\n- **abc1999d**: Abc, D. 1999. A work withdrawn. Source: retracted, noticed 2026-01-01.\n"}, ("docs/BIBLIOGRAPHY.md: [ab-2019] closes with no standing",)),
    ("a preprint checked on a day that is none", {"docs/BIBLIOGRAPHY.md": "# Bibliography\n\nEvidence floor: grey, third tier\n\n- **planted9999**: Planted, P. 9999. A reviewed work. Source: reviewed.\n- **a1999**: A, A. 1999. A name of one letter. Source: reviewed.\n- **ab12019**: Ab, A. 2019. A digit in the name. Source: preprint, checked 2026-13-01.\n- **x-2019**: X. 2019. A standard of one letter. Source: grey, first tier.\n- **ieee754-2019**: IEEE. 2019. A standard,\n  its entry run onto a second line. Source: grey, second tier.\n- **ab-2019**: Ab. 2019. A standard. Source: grey, third tier.\n- **abc1999d**: Abc, D. 1999. A work withdrawn. Source: retracted, noticed 2026-01-01.\n"}, ("docs/BIBLIOGRAPHY.md: [ab12019] names a day that is not a date",)),
    ("a retraction noticed on a day that is none", {"docs/BIBLIOGRAPHY.md": "# Bibliography\n\nEvidence floor: grey, third tier\n\n- **planted9999**: Planted, P. 9999. A reviewed work. Source: reviewed.\n- **a1999**: A, A. 1999. A name of one letter. Source: reviewed.\n- **ab12019**: Ab, A. 2019. A digit in the name. Source: preprint, checked {today}.\n- **x-2019**: X. 2019. A standard of one letter. Source: grey, first tier.\n- **ieee754-2019**: IEEE. 2019. A standard,\n  its entry run onto a second line. Source: grey, second tier.\n- **ab-2019**: Ab. 2019. A standard. Source: grey, third tier.\n- **abc1999d**: Abc, D. 1999. A work withdrawn. Source: retracted, noticed 2026-02-30.\n"}, ("docs/BIBLIOGRAPHY.md: [abc1999d] names a day that is not a date",)),
    ("an entry whose second line is not indented", {"docs/BIBLIOGRAPHY.md": "# Bibliography\n\nEvidence floor: grey, third tier\n\n- **planted9999**: Planted, P. 9999. A reviewed work. Source: reviewed.\n- **a1999**: A, A. 1999. A name of one letter. Source: reviewed.\n- **ab12019**: Ab, A. 2019. A digit in the name. Source: preprint, checked {today}.\n- **x-2019**: X. 2019. A standard of one letter. Source: grey, first tier.\n- **ieee754-2019**: IEEE. 2019. A standard,\nits entry run onto a second line. Source: grey, second tier.\n- **ab-2019**: Ab. 2019. A standard. Source: grey, third tier.\n- **abc1999d**: Abc, D. 1999. A work withdrawn. Source: retracted, noticed 2026-01-01.\n"}, ("docs/BIBLIOGRAPHY.md: [ieee754-2019] closes with no standing",)),
    ("an entry whose second line is indented by one space", {"docs/BIBLIOGRAPHY.md": "# Bibliography\n\nEvidence floor: grey, third tier\n\n- **planted9999**: Planted, P. 9999. A reviewed work. Source: reviewed.\n- **a1999**: A, A. 1999. A name of one letter. Source: reviewed.\n- **ab12019**: Ab, A. 2019. A digit in the name. Source: preprint, checked {today}.\n- **x-2019**: X. 2019. A standard of one letter. Source: grey, first tier.\n- **ieee754-2019**: IEEE. 2019. A standard,\n its entry run onto a second line. Source: grey, second tier.\n- **ab-2019**: Ab. 2019. A standard. Source: grey, third tier.\n- **abc1999d**: Abc, D. 1999. A work withdrawn. Source: retracted, noticed 2026-01-01.\n"}, ("docs/BIBLIOGRAPHY.md: [ieee754-2019] closes with no standing",)),
    ("a floor off the list", {"docs/BIBLIOGRAPHY.md": "# Bibliography\n\nEvidence floor: gold\n\n- **planted9999**: Planted, P. 9999. A reviewed work. Source: reviewed.\n- **a1999**: A, A. 1999. A name of one letter. Source: reviewed.\n- **ab12019**: Ab, A. 2019. A digit in the name. Source: preprint, checked {today}.\n- **x-2019**: X. 2019. A standard of one letter. Source: grey, first tier.\n- **ieee754-2019**: IEEE. 2019. A standard,\n  its entry run onto a second line. Source: grey, second tier.\n- **ab-2019**: Ab. 2019. A standard. Source: grey, third tier.\n- **abc1999d**: Abc, D. 1999. A work withdrawn. Source: retracted, noticed 2026-01-01.\n"}, ("docs/BIBLIOGRAPHY.md: the evidence floor 'gold' is not one of reviewed, preprint, grey, first tier, grey, second tier, grey, third tier",)),
    ("a floor of retracted", {"docs/BIBLIOGRAPHY.md": "# Bibliography\n\nEvidence floor: retracted\n\n- **planted9999**: Planted, P. 9999. A reviewed work. Source: reviewed.\n- **a1999**: A, A. 1999. A name of one letter. Source: reviewed.\n- **ab12019**: Ab, A. 2019. A digit in the name. Source: preprint, checked {today}.\n- **x-2019**: X. 2019. A standard of one letter. Source: grey, first tier.\n- **ieee754-2019**: IEEE. 2019. A standard,\n  its entry run onto a second line. Source: grey, second tier.\n- **ab-2019**: Ab. 2019. A standard. Source: grey, third tier.\n- **abc1999d**: Abc, D. 1999. A work withdrawn. Source: retracted, noticed 2026-01-01.\n"}, ("docs/BIBLIOGRAPHY.md: the evidence floor 'retracted' is not one of reviewed, preprint, grey, first tier, grey, second tier, grey, third tier",)),
    ("a floor with spaces after it", {"docs/BIBLIOGRAPHY.md": "# Bibliography\n\nEvidence floor: reviewed  \n\n- **planted9999**: Planted, P. 9999. A reviewed work. Source: reviewed.\n- **a1999**: A, A. 1999. A name of one letter. Source: reviewed.\n- **ab12019**: Ab, A. 2019. A digit in the name. Source: preprint, checked {today}.\n- **x-2019**: X. 2019. A standard of one letter. Source: grey, first tier.\n- **ieee754-2019**: IEEE. 2019. A standard,\n  its entry run onto a second line. Source: grey, second tier.\n- **ab-2019**: Ab. 2019. A standard. Source: grey, third tier.\n- **abc1999d**: Abc, D. 1999. A work withdrawn. Source: retracted, noticed 2026-01-01.\n"}, ()),
    ("a floor named inside a line", {"docs/BIBLIOGRAPHY.md": "# Bibliography\n\nThe Evidence floor: gold\n\n- **planted9999**: Planted, P. 9999. A reviewed work. Source: reviewed.\n- **a1999**: A, A. 1999. A name of one letter. Source: reviewed.\n- **ab12019**: Ab, A. 2019. A digit in the name. Source: preprint, checked {today}.\n- **x-2019**: X. 2019. A standard of one letter. Source: grey, first tier.\n- **ieee754-2019**: IEEE. 2019. A standard,\n  its entry run onto a second line. Source: grey, second tier.\n- **ab-2019**: Ab. 2019. A standard. Source: grey, third tier.\n- **abc1999d**: Abc, D. 1999. A work withdrawn. Source: retracted, noticed 2026-01-01.\n"}, ()),
    ("two floor lines, one off the list", {"docs/BIBLIOGRAPHY.md": "# Bibliography\n\nEvidence floor: grey, third tier\nEvidence floor: gold\n\n- **planted9999**: Planted, P. 9999. A reviewed work. Source: reviewed.\n- **a1999**: A, A. 1999. A name of one letter. Source: reviewed.\n- **ab12019**: Ab, A. 2019. A digit in the name. Source: preprint, checked {today}.\n- **x-2019**: X. 2019. A standard of one letter. Source: grey, first tier.\n- **ieee754-2019**: IEEE. 2019. A standard,\n  its entry run onto a second line. Source: grey, second tier.\n- **ab-2019**: Ab. 2019. A standard. Source: grey, third tier.\n- **abc1999d**: Abc, D. 1999. A work withdrawn. Source: retracted, noticed 2026-01-01.\n"}, ("docs/BIBLIOGRAPHY.md: the evidence floor 'gold' is not one of reviewed, preprint, grey, first tier, grey, second tier, grey, third tier",)),
    ("a desk with no bibliography", {"docs/BIBLIOGRAPHY.md": None, "docs/PROSE.md": "# Planted prose\n\nNothing is cited here.\n", "docs/claims/0001-planted-holds.md": "# 0001. Planted holds\n\nStatus: Supported\nDate: 2026-01-01\n\n## Claim\n\nIt holds.\n\n## Evidence\n\nThe works say so in a planted run.\n\n## Threats\n\nNone known.\n"}, ()),
    ("a key the bibliography lacks", {"docs/PROSE.md": "# Planted prose\n\nThe works [missing9999], [a1999], [ab12019], [x-2019], [ieee754-2019], [ab-2019] and [abc1999d] are cited here.\n"}, ("docs/PROSE.md: cited key [missing9999] not in the bibliography",)),
    ("a key the bibliography lacks, in a claim", {"docs/claims/0001-planted-holds.md": "# 0001. Planted holds\n\nStatus: Supported\nDate: 2026-01-01\n\n## Claim\n\nIt holds.\n\n## Evidence\n\nThe works say so [missing9999].\n\n## Threats\n\nNone known.\n"}, ("docs/claims/0001-planted-holds.md: cited key [missing9999] not in the bibliography",)),
    ("a key the bibliography lacks, in a decision and a review", {"docs/decisions/0001-planted.md": "# 0001. Planted\n\nStatus: Accepted\nDate: 2026-01-01\n\nSee [missing9998].\n", "docs/reviews/2026-01-01-planted.md": "# Planted pass\n\nSee [missing9997].\n"}, ("docs/decisions/0001-planted.md: cited key [missing9998] not in the bibliography", "docs/reviews/2026-01-01-planted.md: cited key [missing9997] not in the bibliography")),
    ("a key the bibliography lacks, in a screening log", {"docs/screening/2026-01-01-planted.md": "# Planted log\n\nSee [missing9996].\n"}, ()),
    ("a key in a code span and in a fenced block", {"docs/PROSE.md": "# Planted prose\n\nThe works [planted9999], [a1999], [ab12019], [x-2019], [ieee754-2019], [ab-2019] and [abc1999d] are cited here, and `[missing9999]` is the form.\n\n```text\n[missing9998]\n```\n"}, ()),
    ("a key that opens a link", {"docs/PROSE.md": "# Planted prose\n\nThe works [planted9999], [a1999], [ab12019], [x-2019], [ieee754-2019], [ab-2019] and [abc1999d] are cited here, beside [missing9999](https://example.invalid).\n"}, ()),
    ("a key cited twice", {"docs/PROSE.md": "# Planted prose\n\nThe works [missing9999] and [missing9999], [a1999], [ab12019], [x-2019], [ieee754-2019], [ab-2019] and [abc1999d] are cited here.\n"}, ("docs/PROSE.md: cited key [missing9999] not in the bibliography", "docs/PROSE.md: cited key [missing9999] not in the bibliography")),
    ("a key with a capital", {"docs/PROSE.md": "# Planted prose\n\nThe works [planted9999], [a1999], [ab12019], [x-2019], [ieee754-2019], [ab-2019] and [abc1999d] are cited here, with [Smith2020].\n"}, ("docs/PROSE.md: [Smith2020] reads as a key and is outside the form, so no check resolves it",)),
    ("a key with a word after its year", {"docs/PROSE.md": "# Planted prose\n\nThe works [planted9999], [a1999], [ab12019], [x-2019], [ieee754-2019], [ab-2019] and [abc1999d] are cited here, with [smith2020draft].\n"}, ("docs/PROSE.md: [smith2020draft] reads as a key and is outside the form, so no check resolves it",)),
    ("a key with a hyphen in its name", {"docs/PROSE.md": "# Planted prose\n\nThe works [planted9999], [a1999], [ab12019], [x-2019], [ieee754-2019], [ab-2019] and [abc1999d] are cited here, with [van-dyke2020].\n"}, ("docs/PROSE.md: [van-dyke2020] reads as a key and is outside the form, so no check resolves it",)),
    ("a key in capitals with a digit in its name", {"docs/PROSE.md": "# Planted prose\n\nThe works [planted9999], [a1999], [ab12019], [x-2019], [ieee754-2019], [ab-2019] and [abc1999d] are cited here, with [RFC2119-1997x].\n"}, ("docs/PROSE.md: [RFC2119-1997x] reads as a key and is outside the form, so no check resolves it",)),
    ("a key of one capital and a year", {"docs/PROSE.md": "# Planted prose\n\nThe works [planted9999], [a1999], [ab12019], [x-2019], [ieee754-2019], [ab-2019] and [abc1999d] are cited here, with [A1999].\n"}, ("docs/PROSE.md: [A1999] reads as a key and is outside the form, so no check resolves it",)),
    ("brackets that hold no year", {"docs/PROSE.md": "# Planted prose\n\nThe works [planted9999], [a1999], [ab12019], [x-2019], [ieee754-2019], [ab-2019] and [abc1999d] are cited here, with [smith] and [a note] and [1999].\n"}, ()),
    ("a shaped key in a code span, and one that opens a link", {"docs/PROSE.md": "# Planted prose\n\nThe works [planted9999], [a1999], [ab12019], [x-2019], [ieee754-2019], [ab-2019] and [abc1999d] are cited here, with `[Smith2020]` and [Smith2021](https://example.invalid).\n"}, ()),
    ("a shaped key named twice", {"docs/PROSE.md": "# Planted prose\n\nThe works [planted9999], [a1999], [ab12019], [x-2019], [ieee754-2019], [ab-2019] and [abc1999d] are cited here, with [Smith2020] and again [Smith2020].\n"}, ("docs/PROSE.md: [Smith2020] reads as a key and is outside the form, so no check resolves it",)),
    ("a shaped key in a record", {"docs/decisions/0001-planted.md": "# 0001. Planted\n\nStatus: Accepted\nDate: 2026-01-01\n\nSee [Smith2020].\n"}, ("docs/decisions/0001-planted.md: [Smith2020] reads as a key and is outside the form, so no check resolves it",)),
    ("keys with a capital, a letter and a digit, and a hyphen after the year", {"docs/PROSE.md": "# Planted prose\n\nThe works [planted9999], [a1999], [ab12019], [x-2019], [ieee754-2019], [ab-2019] and [abc1999d] are cited here, with [smith2020Draft], [smith2020a5] and [smith2020-b].\n"}, ("docs/PROSE.md: [smith2020Draft] reads as a key and is outside the form, so no check resolves it", "docs/PROSE.md: [smith2020a5] reads as a key and is outside the form, so no check resolves it", "docs/PROSE.md: [smith2020-b] reads as a key and is outside the form, so no check resolves it")),
    ("a floor line that names nothing", {"docs/BIBLIOGRAPHY.md": "# Bibliography\n\nEvidence floor: \n\n- **planted9999**: Planted, P. 9999. A reviewed work. Source: reviewed.\n- **a1999**: A, A. 1999. A name of one letter. Source: reviewed.\n- **ab12019**: Ab, A. 2019. A digit in the name. Source: preprint, checked {today}.\n- **x-2019**: X. 2019. A standard of one letter. Source: grey, first tier.\n- **ieee754-2019**: IEEE. 2019. A standard,\n  its entry run onto a second line. Source: grey, second tier.\n- **ab-2019**: Ab. 2019. A standard. Source: grey, third tier.\n- **abc1999d**: Abc, D. 1999. A work withdrawn. Source: retracted, noticed 2026-01-01.\n"}, ()),
    ("a last entry with no standing, at the end of a file that no line break closes", {"docs/BIBLIOGRAPHY.md": "# Bibliography\n\nEvidence floor: grey, third tier\n\n- **planted9999**: Planted, P. 9999. A reviewed work. Source: reviewed.\n- **a1999**: A, A. 1999. A name of one letter. Source: reviewed.\n- **ab12019**: Ab, A. 2019. A digit in the name. Source: preprint, checked {today}.\n- **x-2019**: X. 2019. A standard of one letter. Source: grey, first tier.\n- **ieee754-2019**: IEEE. 2019. A standard,\n  its entry run onto a second line. Source: grey, second tier.\n- **ab-2019**: Ab. 2019. A standard. Source: grey, third tier.\n- **abc1999d**: Abc, D. 1999. A work withdrawn."}, ("docs/BIBLIOGRAPHY.md: [abc1999d] closes with no standing",)),
    ("a claim on works of every standing, the floor at the third tier", {"docs/claims/0001-planted-holds.md": "# 0001. Planted holds\n\nStatus: Supported\nDate: 2026-01-01\n\n## Claim\n\nIt holds.\n\n## Evidence\n\nThe works say so [a1999], [ab12019], [x-2019], [ieee754-2019], [ab-2019].\n\n## Threats\n\nNone known.\n"}, ()),
    ("a claim on works of every standing, the floor at the second tier", {"docs/BIBLIOGRAPHY.md": "# Bibliography\n\nEvidence floor: grey, second tier\n\n- **planted9999**: Planted, P. 9999. A reviewed work. Source: reviewed.\n- **a1999**: A, A. 1999. A name of one letter. Source: reviewed.\n- **ab12019**: Ab, A. 2019. A digit in the name. Source: preprint, checked {today}.\n- **x-2019**: X. 2019. A standard of one letter. Source: grey, first tier.\n- **ieee754-2019**: IEEE. 2019. A standard,\n  its entry run onto a second line. Source: grey, second tier.\n- **ab-2019**: Ab. 2019. A standard. Source: grey, third tier.\n- **abc1999d**: Abc, D. 1999. A work withdrawn. Source: retracted, noticed 2026-01-01.\n", "docs/claims/0001-planted-holds.md": "# 0001. Planted holds\n\nStatus: Supported\nDate: 2026-01-01\n\n## Claim\n\nIt holds.\n\n## Evidence\n\nThe works say so [a1999], [ab12019], [x-2019], [ieee754-2019], [ab-2019].\n\n## Threats\n\nNone known.\n"}, ("advised docs/claims/0001-planted-holds.md: Evidence cites [ab-2019], standing grey, third tier, below the floor grey, second tier",)),
    ("a claim on works of every standing, the floor at the first tier", {"docs/BIBLIOGRAPHY.md": "# Bibliography\n\nEvidence floor: grey, first tier\n\n- **planted9999**: Planted, P. 9999. A reviewed work. Source: reviewed.\n- **a1999**: A, A. 1999. A name of one letter. Source: reviewed.\n- **ab12019**: Ab, A. 2019. A digit in the name. Source: preprint, checked {today}.\n- **x-2019**: X. 2019. A standard of one letter. Source: grey, first tier.\n- **ieee754-2019**: IEEE. 2019. A standard,\n  its entry run onto a second line. Source: grey, second tier.\n- **ab-2019**: Ab. 2019. A standard. Source: grey, third tier.\n- **abc1999d**: Abc, D. 1999. A work withdrawn. Source: retracted, noticed 2026-01-01.\n", "docs/claims/0001-planted-holds.md": "# 0001. Planted holds\n\nStatus: Supported\nDate: 2026-01-01\n\n## Claim\n\nIt holds.\n\n## Evidence\n\nThe works say so [a1999], [ab12019], [x-2019], [ieee754-2019], [ab-2019].\n\n## Threats\n\nNone known.\n"}, ("advised docs/claims/0001-planted-holds.md: Evidence cites [ieee754-2019], standing grey, second tier, below the floor grey, first tier", "advised docs/claims/0001-planted-holds.md: Evidence cites [ab-2019], standing grey, third tier, below the floor grey, first tier")),
    ("a claim on works of every standing, the floor at a preprint", {"docs/BIBLIOGRAPHY.md": "# Bibliography\n\nEvidence floor: preprint\n\n- **planted9999**: Planted, P. 9999. A reviewed work. Source: reviewed.\n- **a1999**: A, A. 1999. A name of one letter. Source: reviewed.\n- **ab12019**: Ab, A. 2019. A digit in the name. Source: preprint, checked {today}.\n- **x-2019**: X. 2019. A standard of one letter. Source: grey, first tier.\n- **ieee754-2019**: IEEE. 2019. A standard,\n  its entry run onto a second line. Source: grey, second tier.\n- **ab-2019**: Ab. 2019. A standard. Source: grey, third tier.\n- **abc1999d**: Abc, D. 1999. A work withdrawn. Source: retracted, noticed 2026-01-01.\n", "docs/claims/0001-planted-holds.md": "# 0001. Planted holds\n\nStatus: Supported\nDate: 2026-01-01\n\n## Claim\n\nIt holds.\n\n## Evidence\n\nThe works say so [a1999], [ab12019], [x-2019], [ieee754-2019], [ab-2019].\n\n## Threats\n\nNone known.\n"}, ("advised docs/claims/0001-planted-holds.md: Evidence cites [ieee754-2019], standing grey, second tier, below the floor preprint", "advised docs/claims/0001-planted-holds.md: Evidence cites [ab-2019], standing grey, third tier, below the floor preprint")),
    ("a claim on works of every standing, the floor at reviewed", {"docs/BIBLIOGRAPHY.md": "# Bibliography\n\nEvidence floor: reviewed\n\n- **planted9999**: Planted, P. 9999. A reviewed work. Source: reviewed.\n- **a1999**: A, A. 1999. A name of one letter. Source: reviewed.\n- **ab12019**: Ab, A. 2019. A digit in the name. Source: preprint, checked {today}.\n- **x-2019**: X. 2019. A standard of one letter. Source: grey, first tier.\n- **ieee754-2019**: IEEE. 2019. A standard,\n  its entry run onto a second line. Source: grey, second tier.\n- **ab-2019**: Ab. 2019. A standard. Source: grey, third tier.\n- **abc1999d**: Abc, D. 1999. A work withdrawn. Source: retracted, noticed 2026-01-01.\n", "docs/claims/0001-planted-holds.md": "# 0001. Planted holds\n\nStatus: Supported\nDate: 2026-01-01\n\n## Claim\n\nIt holds.\n\n## Evidence\n\nThe works say so [a1999], [ab12019], [x-2019], [ieee754-2019], [ab-2019].\n\n## Threats\n\nNone known.\n"}, ("advised docs/claims/0001-planted-holds.md: Evidence cites [ab12019], standing preprint, below the floor reviewed", "advised docs/claims/0001-planted-holds.md: Evidence cites [x-2019], standing grey, first tier, below the floor reviewed", "advised docs/claims/0001-planted-holds.md: Evidence cites [ieee754-2019], standing grey, second tier, below the floor reviewed", "advised docs/claims/0001-planted-holds.md: Evidence cites [ab-2019], standing grey, third tier, below the floor reviewed")),
    ("a claim on works of every standing, no floor declared", {"docs/BIBLIOGRAPHY.md": "# Bibliography\n\n- **planted9999**: Planted, P. 9999. A reviewed work. Source: reviewed.\n- **a1999**: A, A. 1999. A name of one letter. Source: reviewed.\n- **ab12019**: Ab, A. 2019. A digit in the name. Source: preprint, checked {today}.\n- **x-2019**: X. 2019. A standard of one letter. Source: grey, first tier.\n- **ieee754-2019**: IEEE. 2019. A standard,\n  its entry run onto a second line. Source: grey, second tier.\n- **ab-2019**: Ab. 2019. A standard. Source: grey, third tier.\n- **abc1999d**: Abc, D. 1999. A work withdrawn. Source: retracted, noticed 2026-01-01.\n", "docs/claims/0001-planted-holds.md": "# 0001. Planted holds\n\nStatus: Supported\nDate: 2026-01-01\n\n## Claim\n\nIt holds.\n\n## Evidence\n\nThe works say so [a1999], [ab12019], [x-2019], [ieee754-2019], [ab-2019].\n\n## Threats\n\nNone known.\n"}, ()),
    ("a claim on works of every standing, the floor off the list", {"docs/BIBLIOGRAPHY.md": "# Bibliography\n\nEvidence floor: gold\n\n- **planted9999**: Planted, P. 9999. A reviewed work. Source: reviewed.\n- **a1999**: A, A. 1999. A name of one letter. Source: reviewed.\n- **ab12019**: Ab, A. 2019. A digit in the name. Source: preprint, checked {today}.\n- **x-2019**: X. 2019. A standard of one letter. Source: grey, first tier.\n- **ieee754-2019**: IEEE. 2019. A standard,\n  its entry run onto a second line. Source: grey, second tier.\n- **ab-2019**: Ab. 2019. A standard. Source: grey, third tier.\n- **abc1999d**: Abc, D. 1999. A work withdrawn. Source: retracted, noticed 2026-01-01.\n", "docs/claims/0001-planted-holds.md": "# 0001. Planted holds\n\nStatus: Supported\nDate: 2026-01-01\n\n## Claim\n\nIt holds.\n\n## Evidence\n\nThe works say so [a1999], [ab12019], [x-2019], [ieee754-2019], [ab-2019].\n\n## Threats\n\nNone known.\n"}, ("docs/BIBLIOGRAPHY.md: the evidence floor 'gold' is not one of reviewed, preprint, grey, first tier, grey, second tier, grey, third tier",)),
    ("a claim on a retracted work", {"docs/claims/0001-planted-holds.md": "# 0001. Planted holds\n\nStatus: Supported\nDate: 2026-01-01\n\n## Claim\n\nIt holds.\n\n## Evidence\n\nThe works say so [abc1999d].\n\n## Threats\n\nNone known.\n"}, ("advised docs/claims/0001-planted-holds.md: Evidence cites [abc1999d], retracted since it was entered",)),
    ("a claim on a retracted work, no floor declared", {"docs/BIBLIOGRAPHY.md": "# Bibliography\n\n- **planted9999**: Planted, P. 9999. A reviewed work. Source: reviewed.\n- **a1999**: A, A. 1999. A name of one letter. Source: reviewed.\n- **ab12019**: Ab, A. 2019. A digit in the name. Source: preprint, checked {today}.\n- **x-2019**: X. 2019. A standard of one letter. Source: grey, first tier.\n- **ieee754-2019**: IEEE. 2019. A standard,\n  its entry run onto a second line. Source: grey, second tier.\n- **ab-2019**: Ab. 2019. A standard. Source: grey, third tier.\n- **abc1999d**: Abc, D. 1999. A work withdrawn. Source: retracted, noticed 2026-01-01.\n", "docs/claims/0001-planted-holds.md": "# 0001. Planted holds\n\nStatus: Supported\nDate: 2026-01-01\n\n## Claim\n\nIt holds.\n\n## Evidence\n\nThe works say so [abc1999d].\n\n## Threats\n\nNone known.\n"}, ("advised docs/claims/0001-planted-holds.md: Evidence cites [abc1999d], retracted since it was entered",)),
    ("a claim on a retracted work it names among its threats", {"docs/claims/0001-planted-holds.md": "# 0001. Planted holds\n\nStatus: Supported\nDate: 2026-01-01\n\n## Claim\n\nIt holds.\n\n## Evidence\n\nThe works say so [abc1999d].\n\n## Threats\n\nThe work [abc1999d] was withdrawn.\n"}, ()),
    ("a claim below the floor that names the work among its threats", {"docs/BIBLIOGRAPHY.md": "# Bibliography\n\nEvidence floor: reviewed\n\n- **planted9999**: Planted, P. 9999. A reviewed work. Source: reviewed.\n- **a1999**: A, A. 1999. A name of one letter. Source: reviewed.\n- **ab12019**: Ab, A. 2019. A digit in the name. Source: preprint, checked {today}.\n- **x-2019**: X. 2019. A standard of one letter. Source: grey, first tier.\n- **ieee754-2019**: IEEE. 2019. A standard,\n  its entry run onto a second line. Source: grey, second tier.\n- **ab-2019**: Ab. 2019. A standard. Source: grey, third tier.\n- **abc1999d**: Abc, D. 1999. A work withdrawn. Source: retracted, noticed 2026-01-01.\n", "docs/claims/0001-planted-holds.md": "# 0001. Planted holds\n\nStatus: Supported\nDate: 2026-01-01\n\n## Claim\n\nIt holds.\n\n## Evidence\n\nThe works say so [ab-2019].\n\n## Threats\n\nThe source [ab-2019] is grey.\n"}, ()),
    ("a claim below the floor that names the work in a code span of its threats", {"docs/BIBLIOGRAPHY.md": "# Bibliography\n\nEvidence floor: reviewed\n\n- **planted9999**: Planted, P. 9999. A reviewed work. Source: reviewed.\n- **a1999**: A, A. 1999. A name of one letter. Source: reviewed.\n- **ab12019**: Ab, A. 2019. A digit in the name. Source: preprint, checked {today}.\n- **x-2019**: X. 2019. A standard of one letter. Source: grey, first tier.\n- **ieee754-2019**: IEEE. 2019. A standard,\n  its entry run onto a second line. Source: grey, second tier.\n- **ab-2019**: Ab. 2019. A standard. Source: grey, third tier.\n- **abc1999d**: Abc, D. 1999. A work withdrawn. Source: retracted, noticed 2026-01-01.\n", "docs/claims/0001-planted-holds.md": "# 0001. Planted holds\n\nStatus: Supported\nDate: 2026-01-01\n\n## Claim\n\nIt holds.\n\n## Evidence\n\nThe works say so [ab-2019].\n\n## Threats\n\nThe source `[ab-2019]` is grey.\n"}, ("advised docs/claims/0001-planted-holds.md: Evidence cites [ab-2019], standing grey, third tier, below the floor reviewed",)),
    ("a conjecture on a retracted work", {"docs/claims/0001-planted-holds.md": "# 0001. Planted holds\n\nStatus: Conjecture\nDate: 2026-01-01\n\n## Claim\n\nIt holds.\n\n## Evidence\n\nThe works say so [abc1999d].\n\n## Threats\n\nNone known.\n"}, ()),
    ("a claim on a work the bibliography lacks, the floor at reviewed", {"docs/BIBLIOGRAPHY.md": "# Bibliography\n\nEvidence floor: reviewed\n\n- **planted9999**: Planted, P. 9999. A reviewed work. Source: reviewed.\n- **a1999**: A, A. 1999. A name of one letter. Source: reviewed.\n- **ab12019**: Ab, A. 2019. A digit in the name. Source: preprint, checked {today}.\n- **x-2019**: X. 2019. A standard of one letter. Source: grey, first tier.\n- **ieee754-2019**: IEEE. 2019. A standard,\n  its entry run onto a second line. Source: grey, second tier.\n- **ab-2019**: Ab. 2019. A standard. Source: grey, third tier.\n- **abc1999d**: Abc, D. 1999. A work withdrawn. Source: retracted, noticed 2026-01-01.\n", "docs/claims/0001-planted-holds.md": "# 0001. Planted holds\n\nStatus: Supported\nDate: 2026-01-01\n\n## Claim\n\nIt holds.\n\n## Evidence\n\nThe works say so [missing9999].\n\n## Threats\n\nNone known.\n"}, ("docs/claims/0001-planted-holds.md: cited key [missing9999] not in the bibliography",)),
    ("a claim that cites one work below the floor twice", {"docs/BIBLIOGRAPHY.md": "# Bibliography\n\nEvidence floor: reviewed\n\n- **planted9999**: Planted, P. 9999. A reviewed work. Source: reviewed.\n- **a1999**: A, A. 1999. A name of one letter. Source: reviewed.\n- **ab12019**: Ab, A. 2019. A digit in the name. Source: preprint, checked {today}.\n- **x-2019**: X. 2019. A standard of one letter. Source: grey, first tier.\n- **ieee754-2019**: IEEE. 2019. A standard,\n  its entry run onto a second line. Source: grey, second tier.\n- **ab-2019**: Ab. 2019. A standard. Source: grey, third tier.\n- **abc1999d**: Abc, D. 1999. A work withdrawn. Source: retracted, noticed 2026-01-01.\n", "docs/claims/0001-planted-holds.md": "# 0001. Planted holds\n\nStatus: Supported\nDate: 2026-01-01\n\n## Claim\n\nIt holds.\n\n## Evidence\n\nThe works say so [ab-2019] and again [ab-2019].\n\n## Threats\n\nNone known.\n"}, ("advised docs/claims/0001-planted-holds.md: Evidence cites [ab-2019], standing grey, third tier, below the floor reviewed",)),
    ("a preprint checked ninety days ago", {"docs/BIBLIOGRAPHY.md": "# Bibliography\n\nEvidence floor: grey, third tier\n\n- **planted9999**: Planted, P. 9999. A reviewed work. Source: reviewed.\n- **a1999**: A, A. 1999. A name of one letter. Source: reviewed.\n- **ab12019**: Ab, A. 2019. A digit in the name. Source: preprint, checked {ninety}.\n- **x-2019**: X. 2019. A standard of one letter. Source: grey, first tier.\n- **ieee754-2019**: IEEE. 2019. A standard,\n  its entry run onto a second line. Source: grey, second tier.\n- **ab-2019**: Ab. 2019. A standard. Source: grey, third tier.\n- **abc1999d**: Abc, D. 1999. A work withdrawn. Source: retracted, noticed 2026-01-01.\n"}, ()),
    ("a preprint checked ninety-one days ago", {"docs/BIBLIOGRAPHY.md": "# Bibliography\n\nEvidence floor: grey, third tier\n\n- **planted9999**: Planted, P. 9999. A reviewed work. Source: reviewed.\n- **a1999**: A, A. 1999. A name of one letter. Source: reviewed.\n- **ab12019**: Ab, A. 2019. A digit in the name. Source: preprint, checked {ninety_one}.\n- **x-2019**: X. 2019. A standard of one letter. Source: grey, first tier.\n- **ieee754-2019**: IEEE. 2019. A standard,\n  its entry run onto a second line. Source: grey, second tier.\n- **ab-2019**: Ab. 2019. A standard. Source: grey, third tier.\n- **abc1999d**: Abc, D. 1999. A work withdrawn. Source: retracted, noticed 2026-01-01.\n"}, ("advised docs/BIBLIOGRAPHY.md: [ab12019] is a preprint last checked for a published version on {ninety_one}, past the 90-day horizon",)),
    ("a floor line with an entry straight after it", {"docs/BIBLIOGRAPHY.md": "# Bibliography\n\nEvidence floor: reviewed\n- **planted9999**: Planted, P. 9999. A reviewed work. Source: reviewed.\n- **a1999**: A, A. 1999. A name of one letter. Source: reviewed.\n- **ab12019**: Ab, A. 2019. A digit in the name. Source: preprint, checked {today}.\n- **x-2019**: X. 2019. A standard of one letter. Source: grey, first tier.\n- **ieee754-2019**: IEEE. 2019. A standard,\n  its entry run onto a second line. Source: grey, second tier.\n- **ab-2019**: Ab. 2019. A standard. Source: grey, third tier.\n- **abc1999d**: Abc, D. 1999. A work withdrawn. Source: retracted, noticed 2026-01-01.\n", "docs/claims/0001-planted-holds.md": "# 0001. Planted holds\n\nStatus: Supported\nDate: 2026-01-01\n\n## Claim\n\nIt holds.\n\n## Evidence\n\nA reviewed work says so [ab-2019].\n\n## Threats\n\nNone known.\n"}, ("advised docs/claims/0001-planted-holds.md: Evidence cites [ab-2019], standing grey, third tier, below the floor reviewed",)),
)


def prove_source_points() -> int:
    """Each point of the rules for the bibliography, a cited key and a source's standing, read without a run over a desk of the proof's own making, raises its findings and its advice and no other."""
    day = datetime.now(UTC).date()
    days = {"{today}": day.isoformat(), "{ninety}": (day - timedelta(days=90)).isoformat(), "{ninety_one}": (day - timedelta(days=91)).isoformat()}
    failures = 0
    for name, changes, due in SOURCE_POINTS:
        with tempfile.TemporaryDirectory() as scratch:
            desk = Path(scratch)
            for rel, text in (SOURCE_DESK | changes).items():
                if text is not None:
                    for mark, value in days.items():
                        text = text.replace(mark, value)
                    (desk / rel).parent.mkdir(parents=True, exist_ok=True)
                    (desk / rel).write_text(text, encoding="utf-8")
            problems: list[str] = []
            advice: list[str] = []
            check_bibliography(problems, desk)
            check_citations(problems, desk)
            check_key_form(problems, desk)
            advise_standing(advice, desk)
            advise_unchecked_preprints(advice, desk)
        said = [*problems, *(f"advised {line}" for line in advice)]
        wanted = tuple(functools.reduce(lambda words, pair: words.replace(*pair), days.items(), line) for line in due)
        if not read_as(said, wanted):
            failures += broken(f"of {name} the rules of the bibliography said {said or 'nothing'}, where {list(wanted) or 'nothing'} was due")
    if datetime.now(UTC).date() != day:
        # The day turned while the proof ran, so a preprint planted on the horizon's own day is a day off; the proof starts over.
        return prove_source_points()
    return failures


# The points of the rules for an arrow, its manifest and the figures its claims quote, each read without a run over
# a desk of the proof's own making: a questions file that asks two questions, one arrow with its manifest, and two
# claims pinned to the arrow that quote one figure with one value. A point is the desk's files changed, and the
# findings the rules are then due, each by the words it opens with.
ARROW_DESK: dict[str, str] = {
    "docs/QUESTIONS.md": "# Questions\n\nThe planted aim.\n\n## Open\n\n### 1. Does the planted thing hold?\n\n[Claim 0001](claims/0001-planted-holds.md) says so.\n\n### 2. Does the other hold?\n\nNot yet conjectured.\n",
    "arrows/planted/README.md": "# Planted\n",
    "docs/arrows/planted.md": "# Arrow: planted\n\n- **Style**: [Keel](../../../Keel/), the planted package,\n  whole and governed by its style.\n- **Serves**: question 1 of [the questions](../QUESTIONS.md), by\n  a planted run.\n- **Reproduce**: from `arrows/planted`, run the planted command,\n  which prints the planted figures.\n- **Claims resting on it**:\n  [0001, Planted holds](../claims/0001-planted-holds.md) and\n  [0002, Planted agrees](../claims/0002-planted-agrees.md).\n- **Verified**: 0001 at 0123456789ab, 0002 at 0123456789ab.\n",
    "docs/claims/0001-planted-holds.md": "# 0001. Planted holds\n\nStatus: Supported\nDate: 2026-01-01\n\n## Claim\n\nIt holds.\n\n## Evidence\n\nA run at arrows/planted at 0123456789ab.\n\nfigure drift: 5.000\n\n## Threats\n\nNone known.\n",
    "docs/claims/0002-planted-agrees.md": "# 0002. Planted agrees\n\nStatus: Supported\nDate: 2026-01-01\n\n## Claim\n\nIt holds.\n\n## Evidence\n\nA run at arrows/planted at 0123456789ab.\n\nfigure drift: 5.000\n\n## Threats\n\nNone known.\n",
}
ARROW_POINTS: tuple[tuple[str, dict[str, str | None], tuple[str, ...]], ...] = (
    ("the desk as it stands", {}, ()),
    ("an arrow with no manifest", {"arrows/bare/README.md": "# Bare\n"}, ("arrows/bare: no manifest at docs/arrows/bare.md",)),
    ("a manifest for an arrow that is not there", {"docs/arrows/ghost.md": "# Arrow: ghost\n\n- **Style**: [Keel](../../../Keel/), the planted package,\n  whole and governed by its style.\n- **Serves**: question 1 of [the questions](../QUESTIONS.md), by\n  a planted run.\n- **Reproduce**: from `arrows/planted`, run the planted command,\n  which prints the planted figures.\n"}, ("docs/arrows/ghost.md: manifest for an arrow that does not exist",)),
    ("a file beside the arrows that is no arrow", {"arrows/NOTES.md": "# Notes\n"}, ()),
    ("a file beside the manifests that is no manifest", {"docs/arrows/NOTES.txt": "Notes.\n"}, ()),
    ("an arrow and no folder of manifests", {"docs/arrows/planted.md": None}, ("arrows/planted: no manifest at docs/arrows/planted.md",)),
    ("a manifest and no folder of arrows", {"arrows/planted/README.md": None}, ("docs/arrows/planted.md: manifest for an arrow that does not exist",)),
    ("a desk with no arrow and no manifest", {"arrows/planted/README.md": None, "docs/arrows/planted.md": None}, ()),
    ("a manifest with no Style line", {"docs/arrows/planted.md": "# Arrow: planted\n\n- **Serves**: question 1 of [the questions](../QUESTIONS.md), by\n  a planted run.\n- **Reproduce**: from `arrows/planted`, run the planted command,\n  which prints the planted figures.\n- **Claims resting on it**:\n  [0001, Planted holds](../claims/0001-planted-holds.md) and\n  [0002, Planted agrees](../claims/0002-planted-agrees.md).\n- **Verified**: 0001 at 0123456789ab, 0002 at 0123456789ab.\n"}, ("docs/arrows/planted.md: names no style",)),
    ("a Style line that names a style the scan has no paths for", {"docs/arrows/planted.md": "# Arrow: planted\n\n- **Style**: [Nowhere](../../../Nowhere/).\n- **Serves**: question 1 of [the questions](../QUESTIONS.md), by\n  a planted run.\n- **Reproduce**: from `arrows/planted`, run the planted command,\n  which prints the planted figures.\n- **Claims resting on it**:\n  [0001, Planted holds](../claims/0001-planted-holds.md) and\n  [0002, Planted agrees](../claims/0002-planted-agrees.md).\n- **Verified**: 0001 at 0123456789ab, 0002 at 0123456789ab.\n"}, ("docs/arrows/planted.md: Style names 'Nowhere', which the stale-pin scan has no paths for",)),
    ("a Style line indented as the second line of another item", {"docs/arrows/planted.md": "# Arrow: planted\n\n- **Kind**: planted,\n  - **Style**: [Keel](../../../Keel/).\n- **Serves**: question 1 of [the questions](../QUESTIONS.md), by\n  a planted run.\n- **Reproduce**: from `arrows/planted`, run the planted command,\n  which prints the planted figures.\n- **Claims resting on it**:\n  [0001, Planted holds](../claims/0001-planted-holds.md) and\n  [0002, Planted agrees](../claims/0002-planted-agrees.md).\n- **Verified**: 0001 at 0123456789ab, 0002 at 0123456789ab.\n"}, ("docs/arrows/planted.md: names no style",)),
    ("a Style line whose link has no words", {"docs/arrows/planted.md": "# Arrow: planted\n\n- **Style**: [](../../../Keel/).\n- **Serves**: question 1 of [the questions](../QUESTIONS.md), by\n  a planted run.\n- **Reproduce**: from `arrows/planted`, run the planted command,\n  which prints the planted figures.\n- **Claims resting on it**:\n  [0001, Planted holds](../claims/0001-planted-holds.md) and\n  [0002, Planted agrees](../claims/0002-planted-agrees.md).\n- **Verified**: 0001 at 0123456789ab, 0002 at 0123456789ab.\n"}, ("docs/arrows/planted.md: names no style",)),
    ("a Style line with spaces inside its brackets", {"docs/arrows/planted.md": "# Arrow: planted\n\n- **Style**: [ Keel ](../../../Keel/).\n- **Serves**: question 1 of [the questions](../QUESTIONS.md), by\n  a planted run.\n- **Reproduce**: from `arrows/planted`, run the planted command,\n  which prints the planted figures.\n- **Claims resting on it**:\n  [0001, Planted holds](../claims/0001-planted-holds.md) and\n  [0002, Planted agrees](../claims/0002-planted-agrees.md).\n- **Verified**: 0001 at 0123456789ab, 0002 at 0123456789ab.\n"}, ()),
    ("a Style line that writes its style with no link", {"docs/arrows/planted.md": "# Arrow: planted\n\n- **Style**: Keel.\n- **Serves**: question 1 of [the questions](../QUESTIONS.md), by\n  a planted run.\n- **Reproduce**: from `arrows/planted`, run the planted command,\n  which prints the planted figures.\n- **Claims resting on it**:\n  [0001, Planted holds](../claims/0001-planted-holds.md) and\n  [0002, Planted agrees](../claims/0002-planted-agrees.md).\n- **Verified**: 0001 at 0123456789ab, 0002 at 0123456789ab.\n"}, ("docs/arrows/planted.md: names no style",)),
    ("two Style lines, the first of a style the scan has no paths for", {"docs/arrows/planted.md": "# Arrow: planted\n\n- **Style**: [Nowhere](../../../Nowhere/).\n- **Style**: [Keel](../../../Keel/).\n- **Serves**: question 1 of [the questions](../QUESTIONS.md), by\n  a planted run.\n- **Reproduce**: from `arrows/planted`, run the planted command,\n  which prints the planted figures.\n- **Claims resting on it**:\n  [0001, Planted holds](../claims/0001-planted-holds.md) and\n  [0002, Planted agrees](../claims/0002-planted-agrees.md).\n- **Verified**: 0001 at 0123456789ab, 0002 at 0123456789ab.\n"}, ("docs/arrows/planted.md: Style names 'Nowhere', which the stale-pin scan has no paths for",)),
    ("a manifest of the server's style", {"docs/arrows/planted.md": "# Arrow: planted\n\n- **Style**: [ArchetypeCore](../../../ArchtypeCore/).\n- **Serves**: question 1 of [the questions](../QUESTIONS.md), by\n  a planted run.\n- **Reproduce**: from `arrows/planted`, run the planted command,\n  which prints the planted figures.\n- **Claims resting on it**:\n  [0001, Planted holds](../claims/0001-planted-holds.md) and\n  [0002, Planted agrees](../claims/0002-planted-agrees.md).\n- **Verified**: 0001 at 0123456789ab, 0002 at 0123456789ab.\n"}, ()),
    ("a manifest of the client's style", {"docs/arrows/planted.md": "# Arrow: planted\n\n- **Style**: [Helm](../../../Helm/).\n- **Serves**: question 1 of [the questions](../QUESTIONS.md), by\n  a planted run.\n- **Reproduce**: from `arrows/planted`, run the planted command,\n  which prints the planted figures.\n- **Claims resting on it**:\n  [0001, Planted holds](../claims/0001-planted-holds.md) and\n  [0002, Planted agrees](../claims/0002-planted-agrees.md).\n- **Verified**: 0001 at 0123456789ab, 0002 at 0123456789ab.\n"}, ()),
    ("a manifest of the design seat's style", {"docs/arrows/planted.md": "# Arrow: planted\n\n- **Style**: [Loft](../../../Loft/).\n- **Serves**: question 1 of [the questions](../QUESTIONS.md), by\n  a planted run.\n- **Reproduce**: from `arrows/planted`, run the planted command,\n  which prints the planted figures.\n- **Claims resting on it**:\n  [0001, Planted holds](../claims/0001-planted-holds.md) and\n  [0002, Planted agrees](../claims/0002-planted-agrees.md).\n- **Verified**: 0001 at 0123456789ab, 0002 at 0123456789ab.\n"}, ()),
    ("a manifest with no Serves line", {"docs/arrows/planted.md": "# Arrow: planted\n\n- **Style**: [Keel](../../../Keel/), the planted package,\n  whole and governed by its style.\n- **Reproduce**: from `arrows/planted`, run the planted command,\n  which prints the planted figures.\n- **Claims resting on it**:\n  [0001, Planted holds](../claims/0001-planted-holds.md) and\n  [0002, Planted agrees](../claims/0002-planted-agrees.md).\n- **Verified**: 0001 at 0123456789ab, 0002 at 0123456789ab.\n"}, ("docs/arrows/planted.md: Serves names no question by number",)),
    ("a Serves line that names no question by number", {"docs/arrows/planted.md": "# Arrow: planted\n\n- **Style**: [Keel](../../../Keel/), the planted package,\n  whole and governed by its style.\n- **Serves**: the planted aim, by\n  a planted run.\n- **Reproduce**: from `arrows/planted`, run the planted command,\n  which prints the planted figures.\n- **Claims resting on it**:\n  [0001, Planted holds](../claims/0001-planted-holds.md) and\n  [0002, Planted agrees](../claims/0002-planted-agrees.md).\n- **Verified**: 0001 at 0123456789ab, 0002 at 0123456789ab.\n"}, ("docs/arrows/planted.md: Serves names no question by number",)),
    ("a Serves line whose question the file does not ask", {"docs/arrows/planted.md": "# Arrow: planted\n\n- **Style**: [Keel](../../../Keel/), the planted package,\n  whole and governed by its style.\n- **Serves**: question 9, by a planted run.\n- **Reproduce**: from `arrows/planted`, run the planted command,\n  which prints the planted figures.\n- **Claims resting on it**:\n  [0001, Planted holds](../claims/0001-planted-holds.md) and\n  [0002, Planted agrees](../claims/0002-planted-agrees.md).\n- **Verified**: 0001 at 0123456789ab, 0002 at 0123456789ab.\n"}, ("docs/arrows/planted.md: serves question 9, which docs/QUESTIONS.md does not ask",)),
    ("a Serves line that names two questions, one the file does not ask", {"docs/arrows/planted.md": "# Arrow: planted\n\n- **Style**: [Keel](../../../Keel/), the planted package,\n  whole and governed by its style.\n- **Serves**: question 1 and question 9, by a planted run.\n- **Reproduce**: from `arrows/planted`, run the planted command,\n  which prints the planted figures.\n- **Claims resting on it**:\n  [0001, Planted holds](../claims/0001-planted-holds.md) and\n  [0002, Planted agrees](../claims/0002-planted-agrees.md).\n- **Verified**: 0001 at 0123456789ab, 0002 at 0123456789ab.\n"}, ("docs/arrows/planted.md: serves question 9, which docs/QUESTIONS.md does not ask",)),
    ("a Serves line that serves the second question", {"docs/arrows/planted.md": "# Arrow: planted\n\n- **Style**: [Keel](../../../Keel/), the planted package,\n  whole and governed by its style.\n- **Serves**: question 2, by a planted run.\n- **Reproduce**: from `arrows/planted`, run the planted command,\n  which prints the planted figures.\n- **Claims resting on it**:\n  [0001, Planted holds](../claims/0001-planted-holds.md) and\n  [0002, Planted agrees](../claims/0002-planted-agrees.md).\n- **Verified**: 0001 at 0123456789ab, 0002 at 0123456789ab.\n"}, ()),
    ("a question named on the second line of the Serves item", {"docs/arrows/planted.md": "# Arrow: planted\n\n- **Style**: [Keel](../../../Keel/), the planted package,\n  whole and governed by its style.\n- **Serves**: the planted aim, by\n  answering question 1.\n- **Reproduce**: from `arrows/planted`, run the planted command,\n  which prints the planted figures.\n- **Claims resting on it**:\n  [0001, Planted holds](../claims/0001-planted-holds.md) and\n  [0002, Planted agrees](../claims/0002-planted-agrees.md).\n- **Verified**: 0001 at 0123456789ab, 0002 at 0123456789ab.\n"}, ()),
    ("a question named on the second line of the Serves item, one the file does not ask", {"docs/arrows/planted.md": "# Arrow: planted\n\n- **Style**: [Keel](../../../Keel/), the planted package,\n  whole and governed by its style.\n- **Serves**: the planted aim, by\n  answering question 9.\n- **Reproduce**: from `arrows/planted`, run the planted command,\n  which prints the planted figures.\n- **Claims resting on it**:\n  [0001, Planted holds](../claims/0001-planted-holds.md) and\n  [0002, Planted agrees](../claims/0002-planted-agrees.md).\n- **Verified**: 0001 at 0123456789ab, 0002 at 0123456789ab.\n"}, ("docs/arrows/planted.md: serves question 9, which docs/QUESTIONS.md does not ask",)),
    ("a question named on the second line of the item before Serves", {"docs/arrows/planted.md": "# Arrow: planted\n\n- **Style**: [Keel](../../../Keel/), the planted package,\n  built before question 9 was asked.\n- **Serves**: question 1 of [the questions](../QUESTIONS.md), by\n  a planted run.\n- **Reproduce**: from `arrows/planted`, run the planted command,\n  which prints the planted figures.\n- **Claims resting on it**:\n  [0001, Planted holds](../claims/0001-planted-holds.md) and\n  [0002, Planted agrees](../claims/0002-planted-agrees.md).\n- **Verified**: 0001 at 0123456789ab, 0002 at 0123456789ab.\n"}, ()),
    ("a question named by the item after Serves", {"docs/arrows/planted.md": "# Arrow: planted\n\n- **Style**: [Keel](../../../Keel/), the planted package,\n  whole and governed by its style.\n- **Serves**: question 1 of [the questions](../QUESTIONS.md), by\n  a planted run.\n- **Reproduce**: as question 9 would have it, run the planted command.\n- **Claims resting on it**:\n  [0001, Planted holds](../claims/0001-planted-holds.md) and\n  [0002, Planted agrees](../claims/0002-planted-agrees.md).\n- **Verified**: 0001 at 0123456789ab, 0002 at 0123456789ab.\n"}, ()),
    ("a question named on the second line of the item after Serves", {"docs/arrows/planted.md": "# Arrow: planted\n\n- **Style**: [Keel](../../../Keel/), the planted package,\n  whole and governed by its style.\n- **Serves**: question 1 of [the questions](../QUESTIONS.md), by\n  a planted run.\n- **Reproduce**: run the planted command,\n  as question 9 would have it.\n- **Claims resting on it**:\n  [0001, Planted holds](../claims/0001-planted-holds.md) and\n  [0002, Planted agrees](../claims/0002-planted-agrees.md).\n- **Verified**: 0001 at 0123456789ab, 0002 at 0123456789ab.\n"}, ()),
    ("a question named below the list, after a blank line", {"docs/arrows/planted.md": "# Arrow: planted\n\n- **Style**: [Keel](../../../Keel/), the planted package,\n  whole and governed by its style.\n- **Serves**: question 1 of [the questions](../QUESTIONS.md), by\n  a planted run.\n- **Reproduce**: from `arrows/planted`, run the planted command,\n  which prints the planted figures.\n- **Claims resting on it**:\n  [0001, Planted holds](../claims/0001-planted-holds.md) and\n  [0002, Planted agrees](../claims/0002-planted-agrees.md).\n- **Verified**: 0001 at 0123456789ab, 0002 at 0123456789ab.\n\n  An indented line that names question 9.\n"}, ()),
    ("a desk with no questions file", {"docs/QUESTIONS.md": None}, ("docs/arrows/planted.md: serves question 1, which docs/QUESTIONS.md does not ask",)),
    ("a current claim the manifest does not list", {"docs/arrows/planted.md": "# Arrow: planted\n\n- **Style**: [Keel](../../../Keel/), the planted package,\n  whole and governed by its style.\n- **Serves**: question 1 of [the questions](../QUESTIONS.md), by\n  a planted run.\n- **Reproduce**: from `arrows/planted`, run the planted command,\n  which prints the planted figures.\n- **Claims resting on it**:\n  [0001, Planted holds](../claims/0001-planted-holds.md).\n- **Verified**: 0001 at 0123456789ab.\n"}, ("docs/arrows/planted.md: does not list 0002-planted-agrees.md, a current claim pinned to this arrow",)),
    ("a superseded claim the manifest still lists and verifies", {"docs/claims/0002-planted-agrees.md": "# 0002. Planted agrees\n\nStatus: Superseded by 0001\nDate: 2026-01-01\n\n## Claim\n\nIt holds.\n\n## Evidence\n\nA run at arrows/planted at 0123456789ab.\n\nfigure drift: 5.000\n\n## Threats\n\nNone known.\n"}, ("docs/arrows/planted.md: still lists 0002-planted-agrees.md, which is superseded", "docs/arrows/planted.md: verifies 0002, which is not a current claim pinned to this arrow")),
    ("a superseded claim the manifest lets go", {"docs/claims/0002-planted-agrees.md": "# 0002. Planted agrees\n\nStatus: Superseded by 0001\nDate: 2026-01-01\n\n## Claim\n\nIt holds.\n\n## Evidence\n\nA run at arrows/planted at 0123456789ab.\n\nfigure drift: 5.000\n\n## Threats\n\nNone known.\n", "docs/arrows/planted.md": "# Arrow: planted\n\n- **Style**: [Keel](../../../Keel/), the planted package,\n  whole and governed by its style.\n- **Serves**: question 1 of [the questions](../QUESTIONS.md), by\n  a planted run.\n- **Reproduce**: from `arrows/planted`, run the planted command,\n  which prints the planted figures.\n- **Claims resting on it**:\n  [0001, Planted holds](../claims/0001-planted-holds.md).\n- **Verified**: 0001 at 0123456789ab.\n"}, ()),
    ("a stale claim the manifest lists and verifies", {"docs/claims/0002-planted-agrees.md": "# 0002. Planted agrees\n\nStatus: Stale\nDate: 2026-01-01\n\n## Claim\n\nIt holds.\n\n## Evidence\n\nA run at arrows/planted at 0123456789ab.\n\nfigure drift: 5.000\n\n## Threats\n\nNone known.\n"}, ("docs/arrows/planted.md: verifies 0002, which is not a current claim pinned to this arrow",)),
    ("a stale claim the manifest lists and does not verify", {"docs/claims/0002-planted-agrees.md": "# 0002. Planted agrees\n\nStatus: Stale\nDate: 2026-01-01\n\n## Claim\n\nIt holds.\n\n## Evidence\n\nA run at arrows/planted at 0123456789ab.\n\nfigure drift: 5.000\n\n## Threats\n\nNone known.\n", "docs/arrows/planted.md": "# Arrow: planted\n\n- **Style**: [Keel](../../../Keel/), the planted package,\n  whole and governed by its style.\n- **Serves**: question 1 of [the questions](../QUESTIONS.md), by\n  a planted run.\n- **Reproduce**: from `arrows/planted`, run the planted command,\n  which prints the planted figures.\n- **Claims resting on it**:\n  [0001, Planted holds](../claims/0001-planted-holds.md) and\n  [0002, Planted agrees](../claims/0002-planted-agrees.md).\n- **Verified**: 0001 at 0123456789ab.\n"}, ()),
    ("a stale claim the manifest does not list", {"docs/claims/0002-planted-agrees.md": "# 0002. Planted agrees\n\nStatus: Stale\nDate: 2026-01-01\n\n## Claim\n\nIt holds.\n\n## Evidence\n\nA run at arrows/planted at 0123456789ab.\n\nfigure drift: 5.000\n\n## Threats\n\nNone known.\n", "docs/arrows/planted.md": "# Arrow: planted\n\n- **Style**: [Keel](../../../Keel/), the planted package,\n  whole and governed by its style.\n- **Serves**: question 1 of [the questions](../QUESTIONS.md), by\n  a planted run.\n- **Reproduce**: from `arrows/planted`, run the planted command,\n  which prints the planted figures.\n- **Claims resting on it**:\n  [0001, Planted holds](../claims/0001-planted-holds.md).\n- **Verified**: 0001 at 0123456789ab.\n"}, ("docs/arrows/planted.md: does not list 0002-planted-agrees.md, a current claim pinned to this arrow",)),
    ("a claim pinned to no arrow, which the manifest does not list", {"docs/claims/0003-planted-third.md": "# 0003. Planted third\n\nStatus: Supported\nDate: 2026-01-01\n\n## Claim\n\nIt holds.\n\n## Evidence\n\nA planted run.\n\n## Threats\n\nNone known.\n"}, ()),
    ("a claim pinned to another arrow, which the manifest does not list", {"docs/claims/0003-planted-third.md": "# 0003. Planted third\n\nStatus: Supported\nDate: 2026-01-01\n\n## Claim\n\nIt holds.\n\n## Evidence\n\nA run at arrows/other at 0123456789ab.\n\n## Threats\n\nNone known.\n"}, ()),
    ("a verification of a claim pinned to another arrow", {"docs/claims/0003-planted-third.md": "# 0003. Planted third\n\nStatus: Supported\nDate: 2026-01-01\n\n## Claim\n\nIt holds.\n\n## Evidence\n\nA run at arrows/other at 0123456789ab.\n\n## Threats\n\nNone known.\n", "docs/arrows/planted.md": "# Arrow: planted\n\n- **Style**: [Keel](../../../Keel/), the planted package,\n  whole and governed by its style.\n- **Serves**: question 1 of [the questions](../QUESTIONS.md), by\n  a planted run.\n- **Reproduce**: from `arrows/planted`, run the planted command,\n  which prints the planted figures.\n- **Claims resting on it**:\n  [0001, Planted holds](../claims/0001-planted-holds.md) and\n  [0002, Planted agrees](../claims/0002-planted-agrees.md).\n- **Verified**: 0001 at 0123456789ab, 0003 at 0123456789ab.\n"}, ("docs/arrows/planted.md: verifies 0003, which is not a current claim pinned to this arrow",)),
    ("a verification of a claim that is not there", {"docs/arrows/planted.md": "# Arrow: planted\n\n- **Style**: [Keel](../../../Keel/), the planted package,\n  whole and governed by its style.\n- **Serves**: question 1 of [the questions](../QUESTIONS.md), by\n  a planted run.\n- **Reproduce**: from `arrows/planted`, run the planted command,\n  which prints the planted figures.\n- **Claims resting on it**:\n  [0001, Planted holds](../claims/0001-planted-holds.md) and\n  [0002, Planted agrees](../claims/0002-planted-agrees.md).\n- **Verified**: 0001 at 0123456789ab, 0009 at 0123456789ab.\n"}, ("docs/arrows/planted.md: verifies 0009, which is not a current claim pinned to this arrow",)),
    ("a verification on the second line of the Verified item, of a claim that is not there", {"docs/arrows/planted.md": "# Arrow: planted\n\n- **Style**: [Keel](../../../Keel/), the planted package,\n  whole and governed by its style.\n- **Serves**: question 1 of [the questions](../QUESTIONS.md), by\n  a planted run.\n- **Reproduce**: from `arrows/planted`, run the planted command,\n  which prints the planted figures.\n- **Claims resting on it**:\n  [0001, Planted holds](../claims/0001-planted-holds.md) and\n  [0002, Planted agrees](../claims/0002-planted-agrees.md).\n- **Verified**: 0001 at 0123456789ab,\n  0009 at 0123456789ab.\n"}, ("docs/arrows/planted.md: verifies 0009, which is not a current claim pinned to this arrow",)),
    ("a third claim pinned to the arrow, which the manifest does not list", {"docs/claims/0003-planted-third.md": "# 0003. Planted third\n\nStatus: Supported\nDate: 2026-01-01\n\n## Claim\n\nIt holds.\n\n## Evidence\n\nA run at arrows/planted at 0123456789ab.\n\n## Threats\n\nNone known.\n"}, ("docs/arrows/planted.md: does not list 0003-planted-third.md, a current claim pinned to this arrow",)),
    ("a third claim pinned to the arrow, which the manifest lists", {"docs/claims/0003-planted-third.md": "# 0003. Planted third\n\nStatus: Supported\nDate: 2026-01-01\n\n## Claim\n\nIt holds.\n\n## Evidence\n\nA run at arrows/planted at 0123456789ab.\n\n## Threats\n\nNone known.\n", "docs/arrows/planted.md": "# Arrow: planted\n\n- **Style**: [Keel](../../../Keel/), the planted package,\n  whole and governed by its style.\n- **Serves**: question 1 of [the questions](../QUESTIONS.md), by\n  a planted run.\n- **Reproduce**: from `arrows/planted`, run the planted command,\n  which prints the planted figures.\n- **Claims resting on it**:\n  [0001, Planted holds](../claims/0001-planted-holds.md) and\n  [0002, Planted agrees](../claims/0002-planted-agrees.md).\n  [0003, Planted third](../claims/0003-planted-third.md).\n- **Verified**: 0001 at 0123456789ab, 0002 at 0123456789ab.\n"}, ()),
    ("a claim whose pin is wrapped onto a second line, which the manifest does not list", {"docs/claims/0003-planted-third.md": "# 0003. Planted third\n\nStatus: Supported\nDate: 2026-01-01\n\n## Claim\n\nIt holds.\n\n## Evidence\n\nA run at arrows/planted\nat 0123456789ab.\n\n## Threats\n\nNone known.\n"}, ("docs/arrows/planted.md: does not list 0003-planted-third.md, a current claim pinned to this arrow",)),
    ("a claim whose pin has its hash on a second line, which the manifest does not list", {"docs/claims/0003-planted-third.md": "# 0003. Planted third\n\nStatus: Supported\nDate: 2026-01-01\n\n## Claim\n\nIt holds.\n\n## Evidence\n\nA run at arrows/planted at\n0123456789ab.\n\n## Threats\n\nNone known.\n"}, ("docs/arrows/planted.md: does not list 0003-planted-third.md, a current claim pinned to this arrow",)),
    ("a claim whose arrow runs into the word at", {"docs/claims/0003-planted-third.md": "# 0003. Planted third\n\nStatus: Supported\nDate: 2026-01-01\n\n## Claim\n\nIt holds.\n\n## Evidence\n\nA run at arrows/plantedat 0123456789ab.\n\n## Threats\n\nNone known.\n"}, ()),
    ("a claim whose pin runs into the word at", {"docs/claims/0003-planted-third.md": "# 0003. Planted third\n\nStatus: Supported\nDate: 2026-01-01\n\n## Claim\n\nIt holds.\n\n## Evidence\n\nA run at arrows/planted at0123456789ab.\n\n## Threats\n\nNone known.\n"}, ()),
    ("a claim pinned at six characters", {"docs/claims/0003-planted-third.md": "# 0003. Planted third\n\nStatus: Supported\nDate: 2026-01-01\n\n## Claim\n\nIt holds.\n\n## Evidence\n\nA run at arrows/planted at 012345.\n\n## Threats\n\nNone known.\n"}, ()),
    ("a claim pinned at seven characters", {"docs/claims/0003-planted-third.md": "# 0003. Planted third\n\nStatus: Supported\nDate: 2026-01-01\n\n## Claim\n\nIt holds.\n\n## Evidence\n\nA run at arrows/planted at 0123456.\n\n## Threats\n\nNone known.\n"}, ("docs/arrows/planted.md: does not list 0003-planted-third.md, a current claim pinned to this arrow",)),
    ("a claim pinned at forty characters", {"docs/claims/0003-planted-third.md": "# 0003. Planted third\n\nStatus: Supported\nDate: 2026-01-01\n\n## Claim\n\nIt holds.\n\n## Evidence\n\nA run at arrows/planted at 0123456789abcdef0123456789abcdef01234567.\n\n## Threats\n\nNone known.\n"}, ("docs/arrows/planted.md: does not list 0003-planted-third.md, a current claim pinned to this arrow",)),
    ("a claim pinned at forty-one characters", {"docs/claims/0003-planted-third.md": "# 0003. Planted third\n\nStatus: Supported\nDate: 2026-01-01\n\n## Claim\n\nIt holds.\n\n## Evidence\n\nA run at arrows/planted at 0123456789abcdef0123456789abcdef012345670.\n\n## Threats\n\nNone known.\n"}, ()),
    ("a claim whose pin runs into a word", {"docs/claims/0003-planted-third.md": "# 0003. Planted third\n\nStatus: Supported\nDate: 2026-01-01\n\n## Claim\n\nIt holds.\n\n## Evidence\n\nA run at arrows/planted at 0123456xyz.\n\n## Threats\n\nNone known.\n"}, ()),
    ("a claim pinned in capitals", {"docs/claims/0003-planted-third.md": "# 0003. Planted third\n\nStatus: Supported\nDate: 2026-01-01\n\n## Claim\n\nIt holds.\n\n## Evidence\n\nA run at arrows/planted at 0123456789AB.\n\n## Threats\n\nNone known.\n"}, ()),
    ("an arrow with a digit and a hyphen in its name, whose claim its manifest does not list", {"arrows/planted-2/README.md": "# Planted\n", "docs/arrows/planted-2.md": "# Arrow: planted-2\n\n- **Style**: [Keel](../../../Keel/), the planted package,\n  whole and governed by its style.\n- **Serves**: question 1 of [the questions](../QUESTIONS.md), by\n  a planted run.\n- **Reproduce**: from `arrows/planted`, run the planted command,\n  which prints the planted figures.\n", "docs/claims/0003-planted-third.md": "# 0003. Planted third\n\nStatus: Supported\nDate: 2026-01-01\n\n## Claim\n\nIt holds.\n\n## Evidence\n\nA run at arrows/planted-2 at 0123456789ab.\n\n## Threats\n\nNone known.\n"}, ("docs/arrows/planted-2.md: does not list 0003-planted-third.md, a current claim pinned to this arrow",)),
    ("a desk with no claims", {"docs/claims/0001-planted-holds.md": None, "docs/claims/0002-planted-agrees.md": None}, ("docs/arrows/planted.md: verifies 0001, which is not a current claim pinned to this arrow", "docs/arrows/planted.md: verifies 0002, which is not a current claim pinned to this arrow")),
    ("two claims that quote one figure at one pin with two values", {"docs/claims/0002-planted-agrees.md": "# 0002. Planted agrees\n\nStatus: Supported\nDate: 2026-01-01\n\n## Claim\n\nIt holds.\n\n## Evidence\n\nA run at arrows/planted at 0123456789ab.\n\nfigure drift: 6.000\n\n## Threats\n\nNone known.\n"}, ("docs/claims/0002-planted-agrees.md: figure drift at pin 0123456789ab is 6.000, but 0001-planted-holds.md quotes 5.000",)),
    ("two values that open with one character", {"docs/claims/0002-planted-agrees.md": "# 0002. Planted agrees\n\nStatus: Supported\nDate: 2026-01-01\n\n## Claim\n\nIt holds.\n\n## Evidence\n\nA run at arrows/planted at 0123456789ab.\n\nfigure drift: 5.100\n\n## Threats\n\nNone known.\n"}, ("docs/claims/0002-planted-agrees.md: figure drift at pin 0123456789ab is 5.100, but 0001-planted-holds.md quotes 5.000",)),
    ("one figure at two pins with two values", {"docs/claims/0002-planted-agrees.md": "# 0002. Planted agrees\n\nStatus: Supported\nDate: 2026-01-01\n\n## Claim\n\nIt holds.\n\n## Evidence\n\nA run at arrows/planted at fedcba987654.\n\nfigure drift: 6.000\n\n## Threats\n\nNone known.\n"}, ()),
    ("two figures of two names at one pin", {"docs/claims/0002-planted-agrees.md": "# 0002. Planted agrees\n\nStatus: Supported\nDate: 2026-01-01\n\n## Claim\n\nIt holds.\n\n## Evidence\n\nA run at arrows/planted at 0123456789ab.\n\nfigure spread: 6.000\n\n## Threats\n\nNone known.\n"}, ()),
    ("a claim with two pins, its figure held at each", {"docs/claims/0002-planted-agrees.md": "# 0002. Planted agrees\n\nStatus: Supported\nDate: 2026-01-01\n\n## Claim\n\nIt holds.\n\n## Evidence\n\nA run at arrows/planted at 0123456789ab, and again at arrows/planted at fedcba987654.\n\nfigure drift: 5.000\n\n## Threats\n\nNone known.\n", "docs/claims/0003-planted-third.md": "# 0003. Planted third\n\nStatus: Supported\nDate: 2026-01-01\n\n## Claim\n\nIt holds.\n\n## Evidence\n\nA run at arrows/planted at fedcba987654.\n\nfigure drift: 6.000\n\n## Threats\n\nNone known.\n", "docs/arrows/planted.md": "# Arrow: planted\n\n- **Style**: [Keel](../../../Keel/), the planted package,\n  whole and governed by its style.\n- **Serves**: question 1 of [the questions](../QUESTIONS.md), by\n  a planted run.\n- **Reproduce**: from `arrows/planted`, run the planted command,\n  which prints the planted figures.\n- **Claims resting on it**:\n  [0001, Planted holds](../claims/0001-planted-holds.md) and\n  [0002, Planted agrees](../claims/0002-planted-agrees.md).\n  [0003, Planted third](../claims/0003-planted-third.md).\n- **Verified**: 0001 at 0123456789ab, 0002 at 0123456789ab.\n"}, ("docs/claims/0003-planted-third.md: figure drift at pin fedcba987654 is 6.000, but 0002-planted-agrees.md quotes 5.000",)),
    ("three claims, the third against the first", {"docs/claims/0003-planted-third.md": "# 0003. Planted third\n\nStatus: Supported\nDate: 2026-01-01\n\n## Claim\n\nIt holds.\n\n## Evidence\n\nA run at arrows/planted at 0123456789ab.\n\nfigure drift: 6.000\n\n## Threats\n\nNone known.\n", "docs/arrows/planted.md": "# Arrow: planted\n\n- **Style**: [Keel](../../../Keel/), the planted package,\n  whole and governed by its style.\n- **Serves**: question 1 of [the questions](../QUESTIONS.md), by\n  a planted run.\n- **Reproduce**: from `arrows/planted`, run the planted command,\n  which prints the planted figures.\n- **Claims resting on it**:\n  [0001, Planted holds](../claims/0001-planted-holds.md) and\n  [0002, Planted agrees](../claims/0002-planted-agrees.md).\n  [0003, Planted third](../claims/0003-planted-third.md).\n- **Verified**: 0001 at 0123456789ab, 0002 at 0123456789ab.\n"}, ("docs/claims/0003-planted-third.md: figure drift at pin 0123456789ab is 6.000, but 0001-planted-holds.md quotes 5.000",)),
    ("a claim that quotes one figure twice with two values", {"docs/claims/0001-planted-holds.md": "# 0001. Planted holds\n\nStatus: Supported\nDate: 2026-01-01\n\n## Claim\n\nIt holds.\n\n## Evidence\n\nA run at arrows/planted at 0123456789ab.\n\nfigure drift: 5.000\n\nfigure drift: 5.500\n\n## Threats\n\nNone known.\n"}, ("docs/claims/0001-planted-holds.md: figure drift at pin 0123456789ab is 5.500, but 0001-planted-holds.md quotes 5.000",)),
    ("a pin of forty characters, named by its first twelve", {"docs/claims/0001-planted-holds.md": "# 0001. Planted holds\n\nStatus: Supported\nDate: 2026-01-01\n\n## Claim\n\nIt holds.\n\n## Evidence\n\nA run at arrows/planted at 0123456789abcdef0123456789abcdef01234567.\n\nfigure drift: 5.000\n\n## Threats\n\nNone known.\n", "docs/claims/0002-planted-agrees.md": "# 0002. Planted agrees\n\nStatus: Supported\nDate: 2026-01-01\n\n## Claim\n\nIt holds.\n\n## Evidence\n\nA run at arrows/planted at 0123456789abcdef0123456789abcdef01234567.\n\nfigure drift: 6.000\n\n## Threats\n\nNone known.\n", "docs/arrows/planted.md": "# Arrow: planted\n\n- **Style**: [Keel](../../../Keel/), the planted package,\n  whole and governed by its style.\n- **Serves**: question 1 of [the questions](../QUESTIONS.md), by\n  a planted run.\n- **Reproduce**: from `arrows/planted`, run the planted command,\n  which prints the planted figures.\n- **Claims resting on it**:\n  [0001, Planted holds](../claims/0001-planted-holds.md) and\n  [0002, Planted agrees](../claims/0002-planted-agrees.md).\n"}, ("docs/claims/0002-planted-agrees.md: figure drift at pin 0123456789ab is 6.000, but 0001-planted-holds.md quotes 5.000",)),
    ("figures named with a digit, an underscore and a hyphen", {"docs/claims/0001-planted-holds.md": "# 0001. Planted holds\n\nStatus: Supported\nDate: 2026-01-01\n\n## Claim\n\nIt holds.\n\n## Evidence\n\nA run at arrows/planted at 0123456789ab.\n\nfigure drift2: 5\n\nfigure drift_a: 5\n\nfigure drift-a: 5\n\n## Threats\n\nNone known.\n", "docs/claims/0002-planted-agrees.md": "# 0002. Planted agrees\n\nStatus: Supported\nDate: 2026-01-01\n\n## Claim\n\nIt holds.\n\n## Evidence\n\nA run at arrows/planted at 0123456789ab.\n\nfigure drift2: 6\n\nfigure drift_a: 6\n\nfigure drift-a: 6\n\n## Threats\n\nNone known.\n", "docs/arrows/planted.md": "# Arrow: planted\n\n- **Style**: [Keel](../../../Keel/), the planted package,\n  whole and governed by its style.\n- **Serves**: question 1 of [the questions](../QUESTIONS.md), by\n  a planted run.\n- **Reproduce**: from `arrows/planted`, run the planted command,\n  which prints the planted figures.\n- **Claims resting on it**:\n  [0001, Planted holds](../claims/0001-planted-holds.md) and\n  [0002, Planted agrees](../claims/0002-planted-agrees.md).\n"}, ("docs/claims/0002-planted-agrees.md: figure drift2 at pin 0123456789ab is 6, but 0001-planted-holds.md quotes 5", "docs/claims/0002-planted-agrees.md: figure drift_a at pin 0123456789ab is 6, but 0001-planted-holds.md quotes 5", "docs/claims/0002-planted-agrees.md: figure drift-a at pin 0123456789ab is 6, but 0001-planted-holds.md quotes 5")),
    ("a figure with a capital in its name", {"docs/claims/0001-planted-holds.md": "# 0001. Planted holds\n\nStatus: Supported\nDate: 2026-01-01\n\n## Claim\n\nIt holds.\n\n## Evidence\n\nA run at arrows/planted at 0123456789ab.\n\nfigure Drift: 5.000\n\n## Threats\n\nNone known.\n", "docs/claims/0002-planted-agrees.md": "# 0002. Planted agrees\n\nStatus: Supported\nDate: 2026-01-01\n\n## Claim\n\nIt holds.\n\n## Evidence\n\nA run at arrows/planted at 0123456789ab.\n\nfigure Drift: 6.000\n\n## Threats\n\nNone known.\n", "docs/arrows/planted.md": "# Arrow: planted\n\n- **Style**: [Keel](../../../Keel/), the planted package,\n  whole and governed by its style.\n- **Serves**: question 1 of [the questions](../QUESTIONS.md), by\n  a planted run.\n- **Reproduce**: from `arrows/planted`, run the planted command,\n  which prints the planted figures.\n- **Claims resting on it**:\n  [0001, Planted holds](../claims/0001-planted-holds.md) and\n  [0002, Planted agrees](../claims/0002-planted-agrees.md).\n"}, ()),
    ("a figure with no name", {"docs/claims/0001-planted-holds.md": "# 0001. Planted holds\n\nStatus: Supported\nDate: 2026-01-01\n\n## Claim\n\nIt holds.\n\n## Evidence\n\nA run at arrows/planted at 0123456789ab.\n\nfigure : 5.000\n\n## Threats\n\nNone known.\n", "docs/claims/0002-planted-agrees.md": "# 0002. Planted agrees\n\nStatus: Supported\nDate: 2026-01-01\n\n## Claim\n\nIt holds.\n\n## Evidence\n\nA run at arrows/planted at 0123456789ab.\n\nfigure : 6.000\n\n## Threats\n\nNone known.\n", "docs/arrows/planted.md": "# Arrow: planted\n\n- **Style**: [Keel](../../../Keel/), the planted package,\n  whole and governed by its style.\n- **Serves**: question 1 of [the questions](../QUESTIONS.md), by\n  a planted run.\n- **Reproduce**: from `arrows/planted`, run the planted command,\n  which prints the planted figures.\n- **Claims resting on it**:\n  [0001, Planted holds](../claims/0001-planted-holds.md) and\n  [0002, Planted agrees](../claims/0002-planted-agrees.md).\n"}, ()),
    ("a figure named inside a line", {"docs/claims/0002-planted-agrees.md": "# 0002. Planted agrees\n\nStatus: Supported\nDate: 2026-01-01\n\n## Claim\n\nIt holds.\n\n## Evidence\n\nA run at arrows/planted at 0123456789ab.\n\nThe run calls this figure drift: 6.000\n\n## Threats\n\nNone known.\n"}, ()),
    ("a figure with no value", {"docs/claims/0001-planted-holds.md": "# 0001. Planted holds\n\nStatus: Supported\nDate: 2026-01-01\n\n## Claim\n\nIt holds.\n\n## Evidence\n\nA run at arrows/planted at 0123456789ab.\n\nfigure drift: \n\n## Threats\n\nNone known.\n", "docs/claims/0002-planted-agrees.md": "# 0002. Planted agrees\n\nStatus: Supported\nDate: 2026-01-01\n\n## Claim\n\nIt holds.\n\n## Evidence\n\nA run at arrows/planted at 0123456789ab.\n\nfigure drift: 6.000\n\n## Threats\n\nNone known.\n"}, ()),
    ("one value with spaces after it", {"docs/claims/0002-planted-agrees.md": "# 0002. Planted agrees\n\nStatus: Supported\nDate: 2026-01-01\n\n## Claim\n\nIt holds.\n\n## Evidence\n\nA run at arrows/planted at 0123456789ab.\n\nfigure drift: 5.000  \n\n## Threats\n\nNone known.\n"}, ()),
    ("two values, each with a line of text straight after it", {"docs/claims/0001-planted-holds.md": "# 0001. Planted holds\n\nStatus: Supported\nDate: 2026-01-01\n\n## Claim\n\nIt holds.\n\n## Evidence\n\nA run at arrows/planted at 0123456789ab.\n\nfigure drift: 5.000\nThe line after it.\n\n## Threats\n\nNone known.\n", "docs/claims/0002-planted-agrees.md": "# 0002. Planted agrees\n\nStatus: Supported\nDate: 2026-01-01\n\n## Claim\n\nIt holds.\n\n## Evidence\n\nA run at arrows/planted at 0123456789ab.\n\nfigure drift: 6.000\nThe line after it.\n\n## Threats\n\nNone known.\n", "docs/arrows/planted.md": "# Arrow: planted\n\n- **Style**: [Keel](../../../Keel/), the planted package,\n  whole and governed by its style.\n- **Serves**: question 1 of [the questions](../QUESTIONS.md), by\n  a planted run.\n- **Reproduce**: from `arrows/planted`, run the planted command,\n  which prints the planted figures.\n- **Claims resting on it**:\n  [0001, Planted holds](../claims/0001-planted-holds.md) and\n  [0002, Planted agrees](../claims/0002-planted-agrees.md).\n"}, ("docs/claims/0002-planted-agrees.md: figure drift at pin 0123456789ab is 6.000, but 0001-planted-holds.md quotes 5.000",)),
    ("a figure on the last line of a file that no line break closes", {"docs/claims/0002-planted-agrees.md": "# 0002. Planted agrees\n\nStatus: Supported\nDate: 2026-01-01\n\n## Claim\n\nIt holds.\n\n## Evidence\n\nA run at arrows/planted at 0123456789ab.\n\nfigure drift: 5.000\n\n## Threats\n\nNone known.\nfigure drift: 6.000"}, ("docs/claims/0002-planted-agrees.md: figure drift at pin 0123456789ab is 6.000, but 0001-planted-holds.md quotes 5.000",)),
    ("a figure beside a pin that names no arrow", {"docs/claims/0001-planted-holds.md": "# 0001. Planted holds\n\nStatus: Supported\nDate: 2026-01-01\n\n## Claim\n\nIt holds.\n\n## Evidence\n\nA run at arrows/ at 0123456789ab.\n\nfigure drift: 5.000\n\n## Threats\n\nNone known.\n", "docs/claims/0002-planted-agrees.md": "# 0002. Planted agrees\n\nStatus: Supported\nDate: 2026-01-01\n\n## Claim\n\nIt holds.\n\n## Evidence\n\nA run at arrows/ at 0123456789ab.\n\nfigure drift: 6.000\n\n## Threats\n\nNone known.\n", "docs/arrows/planted.md": "# Arrow: planted\n\n- **Style**: [Keel](../../../Keel/), the planted package,\n  whole and governed by its style.\n- **Serves**: question 1 of [the questions](../QUESTIONS.md), by\n  a planted run.\n- **Reproduce**: from `arrows/planted`, run the planted command,\n  which prints the planted figures.\n- **Claims resting on it**:\n  [0001, Planted holds](../claims/0001-planted-holds.md) and\n  [0002, Planted agrees](../claims/0002-planted-agrees.md).\n"}, ()),
    ("a figure beside an arrow that runs into the word at", {"docs/claims/0001-planted-holds.md": "# 0001. Planted holds\n\nStatus: Supported\nDate: 2026-01-01\n\n## Claim\n\nIt holds.\n\n## Evidence\n\nA run at arrows/plantedat 0123456789ab.\n\nfigure drift: 5.000\n\n## Threats\n\nNone known.\n", "docs/claims/0002-planted-agrees.md": "# 0002. Planted agrees\n\nStatus: Supported\nDate: 2026-01-01\n\n## Claim\n\nIt holds.\n\n## Evidence\n\nA run at arrows/plantedat 0123456789ab.\n\nfigure drift: 6.000\n\n## Threats\n\nNone known.\n", "docs/arrows/planted.md": "# Arrow: planted\n\n- **Style**: [Keel](../../../Keel/), the planted package,\n  whole and governed by its style.\n- **Serves**: question 1 of [the questions](../QUESTIONS.md), by\n  a planted run.\n- **Reproduce**: from `arrows/planted`, run the planted command,\n  which prints the planted figures.\n- **Claims resting on it**:\n  [0001, Planted holds](../claims/0001-planted-holds.md) and\n  [0002, Planted agrees](../claims/0002-planted-agrees.md).\n"}, ()),
    ("a figure beside a pin that runs into the word at", {"docs/claims/0001-planted-holds.md": "# 0001. Planted holds\n\nStatus: Supported\nDate: 2026-01-01\n\n## Claim\n\nIt holds.\n\n## Evidence\n\nA run at arrows/planted at0123456789ab.\n\nfigure drift: 5.000\n\n## Threats\n\nNone known.\n", "docs/claims/0002-planted-agrees.md": "# 0002. Planted agrees\n\nStatus: Supported\nDate: 2026-01-01\n\n## Claim\n\nIt holds.\n\n## Evidence\n\nA run at arrows/planted at0123456789ab.\n\nfigure drift: 6.000\n\n## Threats\n\nNone known.\n", "docs/arrows/planted.md": "# Arrow: planted\n\n- **Style**: [Keel](../../../Keel/), the planted package,\n  whole and governed by its style.\n- **Serves**: question 1 of [the questions](../QUESTIONS.md), by\n  a planted run.\n- **Reproduce**: from `arrows/planted`, run the planted command,\n  which prints the planted figures.\n- **Claims resting on it**:\n  [0001, Planted holds](../claims/0001-planted-holds.md) and\n  [0002, Planted agrees](../claims/0002-planted-agrees.md).\n"}, ()),
    ("a figure beside a pin of six characters", {"docs/claims/0001-planted-holds.md": "# 0001. Planted holds\n\nStatus: Supported\nDate: 2026-01-01\n\n## Claim\n\nIt holds.\n\n## Evidence\n\nA run at arrows/planted at 012345.\n\nfigure drift: 5.000\n\n## Threats\n\nNone known.\n", "docs/claims/0002-planted-agrees.md": "# 0002. Planted agrees\n\nStatus: Supported\nDate: 2026-01-01\n\n## Claim\n\nIt holds.\n\n## Evidence\n\nA run at arrows/planted at 012345.\n\nfigure drift: 6.000\n\n## Threats\n\nNone known.\n", "docs/arrows/planted.md": "# Arrow: planted\n\n- **Style**: [Keel](../../../Keel/), the planted package,\n  whole and governed by its style.\n- **Serves**: question 1 of [the questions](../QUESTIONS.md), by\n  a planted run.\n- **Reproduce**: from `arrows/planted`, run the planted command,\n  which prints the planted figures.\n- **Claims resting on it**:\n  [0001, Planted holds](../claims/0001-planted-holds.md) and\n  [0002, Planted agrees](../claims/0002-planted-agrees.md).\n"}, ()),
    ("a figure beside a pin of seven characters", {"docs/claims/0001-planted-holds.md": "# 0001. Planted holds\n\nStatus: Supported\nDate: 2026-01-01\n\n## Claim\n\nIt holds.\n\n## Evidence\n\nA run at arrows/planted at 0123456.\n\nfigure drift: 5.000\n\n## Threats\n\nNone known.\n", "docs/claims/0002-planted-agrees.md": "# 0002. Planted agrees\n\nStatus: Supported\nDate: 2026-01-01\n\n## Claim\n\nIt holds.\n\n## Evidence\n\nA run at arrows/planted at 0123456.\n\nfigure drift: 6.000\n\n## Threats\n\nNone known.\n", "docs/arrows/planted.md": "# Arrow: planted\n\n- **Style**: [Keel](../../../Keel/), the planted package,\n  whole and governed by its style.\n- **Serves**: question 1 of [the questions](../QUESTIONS.md), by\n  a planted run.\n- **Reproduce**: from `arrows/planted`, run the planted command,\n  which prints the planted figures.\n- **Claims resting on it**:\n  [0001, Planted holds](../claims/0001-planted-holds.md) and\n  [0002, Planted agrees](../claims/0002-planted-agrees.md).\n"}, ("docs/claims/0002-planted-agrees.md: figure drift at pin 0123456 is 6.000, but 0001-planted-holds.md quotes 5.000",)),
    ("a figure beside a pin of forty-one characters", {"docs/claims/0001-planted-holds.md": "# 0001. Planted holds\n\nStatus: Supported\nDate: 2026-01-01\n\n## Claim\n\nIt holds.\n\n## Evidence\n\nA run at arrows/planted at 0123456789abcdef0123456789abcdef012345670.\n\nfigure drift: 5.000\n\n## Threats\n\nNone known.\n", "docs/claims/0002-planted-agrees.md": "# 0002. Planted agrees\n\nStatus: Supported\nDate: 2026-01-01\n\n## Claim\n\nIt holds.\n\n## Evidence\n\nA run at arrows/planted at 0123456789abcdef0123456789abcdef012345670.\n\nfigure drift: 6.000\n\n## Threats\n\nNone known.\n", "docs/arrows/planted.md": "# Arrow: planted\n\n- **Style**: [Keel](../../../Keel/), the planted package,\n  whole and governed by its style.\n- **Serves**: question 1 of [the questions](../QUESTIONS.md), by\n  a planted run.\n- **Reproduce**: from `arrows/planted`, run the planted command,\n  which prints the planted figures.\n- **Claims resting on it**:\n  [0001, Planted holds](../claims/0001-planted-holds.md) and\n  [0002, Planted agrees](../claims/0002-planted-agrees.md).\n"}, ()),
    ("a figure beside a pin that runs into a word", {"docs/claims/0001-planted-holds.md": "# 0001. Planted holds\n\nStatus: Supported\nDate: 2026-01-01\n\n## Claim\n\nIt holds.\n\n## Evidence\n\nA run at arrows/planted at 0123456xyz.\n\nfigure drift: 5.000\n\n## Threats\n\nNone known.\n", "docs/claims/0002-planted-agrees.md": "# 0002. Planted agrees\n\nStatus: Supported\nDate: 2026-01-01\n\n## Claim\n\nIt holds.\n\n## Evidence\n\nA run at arrows/planted at 0123456xyz.\n\nfigure drift: 6.000\n\n## Threats\n\nNone known.\n", "docs/arrows/planted.md": "# Arrow: planted\n\n- **Style**: [Keel](../../../Keel/), the planted package,\n  whole and governed by its style.\n- **Serves**: question 1 of [the questions](../QUESTIONS.md), by\n  a planted run.\n- **Reproduce**: from `arrows/planted`, run the planted command,\n  which prints the planted figures.\n- **Claims resting on it**:\n  [0001, Planted holds](../claims/0001-planted-holds.md) and\n  [0002, Planted agrees](../claims/0002-planted-agrees.md).\n"}, ()),
    ("a figure beside a pin wrapped onto a second line", {"docs/claims/0001-planted-holds.md": "# 0001. Planted holds\n\nStatus: Supported\nDate: 2026-01-01\n\n## Claim\n\nIt holds.\n\n## Evidence\n\nA run at arrows/planted\nat 0123456789ab.\n\nfigure drift: 5.000\n\n## Threats\n\nNone known.\n", "docs/claims/0002-planted-agrees.md": "# 0002. Planted agrees\n\nStatus: Supported\nDate: 2026-01-01\n\n## Claim\n\nIt holds.\n\n## Evidence\n\nA run at arrows/planted at\n0123456789ab.\n\nfigure drift: 6.000\n\n## Threats\n\nNone known.\n", "docs/arrows/planted.md": "# Arrow: planted\n\n- **Style**: [Keel](../../../Keel/), the planted package,\n  whole and governed by its style.\n- **Serves**: question 1 of [the questions](../QUESTIONS.md), by\n  a planted run.\n- **Reproduce**: from `arrows/planted`, run the planted command,\n  which prints the planted figures.\n- **Claims resting on it**:\n  [0001, Planted holds](../claims/0001-planted-holds.md) and\n  [0002, Planted agrees](../claims/0002-planted-agrees.md).\n"}, ("docs/claims/0002-planted-agrees.md: figure drift at pin 0123456789ab is 6.000, but 0001-planted-holds.md quotes 5.000",)),
)
# What a manifest alone makes the stale-pin scan watch in its arrow and what its Verified items verify, each a
# manifest of the proof's own making, the paths its style's row holds and the latest pin per claim number.
MANIFEST_READS: tuple[tuple[str, str | None, tuple[str, ...], dict[str, str]], ...] = (
    ("a manifest of the package's style", "# Arrow: planted\n\n- **Style**: [Keel](../../../Keel/), the planted package,\n  whole and governed by its style.\n- **Serves**: question 1 of [the questions](../QUESTIONS.md), by\n  a planted run.\n- **Reproduce**: from `arrows/planted`, run the planted command,\n  which prints the planted figures.\n- **Claims resting on it**:\n  [0001, Planted holds](../claims/0001-planted-holds.md) and\n  [0002, Planted agrees](../claims/0002-planted-agrees.md).\n- **Verified**: 0001 at 0123456789ab, 0002 at 0123456789ab.\n", ("src", "tests", "pyproject.toml"), {"0001": "0123456789ab", "0002": "0123456789ab"}),
    ("a manifest of the server's style", "# Arrow: planted\n\n- **Style**: [ArchetypeCore](../../../ArchtypeCore/).\n- **Serves**: question 1 of [the questions](../QUESTIONS.md), by\n  a planted run.\n- **Reproduce**: from `arrows/planted`, run the planted command,\n  which prints the planted figures.\n- **Claims resting on it**:\n  [0001, Planted holds](../claims/0001-planted-holds.md) and\n  [0002, Planted agrees](../claims/0002-planted-agrees.md).\n- **Verified**: 0001 at 0123456789ab, 0002 at 0123456789ab.\n", ("app", "db", "engines", "main.py", "tests", "requirements.txt", "pyproject.toml"), {"0001": "0123456789ab", "0002": "0123456789ab"}),
    ("a manifest of the client's style", "# Arrow: planted\n\n- **Style**: [Helm](../../../Helm/).\n- **Serves**: question 1 of [the questions](../QUESTIONS.md), by\n  a planted run.\n- **Reproduce**: from `arrows/planted`, run the planted command,\n  which prints the planted figures.\n- **Claims resting on it**:\n  [0001, Planted holds](../claims/0001-planted-holds.md) and\n  [0002, Planted agrees](../claims/0002-planted-agrees.md).\n- **Verified**: 0001 at 0123456789ab, 0002 at 0123456789ab.\n", ("src", "tests", "index.html", "package.json", "package-lock.json", "vite.config.ts", "tsconfig.json", "tsconfig.app.json", "tsconfig.node.json"), {"0001": "0123456789ab", "0002": "0123456789ab"}),
    ("a manifest of the design seat's style", "# Arrow: planted\n\n- **Style**: [Loft](../../../Loft/).\n- **Serves**: question 1 of [the questions](../QUESTIONS.md), by\n  a planted run.\n- **Reproduce**: from `arrows/planted`, run the planted command,\n  which prints the planted figures.\n- **Claims resting on it**:\n  [0001, Planted holds](../claims/0001-planted-holds.md) and\n  [0002, Planted agrees](../claims/0002-planted-agrees.md).\n- **Verified**: 0001 at 0123456789ab, 0002 at 0123456789ab.\n", ("src", "tests", "design", "brief.toml", "measures.toml", "tools.toml", "scripts/design_harness.py", "pyproject.toml"), {"0001": "0123456789ab", "0002": "0123456789ab"}),
    ("a manifest with no Style line", "# Arrow: planted\n\n- **Serves**: question 1 of [the questions](../QUESTIONS.md), by\n  a planted run.\n- **Reproduce**: from `arrows/planted`, run the planted command,\n  which prints the planted figures.\n- **Claims resting on it**:\n  [0001, Planted holds](../claims/0001-planted-holds.md) and\n  [0002, Planted agrees](../claims/0002-planted-agrees.md).\n- **Verified**: 0001 at 0123456789ab, 0002 at 0123456789ab.\n", (), {"0001": "0123456789ab", "0002": "0123456789ab"}),
    ("a manifest whose style the scan has no paths for", "# Arrow: planted\n\n- **Style**: [Nowhere](../../../Nowhere/).\n- **Serves**: question 1 of [the questions](../QUESTIONS.md), by\n  a planted run.\n- **Reproduce**: from `arrows/planted`, run the planted command,\n  which prints the planted figures.\n- **Claims resting on it**:\n  [0001, Planted holds](../claims/0001-planted-holds.md) and\n  [0002, Planted agrees](../claims/0002-planted-agrees.md).\n- **Verified**: 0001 at 0123456789ab, 0002 at 0123456789ab.\n", (), {"0001": "0123456789ab", "0002": "0123456789ab"}),
    ("an arrow with no manifest", None, (), {}),
    ("a manifest with no Verified item", "# Arrow: planted\n\n- **Style**: [Keel](../../../Keel/), the planted package,\n  whole and governed by its style.\n- **Serves**: question 1 of [the questions](../QUESTIONS.md), by\n  a planted run.\n- **Reproduce**: from `arrows/planted`, run the planted command,\n  which prints the planted figures.\n- **Claims resting on it**:\n  [0001, Planted holds](../claims/0001-planted-holds.md) and\n  [0002, Planted agrees](../claims/0002-planted-agrees.md).\n", ("src", "tests", "pyproject.toml"), {}),
    ("a claim verified twice in one item", "# Arrow: planted\n\n- **Style**: [Keel](../../../Keel/), the planted package,\n  whole and governed by its style.\n- **Serves**: question 1 of [the questions](../QUESTIONS.md), by\n  a planted run.\n- **Reproduce**: from `arrows/planted`, run the planted command,\n  which prints the planted figures.\n- **Claims resting on it**:\n  [0001, Planted holds](../claims/0001-planted-holds.md) and\n  [0002, Planted agrees](../claims/0002-planted-agrees.md).\n- **Verified**: 0001 at 0123456789ab, 0001 at fedcba987654.\n", ("src", "tests", "pyproject.toml"), {"0001": "fedcba987654"}),
    ("a claim verified in two items", "# Arrow: planted\n\n- **Style**: [Keel](../../../Keel/), the planted package,\n  whole and governed by its style.\n- **Serves**: question 1 of [the questions](../QUESTIONS.md), by\n  a planted run.\n- **Reproduce**: from `arrows/planted`, run the planted command,\n  which prints the planted figures.\n- **Claims resting on it**:\n  [0001, Planted holds](../claims/0001-planted-holds.md) and\n  [0002, Planted agrees](../claims/0002-planted-agrees.md).\n- **Verified**: 0001 at 0123456789ab.\n- **Verified**: 0001 at fedcba987654.\n", ("src", "tests", "pyproject.toml"), {"0001": "fedcba987654"}),
    ("a verification on the second line of the item", "# Arrow: planted\n\n- **Style**: [Keel](../../../Keel/), the planted package,\n  whole and governed by its style.\n- **Serves**: question 1 of [the questions](../QUESTIONS.md), by\n  a planted run.\n- **Reproduce**: from `arrows/planted`, run the planted command,\n  which prints the planted figures.\n- **Claims resting on it**:\n  [0001, Planted holds](../claims/0001-planted-holds.md) and\n  [0002, Planted agrees](../claims/0002-planted-agrees.md).\n- **Verified**: 0001 at 0123456789ab,\n  0002 at fedcba987654.\n", ("src", "tests", "pyproject.toml"), {"0001": "0123456789ab", "0002": "fedcba987654"}),
    ("a verification whose hash stands on the item's second line", "# Arrow: planted\n\n- **Style**: [Keel](../../../Keel/), the planted package,\n  whole and governed by its style.\n- **Serves**: question 1 of [the questions](../QUESTIONS.md), by\n  a planted run.\n- **Reproduce**: from `arrows/planted`, run the planted command,\n  which prints the planted figures.\n- **Claims resting on it**:\n  [0001, Planted holds](../claims/0001-planted-holds.md) and\n  [0002, Planted agrees](../claims/0002-planted-agrees.md).\n- **Verified**: 0001 at 0123456789ab, 0002 at\n  fedcba987654.\n", ("src", "tests", "pyproject.toml"), {"0001": "0123456789ab", "0002": "fedcba987654"}),
    ("a line after the item that is no part of it", "# Arrow: planted\n\n- **Style**: [Keel](../../../Keel/), the planted package,\n  whole and governed by its style.\n- **Serves**: question 1 of [the questions](../QUESTIONS.md), by\n  a planted run.\n- **Reproduce**: from `arrows/planted`, run the planted command,\n  which prints the planted figures.\n- **Claims resting on it**:\n  [0001, Planted holds](../claims/0001-planted-holds.md) and\n  [0002, Planted agrees](../claims/0002-planted-agrees.md).\n- **Verified**: 0001 at 0123456789ab.\n0002 at fedcba987654 is written at the margin.\n", ("src", "tests", "pyproject.toml"), {"0001": "0123456789ab"}),
    ("an item after the Verified item", "# Arrow: planted\n\n- **Style**: [Keel](../../../Keel/), the planted package,\n  whole and governed by its style.\n- **Serves**: question 1 of [the questions](../QUESTIONS.md), by\n  a planted run.\n- **Reproduce**: from `arrows/planted`, run the planted command,\n  which prints the planted figures.\n- **Claims resting on it**:\n  [0001, Planted holds](../claims/0001-planted-holds.md) and\n  [0002, Planted agrees](../claims/0002-planted-agrees.md).\n- **Verified**: 0001 at 0123456789ab.\n- **Tried**: 0002 at fedcba987654,\n  and 0003 at fedcba987654.\n", ("src", "tests", "pyproject.toml"), {"0001": "0123456789ab"}),
    ("the second line of the item before the Verified item", "# Arrow: planted\n\n- **Style**: [Keel](../../../Keel/), the planted package,\n  whole and governed by its style.\n- **Serves**: question 1 of [the questions](../QUESTIONS.md), by\n  a planted run.\n- **Reproduce**: from `arrows/planted`, run the planted command,\n  which prints the planted figures.\n- **Claims resting on it**:\n  [0001, Planted holds](../claims/0001-planted-holds.md) and\n  [0002, Planted agrees](../claims/0002-planted-agrees.md).\n  A run of 0002 at fedcba987654 was tried.\n- **Verified**: 0001 at 0123456789ab, 0002 at 0123456789ab.\n", ("src", "tests", "pyproject.toml"), {"0001": "0123456789ab", "0002": "0123456789ab"}),
    ("an indented line after a blank line below the item", "# Arrow: planted\n\n- **Style**: [Keel](../../../Keel/), the planted package,\n  whole and governed by its style.\n- **Serves**: question 1 of [the questions](../QUESTIONS.md), by\n  a planted run.\n- **Reproduce**: from `arrows/planted`, run the planted command,\n  which prints the planted figures.\n- **Claims resting on it**:\n  [0001, Planted holds](../claims/0001-planted-holds.md) and\n  [0002, Planted agrees](../claims/0002-planted-agrees.md).\n- **Verified**: 0001 at 0123456789ab, 0002 at 0123456789ab.\n\n  A run of 0003 at fedcba987654 was tried.\n", ("src", "tests", "pyproject.toml"), {"0001": "0123456789ab", "0002": "0123456789ab"}),
    ("a Verified item without its colon", "# Arrow: planted\n\n- **Style**: [Keel](../../../Keel/), the planted package,\n  whole and governed by its style.\n- **Serves**: question 1 of [the questions](../QUESTIONS.md), by\n  a planted run.\n- **Reproduce**: from `arrows/planted`, run the planted command,\n  which prints the planted figures.\n- **Claims resting on it**:\n  [0001, Planted holds](../claims/0001-planted-holds.md) and\n  [0002, Planted agrees](../claims/0002-planted-agrees.md).\n- **Verified** 0001 at 0123456789ab.\n", ("src", "tests", "pyproject.toml"), {}),
    ("a number of five digits", "# Arrow: planted\n\n- **Style**: [Keel](../../../Keel/), the planted package,\n  whole and governed by its style.\n- **Serves**: question 1 of [the questions](../QUESTIONS.md), by\n  a planted run.\n- **Reproduce**: from `arrows/planted`, run the planted command,\n  which prints the planted figures.\n- **Claims resting on it**:\n  [0001, Planted holds](../claims/0001-planted-holds.md) and\n  [0002, Planted agrees](../claims/0002-planted-agrees.md).\n- **Verified**: 10001 at 0123456789ab.\n", ("src", "tests", "pyproject.toml"), {}),
    ("a number of three digits", "# Arrow: planted\n\n- **Style**: [Keel](../../../Keel/), the planted package,\n  whole and governed by its style.\n- **Serves**: question 1 of [the questions](../QUESTIONS.md), by\n  a planted run.\n- **Reproduce**: from `arrows/planted`, run the planted command,\n  which prints the planted figures.\n- **Claims resting on it**:\n  [0001, Planted holds](../claims/0001-planted-holds.md) and\n  [0002, Planted agrees](../claims/0002-planted-agrees.md).\n- **Verified**: 001 at 0123456789ab.\n", ("src", "tests", "pyproject.toml"), {}),
    ("a pin of six characters", "# Arrow: planted\n\n- **Style**: [Keel](../../../Keel/), the planted package,\n  whole and governed by its style.\n- **Serves**: question 1 of [the questions](../QUESTIONS.md), by\n  a planted run.\n- **Reproduce**: from `arrows/planted`, run the planted command,\n  which prints the planted figures.\n- **Claims resting on it**:\n  [0001, Planted holds](../claims/0001-planted-holds.md) and\n  [0002, Planted agrees](../claims/0002-planted-agrees.md).\n- **Verified**: 0001 at 012345.\n", ("src", "tests", "pyproject.toml"), {}),
    ("a pin of seven characters", "# Arrow: planted\n\n- **Style**: [Keel](../../../Keel/), the planted package,\n  whole and governed by its style.\n- **Serves**: question 1 of [the questions](../QUESTIONS.md), by\n  a planted run.\n- **Reproduce**: from `arrows/planted`, run the planted command,\n  which prints the planted figures.\n- **Claims resting on it**:\n  [0001, Planted holds](../claims/0001-planted-holds.md) and\n  [0002, Planted agrees](../claims/0002-planted-agrees.md).\n- **Verified**: 0001 at 0123456.\n", ("src", "tests", "pyproject.toml"), {"0001": "0123456"}),
    ("a pin of forty characters", "# Arrow: planted\n\n- **Style**: [Keel](../../../Keel/), the planted package,\n  whole and governed by its style.\n- **Serves**: question 1 of [the questions](../QUESTIONS.md), by\n  a planted run.\n- **Reproduce**: from `arrows/planted`, run the planted command,\n  which prints the planted figures.\n- **Claims resting on it**:\n  [0001, Planted holds](../claims/0001-planted-holds.md) and\n  [0002, Planted agrees](../claims/0002-planted-agrees.md).\n- **Verified**: 0001 at 0123456789abcdef0123456789abcdef01234567.\n", ("src", "tests", "pyproject.toml"), {"0001": "0123456789abcdef0123456789abcdef01234567"}),
    ("a pin of forty-one characters", "# Arrow: planted\n\n- **Style**: [Keel](../../../Keel/), the planted package,\n  whole and governed by its style.\n- **Serves**: question 1 of [the questions](../QUESTIONS.md), by\n  a planted run.\n- **Reproduce**: from `arrows/planted`, run the planted command,\n  which prints the planted figures.\n- **Claims resting on it**:\n  [0001, Planted holds](../claims/0001-planted-holds.md) and\n  [0002, Planted agrees](../claims/0002-planted-agrees.md).\n- **Verified**: 0001 at 0123456789abcdef0123456789abcdef012345670.\n", ("src", "tests", "pyproject.toml"), {}),
    ("a pin that runs into a word", "# Arrow: planted\n\n- **Style**: [Keel](../../../Keel/), the planted package,\n  whole and governed by its style.\n- **Serves**: question 1 of [the questions](../QUESTIONS.md), by\n  a planted run.\n- **Reproduce**: from `arrows/planted`, run the planted command,\n  which prints the planted figures.\n- **Claims resting on it**:\n  [0001, Planted holds](../claims/0001-planted-holds.md) and\n  [0002, Planted agrees](../claims/0002-planted-agrees.md).\n- **Verified**: 0001 at 0123456xyz.\n", ("src", "tests", "pyproject.toml"), {}),
    ("a number that runs into the word at", "# Arrow: planted\n\n- **Style**: [Keel](../../../Keel/), the planted package,\n  whole and governed by its style.\n- **Serves**: question 1 of [the questions](../QUESTIONS.md), by\n  a planted run.\n- **Reproduce**: from `arrows/planted`, run the planted command,\n  which prints the planted figures.\n- **Claims resting on it**:\n  [0001, Planted holds](../claims/0001-planted-holds.md) and\n  [0002, Planted agrees](../claims/0002-planted-agrees.md).\n- **Verified**: 0001at 0123456789ab.\n", ("src", "tests", "pyproject.toml"), {}),
    ("a pin that runs into the word at", "# Arrow: planted\n\n- **Style**: [Keel](../../../Keel/), the planted package,\n  whole and governed by its style.\n- **Serves**: question 1 of [the questions](../QUESTIONS.md), by\n  a planted run.\n- **Reproduce**: from `arrows/planted`, run the planted command,\n  which prints the planted figures.\n- **Claims resting on it**:\n  [0001, Planted holds](../claims/0001-planted-holds.md) and\n  [0002, Planted agrees](../claims/0002-planted-agrees.md).\n- **Verified**: 0001 at0123456789ab.\n", ("src", "tests", "pyproject.toml"), {}),
    ("an indented line above the title", "  A run of 0003 at fedcba987654 stands above the title.\n# Arrow: planted\n\n- **Style**: [Keel](../../../Keel/), the planted package,\n  whole and governed by its style.\n- **Serves**: question 1 of [the questions](../QUESTIONS.md), by\n  a planted run.\n- **Reproduce**: from `arrows/planted`, run the planted command,\n  which prints the planted figures.\n- **Claims resting on it**:\n  [0001, Planted holds](../claims/0001-planted-holds.md) and\n  [0002, Planted agrees](../claims/0002-planted-agrees.md).\n- **Verified**: 0001 at 0123456789ab, 0002 at 0123456789ab.\n", ("src", "tests", "pyproject.toml"), {"0001": "0123456789ab", "0002": "0123456789ab"}),
)
# A desk whose claims and pass records write the word Recorded in every place it can stand, and the lines the audit
# then holds: the first Recorded line of a claim and each one in a pass record's Boundary, a line with something
# after the word, and no other.
RECORDED_DESK: dict[str, str] = {
    "docs/claims/0001-planted-recorded.md": "# 0001. Planted recorded\n\nStatus: Supported\nDate: 2026-01-01\n\n## Claim\n\nIt holds.\n\n## Evidence\n\nRecorded: one paid run, preserved as `docs/held.json`.\n\nRecorded: a second line the audit does not hold.\n\n## Threats\n\nNone known.\n",
    "docs/claims/0002-planted-plain.md": "# 0002. Planted plain\n\nStatus: Supported\nDate: 2026-01-01\n\n## Claim\n\nIt holds.\n\n## Evidence\n\nA planted run, of which nothing was Recorded: the word stands inside a line.\n\n## Threats\n\nNone known.\n",
    "docs/claims/0003-planted-empty.md": "# 0003. Planted empty\n\nStatus: Supported\nDate: 2026-01-01\n\n## Claim\n\nIt holds.\n\n## Evidence\n\nRecorded: \n\n## Threats\n\nNone known.\n",
    "docs/claims/NOTES.txt": "Recorded: a file that is no record.\n",
    "docs/reviews/2026-01-01-planted-pass.md": "# Planted pass\n\nRecorded: a line above the Boundary.\n\n## Boundary\n\nRecorded: the first search, preserved as `docs/first.json`.\n\nA line between them.\n\nRecorded: the second search, nothing preserved.\n\n## Found\n\nRecorded: a line below the Boundary.\n",
    "docs/reviews/2026-01-02-planted-bare.md": "# Planted bare\n\nRecorded: a pass record with no Boundary.\n",
}
RECORDED_HELD: tuple[tuple[str, str], ...] = (
    ("docs/claims/0001-planted-recorded.md", "one paid run, preserved as `docs/held.json`."),
    ("docs/reviews/2026-01-01-planted-pass.md", "the first search, preserved as `docs/first.json`."),
    ("docs/reviews/2026-01-01-planted-pass.md", "the second search, nothing preserved."),
)


def desk_of(scratch: str, files: Mapping[str, str | None]) -> Path:
    """A desk of a proof's own making, the folder given with each file written into it that is not left out, in the same bytes on every machine."""
    desk = Path(scratch)
    for rel, text in files.items():
        if text is not None:
            (desk / rel).parent.mkdir(parents=True, exist_ok=True)
            (desk / rel).write_text(text, encoding="utf-8", newline="\n")
    return desk


def prove_arrow_points() -> int:
    """Each point of the rules for an arrow, its manifest and the figures its claims quote, read without a run over a desk of the proof's own making, raises its findings and no other."""
    failures = 0
    for name, changes, due in ARROW_POINTS:
        with tempfile.TemporaryDirectory() as scratch:
            desk = desk_of(scratch, ARROW_DESK | changes)
            problems: list[str] = []
            check_arrows(problems, desk)
            check_figures(problems, desk)
        if not read_as(problems, due):
            failures += broken(f"of {name} the rules for an arrow said {problems or 'nothing'}, where {list(due) or 'nothing'} was due")
    return failures


def prove_manifest_reads() -> int:
    """A manifest alone, of the proof's own making, makes the scan watch the paths of its style's row and no other, and verifies each claim at the latest pin its Verified items give, an item read through the lines it is wrapped onto; an arrow with no manifest is watched nowhere and verifies nothing."""
    failures = 0
    for name, text, watched, verified in MANIFEST_READS:
        with tempfile.TemporaryDirectory() as scratch:
            desk = desk_of(scratch, {"docs/arrows/planted.md": text})
            read = (evidence_paths(desk, "planted"), verifications(desk, "planted"))
        if read != (watched, verified):
            failures += broken(f"of {name} the scan was read to watch {read[0] or 'nothing'} and the manifest to verify {read[1] or 'nothing'}, where {watched or 'nothing'} and {verified or 'nothing'} were due")
    return failures


def prove_recorded_lines() -> int:
    """Of a desk whose claims and pass records write the word Recorded in every place it can stand, the audit holds the first Recorded line of each claim and each one in a pass record's Boundary, and no other."""
    with tempfile.TemporaryDirectory() as scratch:
        held = recorded_lines(desk_of(scratch, RECORDED_DESK))
    if tuple(held) != RECORDED_HELD:
        return broken(f"the Recorded lines of a desk were read as {held}, where {list(RECORDED_HELD)} was due")
    return 0


# The points of the rule for a recorded observation, each read without a run over a desk of the proof's own making
# that is a repository of its own: an ignore file and the artifacts added to the index, one of them added though
# the ignore file covers its folder, and beside them on the disk, written after the add, an artifact never added,
# one the ignore file withholds, and the records whose Recorded lines the not-run list reads. A point is the words
# of a Recorded line and the findings due of it.
HELD_DESK: dict[str, str] = {
    ".gitignore": "kept-out/\ndocs/withheld.json\ndocs/forced/\nhttp-cache/\n-kept/\n@scope/\n*.secret\n",
    "docs/held.json": "{}\n",
    "docs/runs/one.json": "{}\n",
    "-open/run.json": "{}\n",
    "docs/forced/run.json": "{}\n",
}
HELD_LOOSE: dict[str, str] = {
    "docs/loose.json": "{}\n",
    "docs/withheld.json": "{}\n",
    "docs/claims/0001-planted-withheld-here.md": "# 0001. Planted withheld here\n\nStatus: Supported\nDate: 2026-01-01\n\n## Claim\n\nIt holds.\n\n## Evidence\n\nRecorded: one paid run, preserved as `docs/withheld.json`.\n\n## Threats\n\nNone known.\n",
    "docs/claims/0002-planted-withheld-away.md": "# 0002. Planted withheld away\n\nStatus: Supported\nDate: 2026-01-01\n\n## Claim\n\nIt holds.\n\n## Evidence\n\nRecorded: one paid run, preserved as `kept-out/run.json` and `kept-out/`.\n\n## Threats\n\nNone known.\n",
    "docs/claims/0003-planted-held.md": "# 0003. Planted held\n\nStatus: Supported\nDate: 2026-01-01\n\n## Claim\n\nIt holds.\n\n## Evidence\n\nRecorded: one paid run, preserved as `docs/held.json`.\n\n## Threats\n\nNone known.\n",
    "docs/claims/0004-planted-lacking.md": "# 0004. Planted lacking\n\nStatus: Supported\nDate: 2026-01-01\n\n## Claim\n\nIt holds.\n\n## Evidence\n\nRecorded: one paid run, preserved as `docs/ghost.json` and `docs/loose.json`.\n\n## Threats\n\nNone known.\n",
    "docs/claims/0005-planted-forced.md": "# 0005. Planted forced\n\nStatus: Supported\nDate: 2026-01-01\n\n## Claim\n\nIt holds.\n\n## Evidence\n\nRecorded: one paid run, preserved as `docs/forced/` and `docs/forced/run.json`.\n\n## Threats\n\nNone known.\n",
    "docs/reviews/2026-01-01-planted-pass.md": "# Planted pass\n\n## Boundary\n\nRecorded: the first search, preserved as `kept-out/search.json`.\n\n## Found\n\nNothing.\n",
}
RECORDED_POINTS: tuple[tuple[str, str, tuple[str, ...]], ...] = (
    ("an artifact the tree holds", "one paid run, preserved as `docs/held.json`.", ()),
    ("a folder the tree holds, named with its slash", "one paid run, preserved as `docs/runs/`.", ()),
    ("a folder the tree holds, named without its slash", "one paid run, preserved as `docs/runs`.", ()),
    ("an artifact that lies on the disk and was never added", "one paid run, preserved as `docs/loose.json`.", ("the claim: recorded evidence names `docs/loose.json`, which the tree does not hold",)),
    ("an artifact that is nowhere", "one paid run, preserved as `docs/ghost.json`.", ("the claim: recorded evidence names `docs/ghost.json`, which the tree does not hold",)),
    ("an artifact the ignore file withholds, which lies on the disk", "one paid run, preserved as `docs/withheld.json`.", ()),
    ("an artifact in a folder the ignore file withholds, which is nowhere", "one paid run, preserved as `kept-out/run.json`.", ()),
    ("a folder the ignore file withholds, named with its slash", "one paid run, preserved as `kept-out/`.", ()),
    ("a line that names nothing", "one paid run.", ("the claim: recorded evidence names nothing preserved",)),
    ("a line that says nothing was preserved", "one paid run, nothing preserved.", ()),
    ("a line whose only span is words", "one paid run, preserved as `plain words`.", ("the claim: recorded evidence names nothing preserved",)),
    ("a line whose only span is a path in no folder the tree knows", "one paid run, preserved as `elsewhere/run.json`.", ("the claim: recorded evidence names nothing preserved",)),
    ("a line whose only span holds a star", "one paid run, preserved as `docs/runs/*.json`.", ("the claim: recorded evidence names nothing preserved",)),
    ("a line whose path stands inside doubled backticks", "one paid run, preserved as `` `docs/ghost.json` ``.", ("the claim: recorded evidence names nothing preserved",)),
    ("two artifacts, one the tree holds and one it lacks", "one paid run, preserved as `docs/held.json` and `docs/ghost.json`.", ("the claim: recorded evidence names `docs/ghost.json`, which the tree does not hold",)),
    ("an artifact named from the root with a dot and a slash", "one paid run, preserved as `./docs/held.json`.", ()),
    ("an artifact named from the root with a slash", "one paid run, preserved as `/docs/held.json`.", ()),
    ("an artifact the tree lacks, named from the root with a dot and a slash", "one paid run, preserved as `./docs/ghost.json`.", ("the claim: recorded evidence names `./docs/ghost.json`, which the tree does not hold",)),
    ("an artifact the tree holds in a folder whose name opens with a hyphen", "one paid run, preserved as `/-open/run.json`.", ()),
    ("an artifact in a withheld folder whose name opens with a hyphen", "one paid run, preserved as `/-kept/run.json`.", ()),
    ("an artifact added all the same in a folder the ignore file covers", "one paid run, preserved as `docs/forced/run.json`.", ()),
    ("a folder the ignore file covers, an artifact in it added all the same", "one paid run, preserved as `docs/forced/`.", ()),
    ("a span that opens as an address does", "one paid run, preserved as `http-cache/run.json`.", ("the claim: recorded evidence names nothing preserved",)),
    ("a span that opens with a hyphen", "one paid run, preserved as `-kept/run.json`.", ("the claim: recorded evidence names nothing preserved",)),
    ("a span that opens with an at sign", "one paid run, preserved as `@scope/run.json`.", ("the claim: recorded evidence names nothing preserved",)),
    ("a span that holds a path and more words", "one paid run, preserved as `docs/held.json and more`.", ("the claim: recorded evidence names nothing preserved",)),
    ("a span that holds an address inside a path", "one paid run, preserved as `docs/a://b`.", ("the claim: recorded evidence names nothing preserved",)),
    ("a span that is a folder's bare name", "one paid run, preserved as `docs`.", ("the claim: recorded evidence names nothing preserved",)),
    ("a span that is a bare name the ignore file covers", "one paid run, preserved as `run.secret`.", ("the claim: recorded evidence names nothing preserved",)),
    ("the opening of a held file's name", "one paid run, preserved as `docs/held`.", ("the claim: recorded evidence names `docs/held`, which the tree does not hold",)),
    ("a pattern with a question mark that an artifact meets", "one paid run, preserved as `docs/runs/on?.json`.", ()),
    ("a pattern with a question mark that no artifact meets", "one paid run, preserved as `docs/runs/tw?.json`.", ("the claim: recorded evidence names `docs/runs/tw?.json`, which the tree does not hold",)),
    ("a pattern with a bracket that an artifact meets", "one paid run, preserved as `docs/runs/[o]ne.json`.", ()),
    ("a line that says nothing was preserved and names an artifact the tree lacks", "one paid run, nothing preserved, though `docs/ghost.json` was meant.", ("the claim: recorded evidence names `docs/ghost.json`, which the tree does not hold",)),
)
WITHHELD_DUE: tuple[str, ...] = (
    "check_recorded did not run on `docs/withheld.json` for docs/claims/0001-planted-withheld-here.md: the ignore file keeps it outside the tree, which no checkout can vouch for; present on this machine",
    "check_recorded did not run on `kept-out/run.json` for docs/claims/0002-planted-withheld-away.md: the ignore file keeps it outside the tree, which no checkout can vouch for; absent from this machine",
    "check_recorded did not run on `kept-out/` for docs/claims/0002-planted-withheld-away.md: the ignore file keeps it outside the tree, which no checkout can vouch for; absent from this machine",
    "check_recorded did not run on `kept-out/search.json` for docs/reviews/2026-01-01-planted-pass.md: the ignore file keeps it outside the tree, which no checkout can vouch for; absent from this machine",
)
# The pin proof's repository holds one project: a copy of this audit, an arrow of the package's style, an arrow
# whose manifest names no style the scan knows, and artifacts added, never added and withheld by the ignore file.
# Its four commits bring the tree, move the first arrow's code, add its suite, and change its guide alone, so a
# claim pinned at each stands two moves, one move and no move behind. The claims are written after the commits,
# each as its name, its status and its evidence, and name a commit by a mark the proof sets once the commits are
# made: the commits in their order, the first by its whole hash, and the bytes of a file, which are no commit.
PINNED_COMMITS: tuple[dict[str, str], ...] = (
    {".gitignore": "kept-out/\ndocs/withheld.json\n", "arrows/planted/src/run.py": "A = 1\n", "arrows/planted/README.md": "# Planted\n", "arrows/plain/src/run.py": "A = 1\n", "docs/held.json": "{}\n", "docs/runs/one.json": "{}\n"},
    {"arrows/planted/src/run.py": "A = 2\n", "arrows/plain/src/run.py": "A = 2\n"},
    {"arrows/planted/tests/test_run.py": "B = 1\n"},
    {"arrows/planted/README.md": "# Planted, said anew\n"},
)
PINNED_CLAIMS: tuple[tuple[str, str, str], ...] = (
    ("0001-two-moves-behind", "Supported", "run at arrows/planted at {c1}."),
    ("0002-one-move-behind", "Supported", "run at arrows/planted at {c2}."),
    ("0003-behind-the-guide-alone", "Supported", "run at arrows/planted at {c3}."),
    ("0004-at-the-head", "Supported", "run at arrows/planted at {c4}."),
    ("0005-stale", "Stale", "run at arrows/planted at {c1}."),
    ("0006-superseded", "Superseded by 0001", "run at arrows/planted at {c1}."),
    ("0007-recorded", "Supported", "Recorded: one paid run, preserved as `docs/held.json`.\n\nrun at arrows/planted at {c1}."),
    ("0008-verified-since", "Supported", "run at arrows/planted at {c1}."),
    ("0009-verified-a-move-ago", "Supported", "run at arrows/planted at {c1}."),
    ("0010-verified-at-its-pin", "Supported", "run at arrows/planted at {c1}."),
    ("0011-verified-before-its-pin", "Supported", "run at arrows/planted at {c2}."),
    ("0012-verified-nowhere", "Supported", "run at arrows/planted at {c1}."),
    ("0013-pinned-nowhere", "Supported", "run at arrows/planted at fedcba987654."),
    ("0014-stale-and-pinned-nowhere", "Stale", "run at arrows/planted at fedcba987655."),
    ("0015-pinned-at-a-file", "Supported", "run at arrows/planted at {file}."),
    ("0016-wrapped", "Supported", "run at arrows/planted\nat {c1}."),
    ("0017-by-its-whole-hash", "Supported", "run at arrows/planted at {whole}."),
    ("0018-two-pins", "Supported", "run at arrows/planted at {c3}, after a run at arrows/planted at {c2}."),
    ("0019-no-style", "Supported", "run at arrows/plain at {c1}."),
    ("0020-no-manifest", "Supported", "run at arrows/bare at {c1}."),
    ("0021-recorded-and-pinned-nowhere", "Supported", "Recorded: one paid run, nothing preserved.\n\nrun at arrows/planted at fedcba987656."),
    ("0022-untracked", "Supported", "Recorded: one paid run, preserved as `docs/loose.json`."),
    ("0023-withheld-here", "Supported", "Recorded: one paid run, preserved as `docs/withheld.json`."),
    ("0024-withheld-away", "Supported", "Recorded: one paid run, preserved as `kept-out/run.json`."),
    ("0025-names-nothing", "Supported", "Recorded: one paid run."),
    ("0026-a-folder", "Supported", "Recorded: one paid run, preserved as `docs/runs/`."),
    ("0027-by-a-pattern", "Supported", "Recorded: one paid run, preserved as `docs/runs/on?.json`."),
    ("0028-by-a-pattern-nothing-meets", "Supported", "Recorded: one paid run, preserved as `docs/runs/tw?.json`."),
    ("0029-one-of-two", "Supported", "Recorded: one paid run, preserved as `docs/held.json` and `docs/ghost.json`."),
    ("0030-the-opening-of-a-name", "Supported", "Recorded: one paid run, preserved as `docs/held`."),
)
PINNED_MANIFEST = "# Arrow: planted\n\n- **Style**: [Keel](../../../Keel/).\n- **Serves**: question 1, by a planted run.\n- **Claims resting on it**:\n{listed}- **Verified**: 0008 at {c3}, 0009 at {c2}, 0010 at {c1},\n  0011 at {c1}, 0012 at 0123456789ab.\n"
PINNED_LOOSE: dict[str, str] = {
    "docs/loose.json": "{}\n",
    "docs/withheld.json": "{}\n",
    "docs/arrows/plain.md": "# Arrow: plain\n\n- **Style**: [Nowhere](../../../Nowhere/).\n- **Serves**: question 1, by a planted run.\n- **Claims resting on it**:\n  0019-no-style.md\n",
    "docs/reviews/2026-01-01-planted-pass.md": "# Planted pass\n\n## Boundary\n\nRecorded: the first search, preserved as `kept-out/search.json`.\n\n## Found\n\nNothing.\n",
    "docs/decisions/0001-planted-withheld-link.md": "# 0001. Planted withheld link\n\nStatus: Accepted\nDate: 2026-01-01\n\n## Decision\n\nSee [the run](../../kept-out/run.json), kept outside the tree.\n",
}
# The words by which a line of the copy's run is one this proof reads, and each line due, by the words it opens with
# where it stands, a finding at the margin and an advice or a check not run two spaces in, under its heading.
PINNED_WORDS = ("is not a commit in this history", "evidence paths moved past", "older than the claim's pin", "recorded evidence names", "check_recorded did not run", "check_record_links did not run")
PINNED_DUE: tuple[str, ...] = (
    "  check_record_links did not run on `../../kept-out/run.json` for docs/decisions/0001-planted-withheld-link.md: the ignore file keeps it outside the tree, which no checkout can vouch for; absent from this machine",
    "  check_recorded did not run on `docs/withheld.json` for docs/claims/0023-withheld-here.md: the ignore file keeps it outside the tree, which no checkout can vouch for; present on this machine",
    "  check_recorded did not run on `kept-out/run.json` for docs/claims/0024-withheld-away.md: the ignore file keeps it outside the tree, which no checkout can vouch for; absent from this machine",
    "  check_recorded did not run on `kept-out/search.json` for docs/reviews/2026-01-01-planted-pass.md: the ignore file keeps it outside the tree, which no checkout can vouch for; absent from this machine",
    "  docs/claims/0001-two-moves-behind.md: arrows/planted evidence paths moved past pin {c1} (2 commit(s))",
    "  docs/claims/0002-one-move-behind.md: arrows/planted evidence paths moved past pin {c2} (1 commit(s))",
    "  docs/claims/0009-verified-a-move-ago.md: arrows/planted evidence paths moved past verification {c2} (1 commit(s))",
    "  docs/claims/0010-verified-at-its-pin.md: arrows/planted evidence paths moved past verification {c1} (2 commit(s))",
    "  docs/claims/0011-verified-before-its-pin.md: arrows/planted evidence paths moved past pin {c2} (1 commit(s))",
    "  docs/claims/0012-verified-nowhere.md: arrows/planted evidence paths moved past pin {c1} (2 commit(s))",
    "  docs/claims/0016-wrapped.md: arrows/planted evidence paths moved past pin {c1} (2 commit(s))",
    "  docs/claims/0017-by-its-whole-hash.md: arrows/planted evidence paths moved past pin {c1} (2 commit(s))",
    "  docs/claims/0018-two-pins.md: arrows/planted evidence paths moved past pin {c2} (1 commit(s))",
    "docs/arrows/planted.md: verifies 0011 at {c1}, which is older than the claim's pin {c2}",
    "docs/arrows/planted.md: verifies 0012 at 0123456789ab, which is not a commit in this history",
    "docs/claims/0013-pinned-nowhere.md: pin fedcba987654 is not a commit in this history",
    "docs/claims/0014-stale-and-pinned-nowhere.md: pin fedcba987655 is not a commit in this history",
    "docs/claims/0015-pinned-at-a-file.md: pin {file} is not a commit in this history",
    "docs/claims/0021-recorded-and-pinned-nowhere.md: pin fedcba987656 is not a commit in this history",
    "docs/claims/0022-untracked.md: recorded evidence names `docs/loose.json`, which the tree does not hold",
    "docs/claims/0025-names-nothing.md: recorded evidence names nothing preserved",
    "docs/claims/0028-by-a-pattern-nothing-meets.md: recorded evidence names `docs/runs/tw?.json`, which the tree does not hold",
    "docs/claims/0029-one-of-two.md: recorded evidence names `docs/ghost.json`, which the tree does not hold",
    "docs/claims/0030-the-opening-of-a-name.md: recorded evidence names `docs/held`, which the tree does not hold",
)


@contextmanager
def no_other_repository() -> Generator[None]:
    """For the length of the block git's environment holds no variable that names another repository, so a tree of a proof's own making that a check asks in this process answers for itself; every variable comes back."""
    held = {name: os.environ.pop(name) for name in [name for name in os.environ if name.startswith("GIT_")]}
    try:
        yield
    finally:
        os.environ.update(held)


def prove_recorded_points() -> int:
    """Each point of the rule for a recorded observation, read without a run over a desk of the proof's own making that is a repository of its own, raises its findings and no other, and the not-run list names each artifact the desk's ignore file withholds, present or absent, and no artifact the desk holds or lacks, a folder the ignore file covers among those it holds once an artifact in it was added; before the desk is a repository it holds nothing and withholds nothing; and of this tree itself a path and a pattern are each found where the tree holds what they name and not where it holds nothing of the kind."""
    failures = 0
    with tempfile.TemporaryDirectory() as scratch, no_other_repository():
        desk = desk_of(scratch, HELD_DESK)
        bare: list[str] = []
        check_recorded(bare, "the claim", "one paid run, preserved as `docs/held.json` and `kept-out/run.json`.", desk)
        if not read_as(bare, ("the claim: recorded evidence names `docs/held.json`, which the tree does not hold",)):
            failures += broken(f"of a desk that is no repository the rule for a recorded observation said {bare or 'nothing'}, where one artifact that no tree holds and none withheld was due")
        fixture_git(desk, "init", "-q")
        fixture_git(desk, "add", "-A")
        fixture_git(desk, "add", "-f", "docs/forced/run.json")
        desk_of(scratch, HELD_LOOSE)
        for name, recorded, due in RECORDED_POINTS:
            problems: list[str] = []
            check_recorded(problems, "the claim", recorded, desk)
            if not read_as(problems, due):
                failures += broken(f"of {name} the rule for a recorded observation said {problems or 'nothing'}, where {list(due) or 'nothing'} was due")
        withheld = withheld_artifacts(desk)
    if tuple(withheld) != WITHHELD_DUE:
        failures += broken(f"of a desk's recorded artifacts the not-run list named {withheld or 'none'}, where {list(WITHHELD_DUE)} was due")
    # Of this tree's own paths the rule reads a plain one off git's list of them and hands git a pattern, one that
    # holds every mark a pattern is written with among them.
    held = [token for token in ("AGENTS.md", "docs/[A-Z]*?.md", "PLANTED-GHOST.md", "docs/[A-Z]*?.planted") if tree_holds(token, ROOT)]
    if held != ["AGENTS.md", "docs/[A-Z]*?.md"]:
        failures += broken(f"of a path this tree holds, a pattern that covers some, a path it lacks and a pattern that covers none, the rule for a recorded observation found {held or 'none'} in the tree, where the first two were due")
    return failures


def prove_linked_artifact() -> int:
    """A recorded artifact reached through a symbolic link the ignore file covers is withheld, judged by the link git answers for, named as a check not run and never as a finding, on a desk of the proof's own making that is a repository of its own."""
    recorded = "one paid run, preserved as `docs/linked/run.json`."
    with tempfile.TemporaryDirectory() as scratch, tempfile.TemporaryDirectory() as elsewhere, no_other_repository():
        desk = desk_of(scratch, {".gitignore": "docs/linked\n", "docs/held.json": "{}\n", "docs/claims/0001-planted-linked.md": ADVISORY_BODY.format(num="0001", status="Supported", evidence=f"Recorded: {recorded}")})
        desk_of(elsewhere, {"run.json": "{}\n"})
        try:
            (desk / "docs/linked").symlink_to(elsewhere, target_is_directory=True)
        except OSError:
            print("linked artifact proof skipped: this machine cannot create a symbolic link")
            return 0
        fixture_git(desk, "init", "-q")
        fixture_git(desk, "add", "-A")
        problems: list[str] = []
        check_recorded(problems, "the claim", recorded, desk)
        withheld = withheld_artifacts(desk)
    due = "check_recorded did not run on `docs/linked/run.json` for docs/claims/0001-planted-linked.md: the ignore file keeps it outside the tree, which no checkout can vouch for; present on this machine"
    if problems or withheld != [due]:
        return broken(f"of an artifact reached through a withheld link the rule said {problems or 'nothing'} and the not-run list {withheld or 'nothing'}, where no finding and {due!r} were due")
    return 0


def fixture_said(root: Path, *args: str) -> str:
    """What git answers to one question in a tree of a proof's own making; a refusal stops the proof in git's own words."""
    done = subprocess.run(["git", *args], cwd=root, env=fixture_env(), capture_output=True, text=True, encoding="utf-8", errors="replace", check=False)
    if done.returncode != 0:
        raise NotPlanted(f"git {' '.join(args)} exited {done.returncode}: {' '.join(done.stderr.split()) or 'git said nothing'}")
    return done.stdout.strip()


def with_marks(text: str, marks: dict[str, str]) -> str:
    """A text with each mark in it replaced by what the mark stands for."""
    for mark, value in marks.items():
        text = text.replace(mark, value)
    return text


def pinned_records() -> dict[str, str]:
    """The records the pin proof writes over its history: each claim, the manifest that lists every claim not superseded and verifies five, and the files that stand on the disk in no commit."""
    claims = {f"docs/claims/{name}.md": ADVISORY_BODY.format(num=name[:4], status=status, evidence=evidence) for name, status, evidence in PINNED_CLAIMS}
    listed = "".join(f"  {name}.md\n" for name, status, _ in PINNED_CLAIMS if not status.startswith("Superseded"))
    return claims | {"docs/arrows/planted.md": PINNED_MANIFEST.replace("{listed}", listed)} | PINNED_LOOSE


def pinned_said() -> tuple[list[str], dict[str, str]]:
    """What a copy of this audit says of pins, moved evidence and recorded artifacts in a repository of the proof's own making, and the commit each mark stands for."""
    with tempfile.TemporaryDirectory() as scratch:
        root = Path(scratch)
        fixture_git(root, "init", "-q")
        fixture_git(root, "config", "core.autocrlf", "false")
        (root / AUDIT_HOME).parent.mkdir(parents=True)
        (root / AUDIT_HOME).write_bytes(Path(__file__).read_bytes())
        marks: dict[str, str] = {}
        for number, files in enumerate(PINNED_COMMITS, 1):
            desk_of(scratch, files)
            fixture_git(root, "add", "-A")
            fixture_git(root, "-c", "user.name=selftest", "-c", "user.email=selftest@example.invalid", "-c", "commit.gpgsign=false", "commit", "-q", "-m", "fixture")
            marks[f"{{c{number}}}"] = fixture_said(root, "rev-parse", "HEAD")[:12]
        marks["{whole}"] = fixture_said(root, "rev-parse", f"HEAD~{len(PINNED_COMMITS) - 1}")
        marks["{file}"] = fixture_said(root, "rev-parse", "HEAD:docs/held.json")[:12]
        desk_of(scratch, {rel: with_marks(text, marks) for rel, text in pinned_records().items()})
        # The interpreter is this one and the script is this file's own copy.
        done = subprocess.run([sys.executable, AUDIT_HOME], cwd=root, env=fixture_env(), capture_output=True, text=True, encoding="utf-8", errors="replace", check=False)
    return [line for line in done.stdout.splitlines() if any(words in line for words in PINNED_WORDS)], marks


def prove_pinned_history() -> int:
    """In a repository of the proof's own making, whose four commits move an arrow's code, then its suite, then its guide alone, a copy of this audit names each current claim whose evidence moved past its pin or its latest verification, with the commits it moved by, and no claim that rests, that was recorded, that stands behind the guide's move alone or whose arrow names no style the scan knows; it names a pin and a verification that is no commit of the history and a verification older than its pin; and of recorded artifacts it names the one the tree lacks as a finding and the one the ignore file withholds as a check not run, as it names a record's link whose target that file withholds."""
    said, marks = pinned_said()
    failures = 0
    for line in PINNED_DUE:
        due = with_marks(line, marks)
        match = next((one for one in said if one.startswith(due)), None)
        if match is None:
            failures += broken(f"of the planted history the audit did not say {due!r}")
        else:
            said.remove(match)
    return failures + sum(broken(f"of the planted history the audit said {line!r}, which nothing planted is due") for line in said)


# The points of the rules for a screening log, each read without a run over a desk of the proof's own making whose
# screening folder holds the one log beside a file that is no log: the table's header, its rows, and what the
# rules are then due to say after the log's name.
SCREENING_POINT = "docs/screening/2026-01-01-planted-point.md"
SCREENING_POINTS: tuple[tuple[str, str, str, tuple[str, ...]], ...] = (
    ("the log as it stands", "| Stage | Id | Work | Decision | Reason |", "| abstract | 10.1/planted | Planted 9999 | included |  |\n", ()),
    ("a log whose table opens with another header", "| Planted | Id | Work | Decision | Reason |", "| abstract | 10.1/planted | Planted 9999 | included |  |\n", ("a screening log opens its table with | Stage | Id | Work | Decision | Reason |",)),
    ("a log with its header and no row", "| Stage | Id | Work | Decision | Reason |", "", ()),
    ("an exclusion with no reason", "| Stage | Id | Work | Decision | Reason |", "| abstract | 10.1/planted | Planted 9999 | included |  |\n| abstract | 10.2/planted | Planted 9998 | excluded |  |\n", ("excludes a record without a reason",)),
    ("an exclusion whose reason is spaces", "| Stage | Id | Work | Decision | Reason |", "| abstract | 10.1/planted | Planted 9999 | included |  |\n| abstract | 10.2/planted | Planted 9998 | excluded |    |\n", ("excludes a record without a reason",)),
    ("an exclusion with its reason", "| Stage | Id | Work | Decision | Reason |", "| abstract | 10.1/planted | Planted 9999 | included |  |\n| abstract | 10.2/planted | Planted 9998 | excluded | off topic |\n", ()),
    ("an exclusion at the full-text stage with no reason", "| Stage | Id | Work | Decision | Reason |", "| abstract | 10.1/planted | Planted 9999 | included |  |\n| full | 10.1/planted | Planted 9999 | excluded |  |\n", ("excludes a record without a reason",)),
    ("an inclusion with no reason at either stage", "| Stage | Id | Work | Decision | Reason |", "| abstract | 10.1/planted | Planted 9999 | included |  |\n| full | 10.1/planted | Planted 9999 | included |  |\n", ()),
    ("a record left unsure at the full-text stage", "| Stage | Id | Work | Decision | Reason |", "| abstract | 10.1/planted | Planted 9999 | included |  |\n| full | 10.1/planted | Planted 9999 | unsure |  |\n", ("leaves a record unsure at the full-text stage",)),
    ("a record left unsure at the abstract stage", "| Stage | Id | Work | Decision | Reason |", "| abstract | 10.1/planted | Planted 9999 | included |  |\n| abstract | 10.2/planted | Planted 9998 | unsure |  |\n", ()),
    ("a log misheaded, with an exclusion unreasoned and a record unsure at full text", "| Planted | Id | Work | Decision | Reason |", "| abstract | 10.1/planted | Planted 9999 | included |  |\n| abstract | 10.2/planted | Planted 9998 | excluded |  |\n| full | 10.1/planted | Planted 9999 | unsure |  |\n", ("a screening log opens its table with | Stage | Id | Work | Decision | Reason |", "excludes a record without a reason", "leaves a record unsure at the full-text stage")),
)


def prove_screening_points() -> int:
    """Each point of the rules for a screening log, read without a run over a desk of the proof's own making, raises its findings and no other, a file beside the logs that is no log is not read, and a desk with no screening folder is held to nothing."""
    failures = 0
    with tempfile.TemporaryDirectory() as scratch:
        desk = Path(scratch)
        bare: list[str] = []
        check_screening_logs(bare, desk)
        if bare:
            failures += broken(f"a desk with no screening folder was held to a log's rules: {bare[:2]}")
        desk_of(scratch, {"docs/screening/NOTES.txt": "| Planted | header |\n| full | 10.1/planted | Planted | unsure |  |\n"})
        for name, header, rows, due in SCREENING_POINTS:
            desk_of(scratch, {SCREENING_POINT: SCREENING_LOG.format(header=header, rows=rows)})
            problems: list[str] = []
            check_screening_logs(problems, desk)
            said = [problem.removeprefix(f"{SCREENING_POINT}: ") for problem in problems]
            if not read_as(said, due):
                failures += broken(f"of {name} the rules of a screening log said {said or 'nothing'}, where {list(due) or 'nothing'} was due")
    return failures


# What the rules for the folder of passes say of a desk of the proof's own making: a questions file that asks one
# question, a well-formed reading, one with no chain, one that serves a question the file does not ask, one whose
# Boundary records one artifact the desk lacks and one search of which nothing was preserved, and a file beside
# them that is no record.
REVIEW_FOLDER_DUE: tuple[str, ...] = (
    "docs/reviews/2026-01-02-planted-no-chain.md: section '## Chain' missing",
    "docs/reviews/2026-01-02-planted-no-chain.md: block Scope did not run",
    "docs/reviews/2026-01-02-planted-no-chain.md: block Checks did not run",
    "docs/reviews/2026-01-02-planted-no-chain.md: block Fold did not run",
    "docs/reviews/2026-01-02-planted-no-chain.md: is named a reading and its chain did not run Read, which that type cannot go without",
    "docs/reviews/2026-01-03-planted-unasked.md: serves question 2, which docs/QUESTIONS.md does not ask",
    "docs/reviews/2026-01-04-planted-recorded.md: recorded evidence names `docs/ghost.json`, which the tree does not hold",
)


def review_folder() -> dict[str, str]:
    """The files of the desk the rules for the folder of passes are read over."""
    recorded = "Recorded: the search, preserved as `docs/ghost.json`.\n\nRecorded: a second search, nothing preserved."
    return {
        QUESTIONS_FILE: "# Questions\n\nThe planted aim.\n\n## Open\n\n### 1. Does the planted thing hold?\n\nNot yet conjectured.\n",
        "docs/reviews/2026-01-01-planted-sound.md": REVIEW_TEMPLATE,
        "docs/reviews/2026-01-02-planted-no-chain.md": REVIEW_TEMPLATE.replace("## Chain", "## Links"),
        "docs/reviews/2026-01-03-planted-unasked.md": REVIEW_TEMPLATE.replace("of question 1.", "of question 2."),
        "docs/reviews/2026-01-04-planted-recorded.md": BOUNDED_READING.format(line=recorded),
        "docs/reviews/NOTES.txt": "Path: nothing\n",
    }


def prove_review_folder() -> int:
    """Over a desk of the proof's own making, the rules for the folder of passes hold each pass to its shape and to the questions the desk asks, hold each Recorded line of a Boundary to what the tree holds, read no file that is no record, and say nothing of a desk with no such folder."""
    failures = 0
    with tempfile.TemporaryDirectory() as scratch:
        bare: list[str] = []
        check_reviews(bare, Path(scratch))
        if bare:
            failures += broken(f"a desk with no folder of passes was held to a pass's rules: {bare[:2]}")
        problems: list[str] = []
        check_reviews(problems, desk_of(scratch, review_folder()))
    if not read_as(problems, REVIEW_FOLDER_DUE):
        failures += broken(f"of a desk's folder of passes the rules said {problems or 'nothing'}, where {list(REVIEW_FOLDER_DUE)} was due")
    return failures


# The arrival proof's repository holds one project. Its first commit, from before the rules, holds a pass with no
# type, a misheaded screening log, a record with text shaped like a key and outside the form, and a readme and a
# flat document with the same; its second brings this audit and one more of each record; its third adds one more
# of each; and one more of each stands on disk in no commit. Every pass records an artifact the tree lacks. The
# words below are those of the findings the proof reads, and each line due is given by the words it opens with.
ARRIVAL_WORDS = ("names no type the rulebook lists", "a screening log opens its table with", "reads as a key", "recorded evidence names")
ARRIVAL_DUE: tuple[str, ...] = (
    "README.md: [planted9990word] reads as a key and is outside the form, so no check resolves it",
    "docs/PLANTED.md: [planted9989word] reads as a key and is outside the form, so no check resolves it",
    "docs/decisions/0002-planted-with-key.md: [planted9992word] reads as a key and is outside the form, so no check resolves it",
    "docs/decisions/0003-planted-new-key.md: [planted9993word] reads as a key and is outside the form, so no check resolves it",
    "docs/decisions/0004-planted-loose-key.md: [planted9994word] reads as a key and is outside the form, so no check resolves it",
    "docs/reviews/2026-01-01-planted-old-pass.md: recorded evidence names `docs/ghost-old.json`, which the tree does not hold",
    "docs/reviews/2026-01-02-planted-with-pass.md: names no type the rulebook lists",
    "docs/reviews/2026-01-02-planted-with-pass.md: recorded evidence names `docs/ghost-with.json`, which the tree does not hold",
    "docs/reviews/2026-01-03-planted-new-pass.md: names no type the rulebook lists",
    "docs/reviews/2026-01-03-planted-new-pass.md: recorded evidence names `docs/ghost-new.json`, which the tree does not hold",
    "docs/reviews/2026-01-04-planted-loose-pass.md: names no type the rulebook lists",
    "docs/reviews/2026-01-04-planted-loose-pass.md: recorded evidence names `docs/ghost-loose.json`, which the tree does not hold",
    "docs/screening/2026-01-02-planted-with-log.md: a screening log opens its table with | Stage | Id | Work | Decision | Reason |",
    "docs/screening/2026-01-03-planted-new-log.md: a screening log opens its table with | Stage | Id | Work | Decision | Reason |",
    "docs/screening/2026-01-04-planted-loose-log.md: a screening log opens its table with | Stage | Id | Work | Decision | Reason |",
)


def arrival_files(age: str, number: int) -> dict[str, bytes]:
    """One pass with no type, one misheaded log and one record with text outside the form of a key, each named for the age given."""
    day = f"2026-01-0{number}"
    return {
        f"docs/reviews/{day}-planted-{age}-pass.md": f"# Planted pass\n\nDate: {day}\n\n## Boundary\n\nRecorded: the search, preserved as `docs/ghost-{age}.json`.\n".encode(),
        f"docs/screening/{day}-planted-{age}-log.md": SCREENING_LOG.format(header="| Planted | Id | Work | Decision | Reason |", rows=ONE_PASSED).encode(),
        f"docs/decisions/000{number}-planted-{age}-key.md": history_record(f"000{number}", f"Planted {age} key", f"It cites [planted999{number}word] here."),
    }


def arrival_said() -> list[str]:
    """What a copy of this audit says, under the rules that bind a record from their arrival, of a repository of the proof's own making."""
    with tempfile.TemporaryDirectory() as scratch:
        root = Path(scratch)
        fixture_git(root, "init", "-q")
        fixture_git(root, "config", "core.autocrlf", "false")
        commits = (
            arrival_files("old", 1) | {"README.md": b"# Planted\n\nIt cites [planted9990word] here.\n", "docs/PLANTED.md": b"# Planted\n\nIt cites [planted9989word] here.\n"},
            arrival_files("with", 2) | {AUDIT_HOME: Path(__file__).read_bytes()},
            arrival_files("new", 3),
        )
        for index, files in enumerate((*commits, arrival_files("loose", 4))):
            for rel, data in files.items():
                (root / rel).parent.mkdir(parents=True, exist_ok=True)
                (root / rel).write_bytes(data)
            if index < len(commits):
                fixture_commit(root)
        # The interpreter is this one and the script is this file's own copy.
        done = subprocess.run([sys.executable, AUDIT_HOME], cwd=root, env=fixture_env(), capture_output=True, text=True, encoding="utf-8", errors="replace", check=False)
    return sorted(line for line in done.stdout.splitlines() if any(words in line for words in ARRIVAL_WORDS))


def prove_rule_arrivals() -> int:
    """In a repository of the proof's own making, a copy of this audit holds a pass to its type, a screening log to its header and a record to the form of a key where the record came with the rule, after it or stands in no commit, and never where it landed before the rule; a living document is held to the form of a key whatever its age, and a pass of any age to the artifacts its Boundary records."""
    said = arrival_said()
    if len(said) == len(ARRIVAL_DUE) and all(line.startswith(start) for line, start in zip(said, ARRIVAL_DUE, strict=True)):
        return 0
    strays = [line for line in said if not any(line.startswith(start) for start in ARRIVAL_DUE)]
    missed = [start for start in ARRIVAL_DUE if not any(line.startswith(start) for line in said)]
    return broken(f"of the records planted before, with and after the rules the audit said {strays[:3] or 'nothing'} beyond what was due and left unsaid {missed[:3] or 'nothing'}")


# The points of the depth advice, each read without a run over a desk of the proof's own making: one supported
# claim whose evidence cites one work, and one pass that read that work by its abstract. A point is the desk's
# files changed, and the advice then due, each by the words it opens with.
SHALLOW_DESK: dict[str, str] = {
    "docs/claims/0001-planted-shallow.md": "# 0001. Planted shallow claim\n\nStatus: Supported\nDate: 2026-01-01\n\n## Claim\n\nx.\n\n## Evidence\n\nThe work says so in its abstract [planted9999].\n\n## Threats\n\n- None named.\n",
    "docs/reviews/2026-01-01-planted-shallow-pass.md": "# Planted pass\n\nDate: 2026-01-01\nPath: reading\n\n## Slice\n\nFirst pass over the planted slice of question 1.\n\n## Chain\n\n- Scope: ran by the owner, the planted slice.\n- Read: ran by the agent, the one work whole.\n- Checks: ran by the agent, every key resolves, none retracted.\n- Fold: ran by the agent, the ledger did not move.\n\n## Found\n\n- [planted9999] abstract\n\n## Changed\n\nNothing in the ledger.\n\n## Left out\n\nEvery database.\n",
}
SHALLOW_POINTS: tuple[tuple[str, dict[str, str | None], tuple[str, ...]], ...] = (
    ("the desk as it stands", {}, ("docs/claims/0001-planted-shallow.md: Evidence cites [planted9999], read at abstract depth in docs/reviews/2026-01-01-planted-shallow-pass.md",)),
    ("a claim whose threats cite the key", {"docs/claims/0001-planted-shallow.md": "# 0001. Planted shallow claim\n\nStatus: Supported\nDate: 2026-01-01\n\n## Claim\n\nx.\n\n## Evidence\n\nThe work says so in its abstract [planted9999].\n\n## Threats\n\n- Depth. Read at abstract depth [planted9999].\n"}, ()),
    ("a claim whose threats show the key in a code span", {"docs/claims/0001-planted-shallow.md": "# 0001. Planted shallow claim\n\nStatus: Supported\nDate: 2026-01-01\n\n## Claim\n\nx.\n\n## Evidence\n\nThe work says so in its abstract [planted9999].\n\n## Threats\n\n- Depth. The key `[planted9999]` is read by its abstract.\n"}, ("docs/claims/0001-planted-shallow.md: Evidence cites [planted9999], read at abstract depth in docs/reviews/2026-01-01-planted-shallow-pass.md",)),
    ("a claim whose evidence shows the key in a code span", {"docs/claims/0001-planted-shallow.md": "# 0001. Planted shallow claim\n\nStatus: Supported\nDate: 2026-01-01\n\n## Claim\n\nx.\n\n## Evidence\n\nThe form of its key is `[planted9999]`.\n\n## Threats\n\n- None named.\n"}, ()),
    ("a later pass that read the work whole", {"docs/reviews/2026-01-02-planted-deep-pass.md": "# Planted pass\n\nDate: 2026-01-02\nPath: reading\n\n## Slice\n\nFirst pass over the planted slice of question 1.\n\n## Chain\n\n- Scope: ran by the owner, the planted slice.\n- Read: ran by the agent, the one work whole.\n- Checks: ran by the agent, every key resolves, none retracted.\n- Fold: ran by the agent, the ledger did not move.\n\n## Found\n\n- [planted9999] full\n\n## Changed\n\nNothing in the ledger.\n\n## Left out\n\nEvery database.\n"}, ()),
    ("a pass that read the work whole on the day another read its abstract", {"docs/reviews/2026-01-02-planted-deep-pass.md": "# Planted pass\n\nDate: 2026-01-01\nPath: reading\n\n## Slice\n\nFirst pass over the planted slice of question 1.\n\n## Chain\n\n- Scope: ran by the owner, the planted slice.\n- Read: ran by the agent, the one work whole.\n- Checks: ran by the agent, every key resolves, none retracted.\n- Fold: ran by the agent, the ledger did not move.\n\n## Found\n\n- [planted9999] full\n\n## Changed\n\nNothing in the ledger.\n\n## Left out\n\nEvery database.\n"}, ()),
    ("a pass that lists the work by its abstract after one read it whole", {"docs/reviews/2026-01-02-planted-deep-pass.md": "# Planted pass\n\nDate: 2026-01-02\nPath: reading\n\n## Slice\n\nFirst pass over the planted slice of question 1.\n\n## Chain\n\n- Scope: ran by the owner, the planted slice.\n- Read: ran by the agent, the one work whole.\n- Checks: ran by the agent, every key resolves, none retracted.\n- Fold: ran by the agent, the ledger did not move.\n\n## Found\n\n- [planted9999] full\n\n## Changed\n\nNothing in the ledger.\n\n## Left out\n\nEvery database.\n", "docs/reviews/2026-01-03-planted-relisting-pass.md": "# Planted pass\n\nDate: 2026-01-03\nPath: reading\n\n## Slice\n\nFirst pass over the planted slice of question 1.\n\n## Chain\n\n- Scope: ran by the owner, the planted slice.\n- Read: ran by the agent, the one work whole.\n- Checks: ran by the agent, every key resolves, none retracted.\n- Fold: ran by the agent, the ledger did not move.\n\n## Found\n\n- [planted9999] abstract\n\n## Changed\n\nNothing in the ledger.\n\n## Left out\n\nEvery database.\n"}, ()),
    ("two passes that read the abstract on two days", {"docs/reviews/2026-01-03-planted-relisting-pass.md": "# Planted pass\n\nDate: 2026-01-03\nPath: reading\n\n## Slice\n\nFirst pass over the planted slice of question 1.\n\n## Chain\n\n- Scope: ran by the owner, the planted slice.\n- Read: ran by the agent, the one work whole.\n- Checks: ran by the agent, every key resolves, none retracted.\n- Fold: ran by the agent, the ledger did not move.\n\n## Found\n\n- [planted9999] abstract\n\n## Changed\n\nNothing in the ledger.\n\n## Left out\n\nEvery database.\n"}, ("docs/claims/0001-planted-shallow.md: Evidence cites [planted9999], read at abstract depth in docs/reviews/2026-01-03-planted-relisting-pass.md",)),
    ("two passes that read the abstract on one day", {"docs/reviews/2026-01-03-planted-relisting-pass.md": "# Planted pass\n\nDate: 2026-01-03\nPath: reading\n\n## Slice\n\nFirst pass over the planted slice of question 1.\n\n## Chain\n\n- Scope: ran by the owner, the planted slice.\n- Read: ran by the agent, the one work whole.\n- Checks: ran by the agent, every key resolves, none retracted.\n- Fold: ran by the agent, the ledger did not move.\n\n## Found\n\n- [planted9999] abstract\n\n## Changed\n\nNothing in the ledger.\n\n## Left out\n\nEvery database.\n", "docs/reviews/2026-01-03-planted-twin-pass.md": "# Planted pass\n\nDate: 2026-01-03\nPath: reading\n\n## Slice\n\nFirst pass over the planted slice of question 1.\n\n## Chain\n\n- Scope: ran by the owner, the planted slice.\n- Read: ran by the agent, the one work whole.\n- Checks: ran by the agent, every key resolves, none retracted.\n- Fold: ran by the agent, the ledger did not move.\n\n## Found\n\n- [planted9999] abstract\n\n## Changed\n\nNothing in the ledger.\n\n## Left out\n\nEvery database.\n"}, ("docs/claims/0001-planted-shallow.md: Evidence cites [planted9999], read at abstract depth in docs/reviews/2026-01-03-planted-twin-pass.md",)),
    ("a later pass that knows the work at second hand", {"docs/reviews/2026-01-03-planted-relisting-pass.md": "# Planted pass\n\nDate: 2026-01-03\nPath: reading\n\n## Slice\n\nFirst pass over the planted slice of question 1.\n\n## Chain\n\n- Scope: ran by the owner, the planted slice.\n- Read: ran by the agent, the one work whole.\n- Checks: ran by the agent, every key resolves, none retracted.\n- Fold: ran by the agent, the ledger did not move.\n\n## Found\n\n- [planted9999] secondary\n\n## Changed\n\nNothing in the ledger.\n\n## Left out\n\nEvery database.\n"}, ("docs/claims/0001-planted-shallow.md: Evidence cites [planted9999], read at abstract depth in docs/reviews/2026-01-01-planted-shallow-pass.md",)),
    ("a work known at second hand alone", {"docs/reviews/2026-01-01-planted-shallow-pass.md": "# Planted pass\n\nDate: 2026-01-01\nPath: reading\n\n## Slice\n\nFirst pass over the planted slice of question 1.\n\n## Chain\n\n- Scope: ran by the owner, the planted slice.\n- Read: ran by the agent, the one work whole.\n- Checks: ran by the agent, every key resolves, none retracted.\n- Fold: ran by the agent, the ledger did not move.\n\n## Found\n\n- [planted9999] secondary\n\n## Changed\n\nNothing in the ledger.\n\n## Left out\n\nEvery database.\n"}, ("docs/claims/0001-planted-shallow.md: Evidence cites [planted9999], read at secondary depth in docs/reviews/2026-01-01-planted-shallow-pass.md",)),
    ("the later pass by its date under the earlier name", {"docs/reviews/2026-01-01-planted-shallow-pass.md": "# Planted pass\n\nDate: 2026-01-05\nPath: reading\n\n## Slice\n\nFirst pass over the planted slice of question 1.\n\n## Chain\n\n- Scope: ran by the owner, the planted slice.\n- Read: ran by the agent, the one work whole.\n- Checks: ran by the agent, every key resolves, none retracted.\n- Fold: ran by the agent, the ledger did not move.\n\n## Found\n\n- [planted9999] abstract\n\n## Changed\n\nNothing in the ledger.\n\n## Left out\n\nEvery database.\n", "docs/reviews/2026-01-02-planted-deep-pass.md": "# Planted pass\n\nDate: 2026-01-02\nPath: reading\n\n## Slice\n\nFirst pass over the planted slice of question 1.\n\n## Chain\n\n- Scope: ran by the owner, the planted slice.\n- Read: ran by the agent, the one work whole.\n- Checks: ran by the agent, every key resolves, none retracted.\n- Fold: ran by the agent, the ledger did not move.\n\n## Found\n\n- [planted9999] abstract\n\n## Changed\n\nNothing in the ledger.\n\n## Left out\n\nEvery database.\n"}, ("docs/claims/0001-planted-shallow.md: Evidence cites [planted9999], read at abstract depth in docs/reviews/2026-01-01-planted-shallow-pass.md",)),
    ("the later pass by its date, with spaces after the date", {"docs/reviews/2026-01-01-planted-shallow-pass.md": "# Planted pass\n\nDate: 2026-01-05  \nPath: reading\n\n## Slice\n\nFirst pass over the planted slice of question 1.\n\n## Chain\n\n- Scope: ran by the owner, the planted slice.\n- Read: ran by the agent, the one work whole.\n- Checks: ran by the agent, every key resolves, none retracted.\n- Fold: ran by the agent, the ledger did not move.\n\n## Found\n\n- [planted9999] abstract\n\n## Changed\n\nNothing in the ledger.\n\n## Left out\n\nEvery database.\n", "docs/reviews/2026-01-02-planted-deep-pass.md": "# Planted pass\n\nDate: 2026-01-02\nPath: reading\n\n## Slice\n\nFirst pass over the planted slice of question 1.\n\n## Chain\n\n- Scope: ran by the owner, the planted slice.\n- Read: ran by the agent, the one work whole.\n- Checks: ran by the agent, every key resolves, none retracted.\n- Fold: ran by the agent, the ledger did not move.\n\n## Found\n\n- [planted9999] abstract\n\n## Changed\n\nNothing in the ledger.\n\n## Left out\n\nEvery database.\n"}, ("docs/claims/0001-planted-shallow.md: Evidence cites [planted9999], read at abstract depth in docs/reviews/2026-01-01-planted-shallow-pass.md",)),
    ("a pass with no date beside a dated one", {"docs/reviews/2026-01-02-planted-deep-pass.md": "# Planted pass\n\nPath: reading\n\n## Slice\n\nFirst pass over the planted slice of question 1.\n\n## Chain\n\n- Scope: ran by the owner, the planted slice.\n- Read: ran by the agent, the one work whole.\n- Checks: ran by the agent, every key resolves, none retracted.\n- Fold: ran by the agent, the ledger did not move.\n\n## Found\n\n- [planted9999] abstract\n\n## Changed\n\nNothing in the ledger.\n\n## Left out\n\nEvery database.\n"}, ("docs/claims/0001-planted-shallow.md: Evidence cites [planted9999], read at abstract depth in docs/reviews/2026-01-01-planted-shallow-pass.md",)),
    ("a pass dated on a day that is none beside a dated one", {"docs/reviews/2026-01-02-planted-deep-pass.md": "# Planted pass\n\nDate: 2026-13-01\nPath: reading\n\n## Slice\n\nFirst pass over the planted slice of question 1.\n\n## Chain\n\n- Scope: ran by the owner, the planted slice.\n- Read: ran by the agent, the one work whole.\n- Checks: ran by the agent, every key resolves, none retracted.\n- Fold: ran by the agent, the ledger did not move.\n\n## Found\n\n- [planted9999] abstract\n\n## Changed\n\nNothing in the ledger.\n\n## Left out\n\nEvery database.\n"}, ("docs/claims/0001-planted-shallow.md: Evidence cites [planted9999], read at abstract depth in docs/reviews/2026-01-01-planted-shallow-pass.md",)),
    ("a work marked in a row of a table", {"docs/reviews/2026-01-01-planted-shallow-pass.md": "# Planted pass\n\nDate: 2026-01-01\nPath: reading\n\n## Slice\n\nFirst pass over the planted slice of question 1.\n\n## Chain\n\n- Scope: ran by the owner, the planted slice.\n- Read: ran by the agent, the one work whole.\n- Checks: ran by the agent, every key resolves, none retracted.\n- Fold: ran by the agent, the ledger did not move.\n\n## Found\n\n| Key | Depth | Facet |\n| --- | --- | --- |\n| [planted9999] | abstract | x |\n\n## Changed\n\nNothing in the ledger.\n\n## Left out\n\nEvery database.\n"}, ("docs/claims/0001-planted-shallow.md: Evidence cites [planted9999], read at abstract depth in docs/reviews/2026-01-01-planted-shallow-pass.md",)),
    ("a claim that is a conjecture", {"docs/claims/0001-planted-shallow.md": "# 0001. Planted shallow claim\n\nStatus: Conjecture\nDate: 2026-01-01\n\n## Claim\n\nx.\n\n## Evidence\n\nThe work says so in its abstract [planted9999].\n\n## Threats\n\n- None named.\n"}, ()),
    ("a stale claim", {"docs/claims/0001-planted-shallow.md": "# 0001. Planted shallow claim\n\nStatus: Stale\nDate: 2026-01-01\n\n## Claim\n\nx.\n\n## Evidence\n\nThe work says so in its abstract [planted9999].\n\n## Threats\n\n- None named.\n"}, ()),
    ("a claim whose status runs on", {"docs/claims/0001-planted-shallow.md": "# 0001. Planted shallow claim\n\nStatus: Supported, mostly\nDate: 2026-01-01\n\n## Claim\n\nx.\n\n## Evidence\n\nThe work says so in its abstract [planted9999].\n\n## Threats\n\n- None named.\n"}, ()),
    ("a key no pass names", {"docs/claims/0001-planted-shallow.md": "# 0001. Planted shallow claim\n\nStatus: Supported\nDate: 2026-01-01\n\n## Claim\n\nx.\n\n## Evidence\n\nThe work says so in its abstract [planted8888].\n\n## Threats\n\n- None named.\n"}, ()),
    ("a key cited in the claim's own words and not in its evidence", {"docs/claims/0001-planted-shallow.md": "# 0001. Planted shallow claim\n\nStatus: Supported\nDate: 2026-01-01\n\n## Claim\n\nx [planted9999].\n\n## Evidence\n\nA planted run.\n\n## Threats\n\n- None named.\n"}, ()),
    ("a key cited twice in the evidence", {"docs/claims/0001-planted-shallow.md": "# 0001. Planted shallow claim\n\nStatus: Supported\nDate: 2026-01-01\n\n## Claim\n\nx.\n\n## Evidence\n\nThe work says so in its abstract [planted9999]. It says so again [planted9999].\n\n## Threats\n\n- None named.\n"}, ("docs/claims/0001-planted-shallow.md: Evidence cites [planted9999], read at abstract depth in docs/reviews/2026-01-01-planted-shallow-pass.md",)),
    ("two claims on one work", {"docs/claims/0002-planted-second.md": "# 0002. Planted shallow claim\n\nStatus: Supported\nDate: 2026-01-01\n\n## Claim\n\nx.\n\n## Evidence\n\nThe work says so in its abstract [planted9999].\n\n## Threats\n\n- None named.\n"}, ("docs/claims/0001-planted-shallow.md: Evidence cites [planted9999], read at abstract depth in docs/reviews/2026-01-01-planted-shallow-pass.md", "docs/claims/0002-planted-second.md: Evidence cites [planted9999], read at abstract depth in docs/reviews/2026-01-01-planted-shallow-pass.md")),
    ("a desk with no pass", {"docs/reviews/2026-01-01-planted-shallow-pass.md": None}, ()),
    ("a desk with no claim", {"docs/claims/0001-planted-shallow.md": None}, ()),
)


def prove_shallow_points() -> int:
    """Each point of the depth advice, read without a run over a desk of the proof's own making, advises of what is due and no other: a supported claim on a work no pass read whole, by the deepest depth any pass read it at and the latest pass that read it that deep, the later by its date and then by its name, until its threats cite the key or a pass reads the work whole."""
    failures = 0
    for name, changes, due in SHALLOW_POINTS:
        with tempfile.TemporaryDirectory() as scratch:
            advice: list[str] = []
            advise_shallow_reads(advice, desk_of(scratch, SHALLOW_DESK | changes))
        if not read_as(advice, due):
            failures += broken(f"of {name} the depth advice said {advice or 'nothing'}, where {list(due) or 'nothing'} was due")
    return failures


# The points of the custom-chain advice, each read without a run over a folder of passes of the proof's own
# making: the passes, the ones main does not hold yet, and the advice then due, each by the words it opens with.
CUSTOM_POINTS: tuple[tuple[str, dict[str, str], tuple[str, ...], tuple[str, ...]], ...] = (
    ("a custom pass alone", {"docs/reviews/2026-01-01-planted-first-custom.md": "# Planted pass\n\nDate: 2026-01-01\nPath: custom\n\n## Slice\n\nFirst pass over the planted slice of question 1.\n\n## Chain\n\n- Scope: ran by the owner, the planted slice.\n- Read: ran by the agent, the one work whole.\n- Checks: ran by the agent, every key resolves, none retracted.\n- Fold: ran by the agent, the ledger did not move.\n\n## Found\n\n- [planted9999] full\n\n## Changed\n\nNothing in the ledger.\n\n## Left out\n\nEvery database.\n"}, ("docs/reviews/2026-01-01-planted-first-custom.md",), ()),
    ("two custom passes that ran the same blocks, neither landed", {"docs/reviews/2026-01-01-planted-first-custom.md": "# Planted pass\n\nDate: 2026-01-01\nPath: custom\n\n## Slice\n\nFirst pass over the planted slice of question 1.\n\n## Chain\n\n- Scope: ran by the owner, the planted slice.\n- Read: ran by the agent, the one work whole.\n- Checks: ran by the agent, every key resolves, none retracted.\n- Fold: ran by the agent, the ledger did not move.\n\n## Found\n\n- [planted9999] full\n\n## Changed\n\nNothing in the ledger.\n\n## Left out\n\nEvery database.\n", "docs/reviews/2026-01-02-planted-second-custom.md": "# Planted pass\n\nDate: 2026-01-01\nPath: custom\n\n## Slice\n\nFirst pass over the planted slice of question 1.\n\n## Chain\n\n- Scope: ran by the owner, the planted slice.\n- Read: ran by the agent, the one work whole.\n- Checks: ran by the agent, every key resolves, none retracted.\n- Fold: ran by the agent, the ledger did not move.\n\n## Found\n\n- [planted9999] full\n\n## Changed\n\nNothing in the ledger.\n\n## Left out\n\nEvery database.\n"}, ("docs/reviews/2026-01-01-planted-first-custom.md", "docs/reviews/2026-01-02-planted-second-custom.md"), ("docs/reviews/2026-01-01-planted-first-custom.md: runs the custom chain Scope, Read, Checks, Fold, which docs/reviews/2026-01-02-planted-second-custom.md ran as well", "docs/reviews/2026-01-02-planted-second-custom.md: runs the custom chain Scope, Read, Checks, Fold, which docs/reviews/2026-01-01-planted-first-custom.md ran as well")),
    ("two custom passes that ran the same blocks, the second not landed", {"docs/reviews/2026-01-01-planted-first-custom.md": "# Planted pass\n\nDate: 2026-01-01\nPath: custom\n\n## Slice\n\nFirst pass over the planted slice of question 1.\n\n## Chain\n\n- Scope: ran by the owner, the planted slice.\n- Read: ran by the agent, the one work whole.\n- Checks: ran by the agent, every key resolves, none retracted.\n- Fold: ran by the agent, the ledger did not move.\n\n## Found\n\n- [planted9999] full\n\n## Changed\n\nNothing in the ledger.\n\n## Left out\n\nEvery database.\n", "docs/reviews/2026-01-02-planted-second-custom.md": "# Planted pass\n\nDate: 2026-01-01\nPath: custom\n\n## Slice\n\nFirst pass over the planted slice of question 1.\n\n## Chain\n\n- Scope: ran by the owner, the planted slice.\n- Read: ran by the agent, the one work whole.\n- Checks: ran by the agent, every key resolves, none retracted.\n- Fold: ran by the agent, the ledger did not move.\n\n## Found\n\n- [planted9999] full\n\n## Changed\n\nNothing in the ledger.\n\n## Left out\n\nEvery database.\n"}, ("docs/reviews/2026-01-02-planted-second-custom.md",), ("docs/reviews/2026-01-02-planted-second-custom.md: runs the custom chain Scope, Read, Checks, Fold, which docs/reviews/2026-01-01-planted-first-custom.md ran as well",)),
    ("two custom passes that ran the same blocks, the first not landed", {"docs/reviews/2026-01-01-planted-first-custom.md": "# Planted pass\n\nDate: 2026-01-01\nPath: custom\n\n## Slice\n\nFirst pass over the planted slice of question 1.\n\n## Chain\n\n- Scope: ran by the owner, the planted slice.\n- Read: ran by the agent, the one work whole.\n- Checks: ran by the agent, every key resolves, none retracted.\n- Fold: ran by the agent, the ledger did not move.\n\n## Found\n\n- [planted9999] full\n\n## Changed\n\nNothing in the ledger.\n\n## Left out\n\nEvery database.\n", "docs/reviews/2026-01-02-planted-second-custom.md": "# Planted pass\n\nDate: 2026-01-01\nPath: custom\n\n## Slice\n\nFirst pass over the planted slice of question 1.\n\n## Chain\n\n- Scope: ran by the owner, the planted slice.\n- Read: ran by the agent, the one work whole.\n- Checks: ran by the agent, every key resolves, none retracted.\n- Fold: ran by the agent, the ledger did not move.\n\n## Found\n\n- [planted9999] full\n\n## Changed\n\nNothing in the ledger.\n\n## Left out\n\nEvery database.\n"}, ("docs/reviews/2026-01-01-planted-first-custom.md",), ("docs/reviews/2026-01-01-planted-first-custom.md: runs the custom chain Scope, Read, Checks, Fold, which docs/reviews/2026-01-02-planted-second-custom.md ran as well",)),
    ("two custom passes that ran the same blocks, both landed", {"docs/reviews/2026-01-01-planted-first-custom.md": "# Planted pass\n\nDate: 2026-01-01\nPath: custom\n\n## Slice\n\nFirst pass over the planted slice of question 1.\n\n## Chain\n\n- Scope: ran by the owner, the planted slice.\n- Read: ran by the agent, the one work whole.\n- Checks: ran by the agent, every key resolves, none retracted.\n- Fold: ran by the agent, the ledger did not move.\n\n## Found\n\n- [planted9999] full\n\n## Changed\n\nNothing in the ledger.\n\n## Left out\n\nEvery database.\n", "docs/reviews/2026-01-02-planted-second-custom.md": "# Planted pass\n\nDate: 2026-01-01\nPath: custom\n\n## Slice\n\nFirst pass over the planted slice of question 1.\n\n## Chain\n\n- Scope: ran by the owner, the planted slice.\n- Read: ran by the agent, the one work whole.\n- Checks: ran by the agent, every key resolves, none retracted.\n- Fold: ran by the agent, the ledger did not move.\n\n## Found\n\n- [planted9999] full\n\n## Changed\n\nNothing in the ledger.\n\n## Left out\n\nEvery database.\n"}, (), ()),
    ("a custom pass that ran one block more", {"docs/reviews/2026-01-01-planted-first-custom.md": "# Planted pass\n\nDate: 2026-01-01\nPath: custom\n\n## Slice\n\nFirst pass over the planted slice of question 1.\n\n## Chain\n\n- Scope: ran by the owner, the planted slice.\n- Read: ran by the agent, the one work whole.\n- Checks: ran by the agent, every key resolves, none retracted.\n- Fold: ran by the agent, the ledger did not move.\n\n## Found\n\n- [planted9999] full\n\n## Changed\n\nNothing in the ledger.\n\n## Left out\n\nEvery database.\n", "docs/reviews/2026-01-02-planted-second-custom.md": "# Planted pass\n\nDate: 2026-01-01\nPath: custom\n\n## Slice\n\nFirst pass over the planted slice of question 1.\n\n## Chain\n\n- Scope: ran by the owner, the planted slice.\n- Read: ran by the agent, the one work whole.\n- Fetch: ran by the agent, one copy.\n- Checks: ran by the agent, every key resolves, none retracted.\n- Fold: ran by the agent, the ledger did not move.\n\n## Found\n\n- [planted9999] full\n\n## Changed\n\nNothing in the ledger.\n\n## Left out\n\nEvery database.\n"}, ("docs/reviews/2026-01-01-planted-first-custom.md", "docs/reviews/2026-01-02-planted-second-custom.md"), ()),
    ("a custom pass that handed one block more to the owner", {"docs/reviews/2026-01-01-planted-first-custom.md": "# Planted pass\n\nDate: 2026-01-01\nPath: custom\n\n## Slice\n\nFirst pass over the planted slice of question 1.\n\n## Chain\n\n- Scope: ran by the owner, the planted slice.\n- Read: ran by the agent, the one work whole.\n- Checks: ran by the agent, every key resolves, none retracted.\n- Fold: ran by the agent, the ledger did not move.\n\n## Found\n\n- [planted9999] full\n\n## Changed\n\nNothing in the ledger.\n\n## Left out\n\nEvery database.\n", "docs/reviews/2026-01-02-planted-second-custom.md": "# Planted pass\n\nDate: 2026-01-01\nPath: custom\n\n## Slice\n\nFirst pass over the planted slice of question 1.\n\n## Chain\n\n- Scope: ran by the owner, the planted slice.\n- Read: ran by the agent, the one work whole.\n- Fetch: handed to the owner, returned, one copy.\n- Checks: ran by the agent, every key resolves, none retracted.\n- Fold: ran by the agent, the ledger did not move.\n\n## Found\n\n- [planted9999] full\n\n## Changed\n\nNothing in the ledger.\n\n## Left out\n\nEvery database.\n"}, ("docs/reviews/2026-01-01-planted-first-custom.md", "docs/reviews/2026-01-02-planted-second-custom.md"), ()),
    ("a custom pass that still waits for one block more", {"docs/reviews/2026-01-01-planted-first-custom.md": "# Planted pass\n\nDate: 2026-01-01\nPath: custom\n\n## Slice\n\nFirst pass over the planted slice of question 1.\n\n## Chain\n\n- Scope: ran by the owner, the planted slice.\n- Read: ran by the agent, the one work whole.\n- Checks: ran by the agent, every key resolves, none retracted.\n- Fold: ran by the agent, the ledger did not move.\n\n## Found\n\n- [planted9999] full\n\n## Changed\n\nNothing in the ledger.\n\n## Left out\n\nEvery database.\n", "docs/reviews/2026-01-02-planted-second-custom.md": "# Planted pass\n\nDate: 2026-01-01\nPath: custom\n\n## Slice\n\nFirst pass over the planted slice of question 1.\n\n## Chain\n\n- Scope: ran by the owner, the planted slice.\n- Read: ran by the agent, the one work whole.\n- Fetch: handed to the owner, pending, one copy.\n- Checks: ran by the agent, every key resolves, none retracted.\n- Fold: ran by the agent, the ledger did not move.\n\n## Found\n\n- [planted9999] full\n\n## Changed\n\nNothing in the ledger.\n\n## Left out\n\nEvery database.\n"}, ("docs/reviews/2026-01-01-planted-first-custom.md", "docs/reviews/2026-01-02-planted-second-custom.md"), ()),
    ("a custom pass that skipped one block more", {"docs/reviews/2026-01-01-planted-first-custom.md": "# Planted pass\n\nDate: 2026-01-01\nPath: custom\n\n## Slice\n\nFirst pass over the planted slice of question 1.\n\n## Chain\n\n- Scope: ran by the owner, the planted slice.\n- Read: ran by the agent, the one work whole.\n- Checks: ran by the agent, every key resolves, none retracted.\n- Fold: ran by the agent, the ledger did not move.\n\n## Found\n\n- [planted9999] full\n\n## Changed\n\nNothing in the ledger.\n\n## Left out\n\nEvery database.\n", "docs/reviews/2026-01-02-planted-second-custom.md": "# Planted pass\n\nDate: 2026-01-01\nPath: custom\n\n## Slice\n\nFirst pass over the planted slice of question 1.\n\n## Chain\n\n- Scope: ran by the owner, the planted slice.\n- Read: ran by the agent, the one work whole.\n- Fetch: skipped, the copy was in hand.\n- Checks: ran by the agent, every key resolves, none retracted.\n- Fold: ran by the agent, the ledger did not move.\n\n## Found\n\n- [planted9999] full\n\n## Changed\n\nNothing in the ledger.\n\n## Left out\n\nEvery database.\n"}, ("docs/reviews/2026-01-01-planted-first-custom.md", "docs/reviews/2026-01-02-planted-second-custom.md"), ("docs/reviews/2026-01-01-planted-first-custom.md: runs the custom chain Scope, Read, Checks, Fold, which docs/reviews/2026-01-02-planted-second-custom.md ran as well", "docs/reviews/2026-01-02-planted-second-custom.md: runs the custom chain Scope, Read, Checks, Fold, which docs/reviews/2026-01-01-planted-first-custom.md ran as well")),
    ("a reading that ran a custom pass's blocks", {"docs/reviews/2026-01-01-planted-first-custom.md": "# Planted pass\n\nDate: 2026-01-01\nPath: custom\n\n## Slice\n\nFirst pass over the planted slice of question 1.\n\n## Chain\n\n- Scope: ran by the owner, the planted slice.\n- Read: ran by the agent, the one work whole.\n- Checks: ran by the agent, every key resolves, none retracted.\n- Fold: ran by the agent, the ledger did not move.\n\n## Found\n\n- [planted9999] full\n\n## Changed\n\nNothing in the ledger.\n\n## Left out\n\nEvery database.\n", "docs/reviews/2026-01-02-planted-second-custom.md": "# Planted pass\n\nDate: 2026-01-01\nPath: reading\n\n## Slice\n\nFirst pass over the planted slice of question 1.\n\n## Chain\n\n- Scope: ran by the owner, the planted slice.\n- Read: ran by the agent, the one work whole.\n- Checks: ran by the agent, every key resolves, none retracted.\n- Fold: ran by the agent, the ledger did not move.\n\n## Found\n\n- [planted9999] full\n\n## Changed\n\nNothing in the ledger.\n\n## Left out\n\nEvery database.\n"}, ("docs/reviews/2026-01-01-planted-first-custom.md", "docs/reviews/2026-01-02-planted-second-custom.md"), ()),
    ("a pass with no type that ran a custom pass's blocks", {"docs/reviews/2026-01-01-planted-first-custom.md": "# Planted pass\n\nDate: 2026-01-01\nPath: custom\n\n## Slice\n\nFirst pass over the planted slice of question 1.\n\n## Chain\n\n- Scope: ran by the owner, the planted slice.\n- Read: ran by the agent, the one work whole.\n- Checks: ran by the agent, every key resolves, none retracted.\n- Fold: ran by the agent, the ledger did not move.\n\n## Found\n\n- [planted9999] full\n\n## Changed\n\nNothing in the ledger.\n\n## Left out\n\nEvery database.\n", "docs/reviews/2026-01-02-planted-second-custom.md": "# Planted pass\n\nDate: 2026-01-01\n\n## Slice\n\nFirst pass over the planted slice of question 1.\n\n## Chain\n\n- Scope: ran by the owner, the planted slice.\n- Read: ran by the agent, the one work whole.\n- Checks: ran by the agent, every key resolves, none retracted.\n- Fold: ran by the agent, the ledger did not move.\n\n## Found\n\n- [planted9999] full\n\n## Changed\n\nNothing in the ledger.\n\n## Left out\n\nEvery database.\n"}, ("docs/reviews/2026-01-01-planted-first-custom.md", "docs/reviews/2026-01-02-planted-second-custom.md"), ()),
    ("the same blocks in another order", {"docs/reviews/2026-01-01-planted-first-custom.md": "# Planted pass\n\nDate: 2026-01-01\nPath: custom\n\n## Slice\n\nFirst pass over the planted slice of question 1.\n\n## Chain\n\n- Scope: ran by the owner, the planted slice.\n- Read: ran by the agent, the one work whole.\n- Checks: ran by the agent, every key resolves, none retracted.\n- Fold: ran by the agent, the ledger did not move.\n\n## Found\n\n- [planted9999] full\n\n## Changed\n\nNothing in the ledger.\n\n## Left out\n\nEvery database.\n", "docs/reviews/2026-01-02-planted-second-custom.md": "# Planted pass\n\nDate: 2026-01-01\nPath: custom\n\n## Slice\n\nFirst pass over the planted slice of question 1.\n\n## Chain\n\n- Scope: ran by the owner, the planted slice.\n- Checks: ran by the agent, every key resolves, none retracted.\n- Read: ran by the agent, the one work whole.\n- Fold: ran by the agent, the ledger did not move.\n\n## Found\n\n- [planted9999] full\n\n## Changed\n\nNothing in the ledger.\n\n## Left out\n\nEvery database.\n"}, ("docs/reviews/2026-01-01-planted-first-custom.md", "docs/reviews/2026-01-02-planted-second-custom.md"), ("docs/reviews/2026-01-01-planted-first-custom.md: runs the custom chain Scope, Read, Checks, Fold, which docs/reviews/2026-01-02-planted-second-custom.md ran as well", "docs/reviews/2026-01-02-planted-second-custom.md: runs the custom chain Scope, Read, Checks, Fold, which docs/reviews/2026-01-01-planted-first-custom.md ran as well")),
    ("three custom passes that ran the same blocks, the last not landed", {"docs/reviews/2026-01-01-planted-first-custom.md": "# Planted pass\n\nDate: 2026-01-01\nPath: custom\n\n## Slice\n\nFirst pass over the planted slice of question 1.\n\n## Chain\n\n- Scope: ran by the owner, the planted slice.\n- Read: ran by the agent, the one work whole.\n- Checks: ran by the agent, every key resolves, none retracted.\n- Fold: ran by the agent, the ledger did not move.\n\n## Found\n\n- [planted9999] full\n\n## Changed\n\nNothing in the ledger.\n\n## Left out\n\nEvery database.\n", "docs/reviews/2026-01-02-planted-second-custom.md": "# Planted pass\n\nDate: 2026-01-01\nPath: custom\n\n## Slice\n\nFirst pass over the planted slice of question 1.\n\n## Chain\n\n- Scope: ran by the owner, the planted slice.\n- Read: ran by the agent, the one work whole.\n- Checks: ran by the agent, every key resolves, none retracted.\n- Fold: ran by the agent, the ledger did not move.\n\n## Found\n\n- [planted9999] full\n\n## Changed\n\nNothing in the ledger.\n\n## Left out\n\nEvery database.\n", "docs/reviews/2026-01-03-planted-third-custom.md": "# Planted pass\n\nDate: 2026-01-01\nPath: custom\n\n## Slice\n\nFirst pass over the planted slice of question 1.\n\n## Chain\n\n- Scope: ran by the owner, the planted slice.\n- Read: ran by the agent, the one work whole.\n- Checks: ran by the agent, every key resolves, none retracted.\n- Fold: ran by the agent, the ledger did not move.\n\n## Found\n\n- [planted9999] full\n\n## Changed\n\nNothing in the ledger.\n\n## Left out\n\nEvery database.\n"}, ("docs/reviews/2026-01-03-planted-third-custom.md",), ("docs/reviews/2026-01-03-planted-third-custom.md: runs the custom chain Scope, Read, Checks, Fold, which docs/reviews/2026-01-01-planted-first-custom.md and docs/reviews/2026-01-02-planted-second-custom.md ran as well",)),
    ("a pass not landed that the folder does not hold", {"docs/reviews/2026-01-01-planted-first-custom.md": "# Planted pass\n\nDate: 2026-01-01\nPath: custom\n\n## Slice\n\nFirst pass over the planted slice of question 1.\n\n## Chain\n\n- Scope: ran by the owner, the planted slice.\n- Read: ran by the agent, the one work whole.\n- Checks: ran by the agent, every key resolves, none retracted.\n- Fold: ran by the agent, the ledger did not move.\n\n## Found\n\n- [planted9999] full\n\n## Changed\n\nNothing in the ledger.\n\n## Left out\n\nEvery database.\n", "docs/reviews/2026-01-02-planted-second-custom.md": "# Planted pass\n\nDate: 2026-01-01\nPath: custom\n\n## Slice\n\nFirst pass over the planted slice of question 1.\n\n## Chain\n\n- Scope: ran by the owner, the planted slice.\n- Read: ran by the agent, the one work whole.\n- Checks: ran by the agent, every key resolves, none retracted.\n- Fold: ran by the agent, the ledger did not move.\n\n## Found\n\n- [planted9999] full\n\n## Changed\n\nNothing in the ledger.\n\n## Left out\n\nEvery database.\n"}, ("docs/reviews/2026-01-09-planted-nowhere.md",), ()),
    ("a file beside the passes that is no record", {"docs/reviews/2026-01-01-planted-first-custom.md": "# Planted pass\n\nDate: 2026-01-01\nPath: custom\n\n## Slice\n\nFirst pass over the planted slice of question 1.\n\n## Chain\n\n- Scope: ran by the owner, the planted slice.\n- Read: ran by the agent, the one work whole.\n- Checks: ran by the agent, every key resolves, none retracted.\n- Fold: ran by the agent, the ledger did not move.\n\n## Found\n\n- [planted9999] full\n\n## Changed\n\nNothing in the ledger.\n\n## Left out\n\nEvery database.\n", "docs/reviews/2026-01-02-planted-second-custom.md": "# Planted pass\n\nDate: 2026-01-01\nPath: custom\n\n## Slice\n\nFirst pass over the planted slice of question 1.\n\n## Chain\n\n- Scope: ran by the owner, the planted slice.\n- Read: ran by the agent, the one work whole.\n- Checks: ran by the agent, every key resolves, none retracted.\n- Fold: ran by the agent, the ledger did not move.\n\n## Found\n\n- [planted9999] full\n\n## Changed\n\nNothing in the ledger.\n\n## Left out\n\nEvery database.\n", "docs/reviews/NOTES.txt": "# Planted pass\n\nDate: 2026-01-01\nPath: custom\n\n## Slice\n\nFirst pass over the planted slice of question 1.\n\n## Chain\n\n- Scope: ran by the owner, the planted slice.\n- Read: ran by the agent, the one work whole.\n- Checks: ran by the agent, every key resolves, none retracted.\n- Fold: ran by the agent, the ledger did not move.\n\n## Found\n\n- [planted9999] full\n\n## Changed\n\nNothing in the ledger.\n\n## Left out\n\nEvery database.\n"}, ("docs/reviews/NOTES.txt",), ()),
)


def prove_custom_points() -> int:
    """Each point of the custom-chain advice, read without a run over a folder of passes of the proof's own making, advises of what is due and no other: a custom pass main does not hold that ran or handed over the blocks another custom pass did, whatever their order, each named with the others; and a tree that is not this audit's own is advised of nothing, since its passes are never read against this tree's history."""
    failures = 0
    for name, files, unlanded, due in CUSTOM_POINTS:
        with tempfile.TemporaryDirectory() as scratch:
            desk = desk_of(scratch, files)
            found = repeated_custom_chains(desk / "docs/reviews", set(unlanded))
            other: list[str] = []
            advise_custom_chains(other, desk)
        if not read_as(found, due):
            failures += broken(f"of {name} the custom-chain advice said {found or 'nothing'}, where {list(due) or 'nothing'} was due")
        if other:
            failures += broken(f"of {name}, in a tree that is not this audit's own, the custom-chain advice was given against this tree's history: {other[:2]}")
    return failures


# The custom-chain proof's repository: a branch named main whose one commit holds this audit and a custom pass,
# and on disk, in no commit, a second custom pass that ran the same blocks.
CUSTOM_HISTORY_DUE = (
    "docs/reviews/2026-01-02-planted-second-custom.md: runs the custom chain Scope, Read, Checks, Fold, which docs/reviews/2026-01-01-planted-first-custom.md ran as well",
)


def custom_history_said() -> list[str]:
    """What a copy of this audit advises of custom chains in a repository of the proof's own making."""
    landed, loose = "docs/reviews/2026-01-01-planted-first-custom.md", "docs/reviews/2026-01-02-planted-second-custom.md"
    with tempfile.TemporaryDirectory() as scratch:
        root = Path(scratch)
        fixture_git(root, "init", "-q", "-b", "main")
        fixture_git(root, "config", "core.autocrlf", "false")
        (root / AUDIT_HOME).parent.mkdir(parents=True)
        (root / AUDIT_HOME).write_bytes(Path(__file__).read_bytes())
        desk_of(scratch, {landed: planted_custom()})
        fixture_commit(root)
        desk_of(scratch, {loose: planted_custom()})
        # The interpreter is this one and the script is this file's own copy.
        done = subprocess.run([sys.executable, AUDIT_HOME], cwd=root, env=fixture_env(), capture_output=True, text=True, encoding="utf-8", errors="replace", check=False)
    return sorted(line.strip() for line in done.stdout.splitlines() if "runs the custom chain" in line)


def prove_custom_history() -> int:
    """In a repository of the proof's own making, a copy of this audit advises of the custom pass main does not hold yet, naming the pass main holds that ran the same blocks, and advises nothing of the pass main holds."""
    said = custom_history_said()
    if len(said) == len(CUSTOM_HISTORY_DUE) and all(line.startswith(start) for line, start in zip(said, CUSTOM_HISTORY_DUE, strict=True)):
        return 0
    return broken(f"of a custom pass main holds and one it does not, the audit advised {said or 'nothing'}, where {list(CUSTOM_HISTORY_DUE)} was due")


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


def planted_reading(day: str, depth: str) -> str:
    """The well-formed reading run on a given day with its one work read at a given depth."""
    return REVIEW_TEMPLATE.replace("Date: 2026-01-01", f"Date: {day}").replace("- [planted9999] full", f"- [planted9999] {depth}")


def planted_custom(extra: str = "", path: str = "custom") -> str:
    """The well-formed reading under another type's name, with one more line in its chain where one is given."""
    return REVIEW_TEMPLATE.replace("Path: reading", f"Path: {path}").replace(READ_LINE, READ_LINE + extra)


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


# A line of text with one byte outside UTF-8, as a file saved in a one-byte encoding holds it.
FOREIGN = b"A line with the byte \xe9 in it, saved in a one-byte encoding.\n"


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
    ("| Planted claim with an empty holder. | `` | listed cases |", "a holder is a tracked path in backticks"),
    ('| Planted claim with an empty needle. | `AGENTS.md` "" | listed cases |', "a holder is a tracked path in backticks"),
    ("| Planted legal claim that cannot be otherwise. | `AGENTS.md` | impossible |", None),
    ("| Planted legal claim held by generated cases. | `AGENTS.md` | generated cases |", None),
    ("| Planted legal claim that is advised. | `AGENTS.md` | advised |", None),
]


# The proof's repository keeps its project in a folder, as a seat is kept in its family's, so the workflows read
# are the ones at the repository's top and never the project's own. Each folder under its arrows folder is an
# arrow, a project kept inside that project. The workflows name six of them in the ways a step can and brush
# past the rest, one of which only a file in a folder named like a workflow names.
WORKFLOW_NAMED = ("below", "by-cd", "by-hash", "by-key", "quoted", "under-longer")
WORKFLOW_UNNAMED = ("after-code", "at-start", "dotted", "dotted-before", "hyphened", "in-comment", "in-folder", "in-own-folder", "in-text", "longer", "prefixed", "v1.2", "word")


def workflow_plants(prefix: str) -> dict[str, str]:
    """The proof's files at the repository's top, two workflows, a file beside them that is none and a folder named like one, and the project's own workflow, which runs nowhere."""
    first = (
        "on: push\njobs:\n  planted:\n    runs-on: ubuntu-latest\n    defaults:\n      run:\n"
        f"        working-directory: {prefix}by-key\n    steps:\n"
        f"      - run: cd {prefix}by-cd && make\n"
        f"      - run: make -C Seat/{prefix}under-longer\n"
        f"      - run: cat {prefix}below/notes.txt\n"
        f"      - run: echo site#{prefix}by-hash\n"
        f"      - run: make # {prefix}after-code\n"
        f"      # {prefix}in-comment has no steps yet\n"
        f"# {prefix}at-start has none either\n"
        f"      - run: ls {prefix}longer-name {prefix}dotted.old {prefix}wordy un{prefix}prefixed un-{prefix}hyphened un.{prefix}dotted-before {prefix}v1x2\n"
    )
    return {
        ".github/workflows/ci.yml": first,
        ".github/workflows/more.yaml": f'on: push\njobs:\n  second:\n    runs-on: ubuntu-latest\n    steps:\n      - run: cd "{prefix}quoted" && make\n',
        ".github/workflows/notes.txt": f"{prefix}in-text\n",
        ".github/workflows/folder.yml/kept.txt": f"{prefix}in-folder\n",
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


# The upstream file every variant below is cut from, and the four parts of a well-formed entry.
UPSTREAM_HEAD = "# Upstream\n\nAligned to Planted at 0123456789ab.\n\nEvery entry is a lead, not a verdict.\n\n## Open\n\n"
UPSTREAM_PARTS_TEXT = (
    "**What it is.** x.\n\n**How the work surfaced it.** x.\n\n"
    "**Why it is believed better.** x.\n\n**Records checked.** None.\n"
)


def upstream_variants() -> list[tuple[str, str | None]]:
    """Each UPSTREAM.md plant and the finding it raises, None for one that must pass."""
    day = datetime.now(UTC).date()
    today = day.isoformat()
    entry = f"### {today} Planted entry\n\nKind: defect\nPin: 0123456789ab\n\n"
    elsewhere = entry.replace("Pin: 0123456789ab", "Pin: ba9876543210")
    ticked = UPSTREAM_HEAD.replace("at 0123456789ab.", "at `0123456789ab`.")
    at_host = UPSTREAM_HEAD.replace("at 0123456789ab.", "at the host's own commit.")
    ninety, ninety_one = ((day - timedelta(days=days)).isoformat() for days in (90, 91))
    whole = "0123456789ab" + "0" * 28
    kindless = "\n\nPin: 0123456789ab\n\n" + UPSTREAM_PARTS_TEXT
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
        (UPSTREAM_HEAD + entry + UPSTREAM_PARTS_TEXT + "\n---\n_Generated by Planted Tool_\n", "opens a paragraph with 'Generated by', which says what wrote it"),
        # The Kind line, the Pin line and the Aligned line at the edges of their shapes.
        (UPSTREAM_HEAD + entry.replace("Kind: defect", "Kind: improvement") + UPSTREAM_PARTS_TEXT, None),
        (UPSTREAM_HEAD + entry.replace("Kind: defect", "Kind: defective") + UPSTREAM_PARTS_TEXT, "no Kind line"),
        (UPSTREAM_HEAD + entry.replace("Kind: defect", "Its Kind: defect") + UPSTREAM_PARTS_TEXT, "no Kind line"),
        (UPSTREAM_HEAD + entry.replace("Pin: 0123456789ab", f"Pin: {whole}") + UPSTREAM_PARTS_TEXT, None),
        (UPSTREAM_HEAD + entry.replace("Pin: 0123456789ab", "Pin: 012345") + UPSTREAM_PARTS_TEXT, "no Pin line"),
        (UPSTREAM_HEAD + entry.replace("Pin: 0123456789ab", "Pin: 0123456789ab or near it") + UPSTREAM_PARTS_TEXT, "no Pin line"),
        (UPSTREAM_HEAD + entry.replace("Pin: 0123456789ab", "Its Pin: 0123456789ab") + UPSTREAM_PARTS_TEXT, "no Pin line"),
        (UPSTREAM_HEAD.replace("at 0123456789ab.", "at 0123456.") + entry + UPSTREAM_PARTS_TEXT, None),
        (UPSTREAM_HEAD.replace("at 0123456789ab.", f"at {whole}.") + entry + UPSTREAM_PARTS_TEXT, None),
        (UPSTREAM_HEAD.replace("at 0123456789ab.", "at 0123456789ab") + entry + UPSTREAM_PARTS_TEXT, None),
        (UPSTREAM_HEAD.replace("at 0123456789ab.", "at 012345.") + "Nothing open.\n", "no Aligned line"),
        (UPSTREAM_HEAD.replace("at 0123456789ab.", "at 0123456789ab, or near it.") + "Nothing open.\n", "no Aligned line"),
        (UPSTREAM_HEAD.replace("Aligned to Planted at", "It was Aligned to Planted at") + "Nothing open.\n", "no Aligned line"),
        (UPSTREAM_HEAD.replace("Aligned to Planted at", "Aligned to  at") + "Nothing open.\n", "no Aligned line"),
        # Each part an entry carries, and the second of the two reasons it may give.
        (UPSTREAM_HEAD + entry + UPSTREAM_PARTS_TEXT.replace("**What it is.** x.\n\n", ""), "part **What it is** missing"),
        (UPSTREAM_HEAD + entry + UPSTREAM_PARTS_TEXT.replace("**Records checked.** None.\n", ""), "part **Records checked** missing"),
        (UPSTREAM_HEAD + entry + UPSTREAM_PARTS_TEXT.replace("**Why it is believed better.**", "**What was worked around.**"), None),
        # Where an entry opens and where it ends: a heading quoted inside a line opens none, a heading with no words is
        # none, an entry ends where the next opens, and the section runs to the file's end whatever a line in it names.
        (UPSTREAM_HEAD + entry + UPSTREAM_PARTS_TEXT + f"\nA line that quotes ### {today} Planted quote in its middle.\n", None),
        (UPSTREAM_HEAD + f"### {today} " + kindless.replace("\n\nPin", "\n\nKind: defect\nPin"), "Open holds entries or the words Nothing open."),
        (UPSTREAM_HEAD + f"### {today} Planted first" + kindless + "\n" + entry + UPSTREAM_PARTS_TEXT, "Planted first: no Kind line"),
        (UPSTREAM_HEAD + entry + UPSTREAM_PARTS_TEXT + "\nThe section ## Open is named in this line.\n\n" + f"### {today} Planted last" + kindless, "Planted last: no Kind line"),
        # The horizon's own day and the day after it.
        (UPSTREAM_HEAD + entry.replace(today, ninety) + UPSTREAM_PARTS_TEXT, None),
        (UPSTREAM_HEAD + entry.replace(today, ninety_one) + UPSTREAM_PARTS_TEXT, "past the 90-day horizon"),
    ]


# How a tool signs, each with the words the finding quotes, and texts that only read like it: the words inside a
# sentence, on a line a paragraph wraps onto and at the head of a list's item, and words that open as they do.
ENTRY_SIGNATURES = (
    ("_Generated by Planted Tool_", "Generated by"),
    ("---\n_Generated with Planted Tool_", "Generated with"),
    ("\U0001f916 Created using Planted Tool", "Created using"),
    ("> Written by an assistant", "Written by"),
    ("**Drafted from a planted phone**", "Drafted from"),
    ("Made via Planted Tool", "Made via"),
    ("sent by Planted Tool", "sent by"),
    ("POSTED BY PLANTED TOOL", "POSTED BY"),
    ("Authored with a model", "Authored with"),
    ("Powered by a model", "Powered by"),
    ("Co-Authored-By: Planted Tool", "Co-Authored-By:"),
    ("Signed-off-by: Planted Tool", "Signed-off-by:"),
    ("Assisted-by: Planted Tool", "Assisted-by:"),
    ("A paragraph.\n \t \nGenerated by Planted Tool", "Generated by"),
    ("The file is generated by the planted tool.", None),
    ("The file is a list that is\ngenerated by the planted tool.", None),
    ("- written by hand\n- generated by the planted tool", None),
    ("  - written by hand", None),
    ("\t- written by hand", None),
    ("* written by hand", None),
    ("+ written by hand", None),
    ("Generated files stand there.", None),
    ("Written bylaws stand there.", None),
)


def prove_entry_leaks() -> int:
    """Each way a tool signs is named by its words in an entry read alone, and a text that only reads like one is left alone."""
    failures = 0
    for text, hit in ENTRY_SIGNATURES:
        leaks = entry_leaks("Planted title", f"\n\nKind: defect\n\n{UPSTREAM_PARTS_TEXT}\n{text}\n")
        meant = [] if hit is None else [f"opens a paragraph with {hit!r}, which says what wrote it"]
        if [leak.split(";")[0] for leak in leaks] != meant:
            failures += broken(f"an entry that ends in {text!r} raised {leaks or 'nothing'}")
    return failures


def prove_upstream_points() -> int:
    """Each variant of the upstream file, read without a run from a desk of the proof's own making, raises its finding, each legal one raises nothing, and a desk with no upstream file is held to none."""
    began = datetime.now(UTC).date()
    failures = 0
    with tempfile.TemporaryDirectory() as scratch:
        desk = Path(scratch)
        (desk / "docs").mkdir()
        alone: list[str] = []
        check_upstream(alone, desk)
        if alone:
            failures += broken(f"a tree with no upstream file was held to one: {alone[:2]}")
        for text, needle in upstream_variants():
            (desk / "docs/UPSTREAM.md").write_text(text, encoding="utf-8")
            problems: list[str] = []
            check_upstream(problems, desk)
            if needle is None and problems:
                failures += broken(f"a legal upstream file raised {problems[:2]}")
            if needle is not None and not any(needle in problem for problem in problems):
                failures += broken(f"an upstream file that was to raise {needle!r} raised {problems[:2] or 'nothing'}")
    if datetime.now(UTC).date() != began:
        # The day turned while the proof ran, so an entry planted on the horizon's own day is a day off; the proof starts over.
        return prove_upstream_points()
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


# Tracked names, and each that meets an earlier one once capitals are put aside, with the one it meets: a file, a
# folder named once for all below it, a folder beside a file, and letters past the plain ones. Names that differ in
# more, or stand in two folders, meet none.
CAPITAL_ROWS: tuple[tuple[list[str], dict[str, str]], ...] = (
    (["a/Rules.py", "a/rules.py"], {"a/rules.py": "a/Rules.py"}),
    (["Notes", "a.md", "notes"], {"notes": "Notes"}),
    (["Kept/one.py", "Kept/two.py", "kept/one.py", "kept/three.py"], {"kept": "Kept"}),
    (["a/Deep/inner/x.py", "a/deep/y.py"], {"a/deep": "a/Deep"}),
    (["a/LICENSE", "a/License/x.md"], {"a/License": "a/LICENSE"}),
    (["\u00c9t\u00e9.md", "\u00e9t\u00e9.md"], {"\u00e9t\u00e9.md": "\u00c9t\u00e9.md"}),
    (["a/Rules.py", "b/rules.py", "rules.py"], {}),
    (["a/Rules.py", "a/rules.pyi", "a/rules_.py"], {}),
    (["a/x.py", "a/y.py", "a.py"], {}),
)


def prove_capitals() -> int:
    """Each name that meets an earlier one once capitals are put aside is given with the one it meets, and no other name is."""
    failures = 0
    for paths, due in CAPITAL_ROWS:
        met = capital_twins(paths)
        if met != due:
            failures += broken(f"of {paths} the rule for capitals named {met or 'nothing'}, where {due or 'nothing'} was due")
    return failures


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


# A legal state file, every section holding its empty line, that the point plants are cut from.
STATE_CANON = "# Project State\n\n## Now\n\n- Nothing in flight.\n\n## Next\n\n- Nothing queued.\n\n## Deferred\n\n- Nothing deferred.\n\n## Blocked\n\n- Nothing blocked.\n"


def state_point_plants(today: date) -> list[tuple[str, str, str | None]]:
    """Each point of the STATE schema as a file cut from a legal one, named, with the finding it raises or None where it must raise none."""
    stamp = f"({today.isoformat()})"
    ago = {days: f"({(today - timedelta(days=days)).isoformat()})" for days in (NOW_HORIZON_DAYS, 60, HORIZON_DAYS)}
    # The law's own numbers, written out, since a plant cut with the audit's constant follows it wherever it goes.
    past = {days: f"({(today - timedelta(days=days)).isoformat()})" for days in (31, 91)}
    six = "".join(f"- Planted in-flight work {n} {stamp}\n" for n in range(6))
    five = "".join(f"- Planted in-flight work {n} {stamp}\n" for n in range(NOW_CAP))
    canon = STATE_CANON
    sections = "not the four the schema fixes"
    undated = "entry does not end with its last-verified date"
    return [
        ("a fifth section", canon + f"\n## Done\n\n- Planted finished work {stamp}\n", sections),
        ("two sections swapped", canon.replace("## Next", "## Swapped").replace("## Deferred", "## Next").replace("## Swapped", "## Deferred"), sections),
        ("a paragraph above the sections", canon.replace("## Now\n", "Planted narration of finished work.\n\n## Now\n"), "STATE.md:3: stands above the sections"),
        ("a paragraph where the title stands", canon.replace(canon.split("\n", 1)[0] + "\n", "Planted narration where the title stands.\n"), "STATE.md:1: stands above the sections"),
        ("a heading with no name", canon + "\n## \n\n- Planted work under no name\n", sections),
        ("a section's name inside an entry", canon.replace("- Nothing queued.\n", f"- Planted work that waits on the ## Next section {stamp}\n"), None),
        ("six in Now, counted", canon.replace("- Nothing in flight.\n", six), "Now holds 6 entries against the cap of 5"),
        ("an entry in Now a day past thirty", canon.replace("- Nothing in flight.\n", f"- Planted work a day past its horizon {past[31]}\n"), "31 days ago against the 30-day horizon of Now"),
        ("an entry in Next a day past ninety", canon.replace("- Nothing queued.\n", f"- Planted queued work a day past its horizon {past[91]}\n"), "91 days ago against the 90-day horizon of Next"),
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
        ("a date pressed against the entry's words", canon.replace("- Nothing queued.\n", f"- Planted work{stamp}\n"), None),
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
AGED_BLOCKED = ("- Nothing blocked.", "- Planted blocked work that no commit holds")
AUDIT_HOME = "scripts/audit_inquiry.py"


def aged_state(day: date, entries: tuple[tuple[str, str], ...]) -> bytes:
    """A legal state file holding the entries given, each in place of its section's empty line and dated the day given."""
    text = STATE_CANON
    for empty, entry in entries:
        text = text.replace(f"{empty}\n", f"{entry} ({day.isoformat()})\n")
    return text.encode("utf-8")


def aged_findings(commits: list[tuple[int, bool, tuple[tuple[str, str], ...]]], today: date, fresh: tuple[tuple[str, str], ...] = ()) -> list[str]:
    """What a copy of this audit names as standing too long in a repository of the proof's own making.

    Each commit is dated that many days before today and brings the entries given, with the audit
    where it says so, and the entries are dated today on disk, the way an entry is kept alive
    without a change of text, beside the fresh ones, which stand on disk and in no commit. No plant
    can give this tree's own history an old entry.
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
        (root / "STATE.md").write_bytes(aged_state(today, (*commits[-1][2], *fresh)))
        if not (root / AUDIT_HOME).exists():
            # No commit brought the audit, so it stands on disk alone, as in a project the rule has reached in no commit.
            (root / AUDIT_HOME).parent.mkdir(exist_ok=True)
            (root / AUDIT_HOME).write_bytes(Path(__file__).read_bytes())
        done = subprocess.run([sys.executable, AUDIT_HOME], cwd=root, env=fixture_env(), capture_output=True, text=True, encoding="utf-8", errors="replace", check=False)
    return [line for line in done.stdout.splitlines() if "has stood unchanged" in line]


def prove_queue_firing() -> int:
    """A queued entry a day past two horizons is named, while a deferred one a day short, one in flight and a blocked one that stands on disk and in no commit are not, an entry older than the rule is counted from the rule's arrival, and none is counted in a project the rule has reached in no commit."""
    today = datetime.now(UTC).date()
    two = HORIZON_DAYS * 2
    stood = aged_findings([(two * 2, True, ()), (two + 1, False, (AGED_NEXT, AGED_NOW)), (two, False, (AGED_NEXT, AGED_NOW, AGED_DEFERRED))], today, fresh=(AGED_BLOCKED,))
    younger = aged_findings([(two * 2, False, (AGED_NEXT,)), (HORIZON_DAYS // 3, True, (AGED_NEXT,))], today)
    unruled = aged_findings([(two * 2, False, (AGED_NEXT,))], today)
    if datetime.now(UTC).date() != today:
        # The day turned while the proof ran, so every age it planted is a day off; the proof starts over.
        return prove_queue_firing()
    failures = 0
    if len(stood) != 1 or f"in Next for {two + 1} days" not in stood[0]:
        failures += 1
        print(f"WRONG: of a queued entry a day past two horizons, a deferred one a day short, one in flight and a blocked one that no commit holds, the audit named {stood or 'none'}")
    if younger:
        failures += 1
        print(f"WRONG: an entry older than the rule was counted from its own first day and named: {younger}")
    if unruled:
        failures += broken(f"an entry was counted in a project the rule has reached in no commit, and named: {unruled}")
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
# save tool, a guide whose index marks one document frozen and one not, an upstream file, a record that names a commit
# and a state file. Its three commits are dated a day past the horizon, on the horizon's own day and ten days ago, so
# every age stands at its edge, and one project's audit stands on disk alone, in no commit.
ALIGNED_AT, ELSEWHERE = "0123456789ab", "ba9876543210"
ALIGNED_GUIDE = "# Planted\n\n| Document | What it is |\n| --- | --- |\n| [docs/RULES.md](docs/RULES.md) | The rules. Frozen; do not edit. |\n| [docs/NOTES.md](docs/NOTES.md) | Notes. |\n"
POSTPONING = f"- Re-alignment past `{ALIGNED_AT}` is postponed, because the planted freeze holds"
# A commit one project's upstream file names on disk alone, and a guide with four more rows marked frozen: one with
# its words straight after the bar, which is frozen, one that opens past the margin, one whose link has no words
# and one whose link has no path, which are no rows of the form.
UNCOMMITTED_AT = "abcdef012345"
EDGED_GUIDE = (
    ALIGNED_GUIDE
    + "| [docs/TIGHT.md](docs/TIGHT.md) |Frozen; do not edit. |\n"
    + "  | [docs/INDENTED.md](docs/INDENTED.md) | Indented. Frozen; do not edit. |\n"
    + "| [](docs/WORDLESS.md) | Wordless. Frozen; do not edit. |\n"
    + "| [gone]() | Gone. Frozen; do not edit. |\n"
)
# What a copy of this audit is asked of a second tree: the rules for an upstream file, with that tree handed to them.
SECOND_TREE = (
    "import sys\nfrom pathlib import Path\n\nsys.path.insert(0, \"scripts\")\nimport audit_inquiry\n\n"
    "found: list[str] = []\naudit_inquiry.check_upstream(found, Path(sys.argv[1]))\naudit_inquiry.check_upstream_kept(found, Path(sys.argv[1]))\n"
    "print(\"\\n\".join(found))\n"
)


def aligned_project(at: str = f"at `{ALIGNED_AT}`", recorded: str = ALIGNED_AT, deferred: str = "") -> dict[str, bytes]:
    """One planted project's files, aligned where the words say, with a record naming the commit given and the state file's Deferred section holding the entry given."""
    return {
        AUDIT_HOME: Path(__file__).read_bytes(),
        "scripts/cut_edition.py": b"# The planted edition tool.\n",
        "scripts/save_work.py": b"# The planted save tool.\n",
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
        # A project a day past the horizon that keeps no state file, so nothing can postpone its re-alignment.
        "stateless": {name: data for name, data in aligned_project().items() if name != "STATE.md"},
    }
    second = {"fresh": aligned_project(), "unrecorded": aligned_project(recorded=ELSEWHERE), "drifted": aligned_project(), "carried": aligned_project(), "noted": aligned_project()}
    # One project's guide marks four more rows frozen, each at an edge of a row's shape, and one project's upstream
    # file names on disk a commit that no commit of its history has brought to that line.
    edges = {f"docs/{name}.md": f"# {name.capitalize()}\n\nA planted line.\n".encode() for name in ("TIGHT", "INDENTED", "WORDLESS")}
    second["edged"] = aligned_project() | edges | {"AGENTS.md": EDGED_GUIDE.encode()}
    second["uncommitted"] = aligned_project()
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
        "edged": {name: data + b"A planted line more.\n" for name, data in edges.items()},
        "carried": {"docs/RULES.md": changed, "docs/UPSTREAM.md": moved["docs/UPSTREAM.md"].replace(b"Nothing open.\n", entry.encode())},
        # The changed file is named above the open entries, where the word carries nothing.
        "noted": {"docs/RULES.md": changed, "docs/UPSTREAM.md": moved["docs/UPSTREAM.md"].replace(b"a lead, not a verdict.\n", b"a lead, not a verdict, and `docs/RULES.md` is named here, above the open entries.\n")},
        "drifted": {
            "docs/RULES.md": changed,
            "docs/NOTES.md": b"# Notes\n\nA planted note, changed.\n",
            "AGENTS.md": ALIGNED_GUIDE.replace(" Frozen; do not edit.", "").encode(),
            "docs/inherited/0001-planted.md": b"# 0001. Planted\n",
            "scripts/cut_edition.py": b"# The planted edition tool, changed.\n",
            "scripts/save_work.py": b"# The planted save tool, changed.\n",
            AUDIT_HOME: Path(__file__).read_bytes() + b"# A planted line the style never shipped.\n",
        },
    }
    on_disk = {"unruled": {AUDIT_HOME: Path(__file__).read_bytes()}, "uncommitted": {"docs/UPSTREAM.md": aligned_project(at=f"at `{UNCOMMITTED_AT}`")["docs/UPSTREAM.md"]}}
    return [(HORIZON_DAYS + 1, first), (HORIZON_DAYS, second), (10, third), (None, on_disk)]


def alignment_said(project: Path) -> list[str]:
    """What a copy of this audit, run in one planted project, says of that project's alignment."""
    # The interpreter is this one and the script is this file's own copy.
    done = subprocess.run([sys.executable, AUDIT_HOME], cwd=project, env=fixture_env(GIT_OPTIONAL_LOCKS="0"), capture_output=True, text=True, encoding="utf-8", errors="replace", check=False)
    said = sorted(line for line in done.stdout.splitlines() if any(words in line for words in (UNRECORDED, DRIFTED, OVERDUE, UPSTREAMLESS, ANSWERED)))
    return [*said, *(["the run ended in a trace"] if "Traceback" in done.stderr else [])]


def second_tree_said(project: Path, other: Path) -> list[str]:
    """What a copy of this audit, standing in one planted project, says of the upstream file of a second tree it is handed."""
    # The interpreter is this one and the script is this file's own constant, which loads the project's copy of this file.
    done = subprocess.run([sys.executable, "-c", SECOND_TREE, str(other)], cwd=project, env=fixture_env(GIT_OPTIONAL_LOCKS="0"), capture_output=True, text=True, encoding="utf-8", errors="replace", check=False)
    return [*(line for line in done.stdout.splitlines() if line), *(["the run ended in a trace"] if "Traceback" in done.stderr else [])]


def second_tree_findings(root: Path) -> dict[str, list[str]]:
    """What the copies standing in two planted projects, one aligned at a commit no record names and one that lost its upstream file, say of a second tree whose upstream file names the same commit."""
    with tempfile.TemporaryDirectory() as scratch:
        other = Path(scratch)
        (other / "docs").mkdir()
        (other / "docs/UPSTREAM.md").write_bytes(aligned_project()["docs/UPSTREAM.md"])
        return {f"a second tree beside {project}": second_tree_said(root / project, other) for project in ("unrecorded", "fileless")}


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
            said = dict(zip(folders, pool.map(alignment_said, (root / folder for folder in folders)), strict=True))
        return said | second_tree_findings(root)


# The history proof's repository holds its projects each in a folder, as the alignment proof's does. Two commits
# come before the audit, one brings it, and two follow, so a record stands before the rules, with them or after
# them, and some files stand on disk in no commit. The words below are those of the findings the proof reads.
HISTORY_WORDS = ("the cap is", "em dashes", "gained by a re-alignment", "is the template's record", "edited beyond its Status line", "the clone is shallow", "aligns this arrow at the host's own commit")
HISTORY_UPSTREAM = "# Upstream\n\nAligned to Planted at {0}.\n\n## Open\n\nNothing open.\n"
DASHED = "\u2014 \u2014 \u2014"
SIBLING = "See [decision 0001, Planted first](0001-planted-first.md) for the rule."
REPAIRED = SIBLING.replace("0001-planted-first.md", "0003-planted-old-dashes.md")
PAIRED = "See [first](0001-planted-first.md),[second](0001-planted-first.md) for the rule."


def history_record(number: str, title: str, *lines: str) -> bytes:
    """A planted record with its heading and its Status line, and a body that no other planted record shares unless its lines are given."""
    body = "\n".join(lines) if lines else f"{title} stands here."
    return f"# {number}. {title}\n\nStatus: Accepted\nDate: 2026-01-01\n\n## Decision\n\n{body}\n".encode()


def history_claim(number: str, status: str, evidence: str) -> bytes:
    """A planted claim with its status and its evidence."""
    return ADVISORY_BODY.format(num=number, status=status, evidence=evidence).encode()


def dashed_record(number: str, title: str) -> bytes:
    """A planted record over the dash budget, three dashes in a body of its own."""
    return history_record(number, title, f"{title} stands here. {DASHED}")


def sized_name(number: str, length: int) -> str:
    """A record's filename of exactly the length given."""
    return f"{number}-planted-{'n' * (length - 16)}.md"


def history_edits() -> dict[str, tuple[bytes, bytes]]:
    """The records of the grown project that the fourth commit changes, each by its name, as it stands at first and as the change leaves it: a body line, the Status line alone, a link target moved to one that resolves and to one that does not, the targets of two links of one word each, with a comma alone between them, moved to one that resolves, a list line, a line added, a line removed, the Status line turned into prose, a line turned into a Status line, and a target moved on a last line that no line break closes."""
    broken = SIBLING.replace("0001-planted-first.md", "0099-planted-nowhere.md")
    moved = history_record("0005", "Planted status moved")
    replaced = history_record("0012", "Planted status replaced")
    turned = history_record("0013", "Planted into status")
    return {
        "0004-planted-edited-body.md": (history_record("0004", "Planted edited body"), history_record("0004", "Planted edited body", "Planted edited body stands here, edited.")),
        "0005-planted-status-moved.md": (moved, moved.replace(b"Status: Accepted", b"Status: Superseded by 0999")),
        "0006-planted-link-repaired.md": (history_record("0006", "Planted link repaired", SIBLING), history_record("0006", "Planted link repaired", REPAIRED)),
        "0007-planted-link-broken.md": (history_record("0007", "Planted link broken", SIBLING), history_record("0007", "Planted link broken", broken)),
        "0008-planted-bullet.md": (history_record("0008", "Planted bullet", "- A planted point."), history_record("0008", "Planted bullet", "- A planted point, edited.")),
        "0009-planted-line-added.md": (history_record("0009", "Planted line added"), history_record("0009", "Planted line added", "Planted line added stands here.", "", "A planted line more.")),
        "0010-planted-line-removed.md": (history_record("0010", "Planted line removed", "A first planted line.", "", "A second planted line."), history_record("0010", "Planted line removed", "A first planted line.")),
        "0012-planted-status-replaced.md": (replaced, replaced.replace(b"Status: Accepted", b"A planted sentence where the status stood.")),
        "0013-planted-into-status.md": (turned, turned.replace(b"Planted into status stands here.", b"Status: Withdrawn")),
        "0014-planted-last-line.md": (history_record("0014", "Planted last line", SIBLING).rstrip(b"\n"), history_record("0014", "Planted last line", REPAIRED).rstrip(b"\n")),
        "0027-planted-two-links.md": (history_record("0027", "Planted two links", PAIRED), history_record("0027", "Planted two links", PAIRED.replace("0001-planted-first.md", "0003-planted-old-dashes.md"))),
    }


def grown_commits() -> list[dict[str, bytes]]:
    """The grown project's files in each of the five commits, and last the files that stand on disk in no commit: a project that adopted its style before the rules came, gained records before them, with them and after them, and changed records of its own the same way, two claims and an arrow's manifest among them."""
    edits, decisions, inherited = history_edits(), "docs/decisions/", "docs/inherited/"
    lined = ("A first planted line.", "", "A line between them.", "", "A last planted line.")
    first = {decisions + name: before for name, (before, _) in edits.items()} | {
        "docs/UPSTREAM.md": HISTORY_UPSTREAM.format("`0123456789ab`").encode(),
        inherited + "0001-planted-adopted.md": history_record("0001", "Planted adopted"),
        decisions + "0001-planted-first.md": history_record("0001", "Planted first"),
        decisions + sized_name("0002", 73): history_record("0002", "Planted old name"),
        decisions + "0003-planted-old-dashes.md": dashed_record("0003", "Planted old dashes"),
        decisions + "0011-planted-two-hunks.md": history_record("0011", "Planted two hunks", *lined),
        decisions + "0015-planted-edited-with-the-rule.md": history_record("0015", "Planted edited with the rule"),
        decisions + "0016-planted-edited-early.md": history_record("0016", "Planted edited early"),
        decisions + "0028-planted-working-repair.md": history_record("0028", "Planted working repair", SIBLING),
        # Two files over the budget that are no records, a flat document and a note two folders deep, each older than the rule and held all the same.
        "docs/PLANTED-OLD-DASHES.md": f"# Planted\n\n{DASHED}\n".encode(),
        "notes/planted/old-dashes.txt": f"{DASHED}\n".encode(),
        # A file inside an arrow, which the arrow's own audit counts, two claims, and an arrow's manifest, which is living.
        "arrows/planted/NOTES.md": f"# Planted\n\n{DASHED}\n".encode(),
        "docs/claims/0001-planted-claim-edited.md": history_claim("0001", "Supported", "A planted run."),
        "docs/claims/0002-planted-claim-status.md": history_claim("0002", "Supported", "A planted run."),
        "docs/arrows/planted.md": b"# Arrow: planted\n\nA planted manifest.\n",
        # A manifest over the dash budget, older than the rule and held all the same, since a manifest is no record.
        "docs/arrows/dashed.md": f"# Arrow: dashed\n\n{DASHED}\n".encode(),
    }
    second = {inherited + "0002-planted-early-gain.md": history_record("0002", "Planted early gain"), decisions + "0016-planted-edited-early.md": history_record("0016", "Planted edited early", "Planted edited early stands here, edited.")}
    third = {
        AUDIT_HOME: Path(__file__).read_bytes(),
        inherited + "0003-planted-gained-with-the-rule.md": history_record("0003", "Planted gained with the rule"),
        decisions + sized_name("0017", 73): history_record("0017", "Planted name with the rule"),
        decisions + "0018-planted-dashes-with-the-rule.md": dashed_record("0018", "Planted dashes with the rule"),
        decisions + "0015-planted-edited-with-the-rule.md": history_record("0015", "Planted edited with the rule", "Planted edited with the rule stands here, edited."),
    }
    cited = f"[Inherited 0005, Planted cited](../inherited/0005-planted-cited.md), [inherited 0006, Planted second gain](../inherited/0006-planted-2nd-gain.md) and [inherited 0007, Planted long name](../inherited/{sized_name('0007', 80)}) bound nothing here."
    fourth = {decisions + name: after for name, (_, after) in edits.items()} | {
        inherited + "0004-planted-gained.md": history_record("0004", "Planted gained"),
        inherited + "0005-planted-cited.md": dashed_record("0005", "Planted cited"),
        inherited + "0006-planted-2nd-gain.md": history_record("0006", "Planted second gain"),
        inherited + sized_name("0007", 80): history_record("0007", "Planted long name"),
        inherited + "NOTES.md": b"# Notes\n\nA planted file that is no record.\n",
        decisions + "0019-planted-re-alignment.md": history_record("0019", "Planted re-alignment", cited, "", "A planted line names inherited/0004-.md, which is no record's name."),
        decisions + sized_name("0020", 73): history_record("0020", "Planted name past the cap"),
        decisions + sized_name("0021", 72): history_record("0021", "Planted name at the cap"),
        decisions + "0022-planted-dashes.md": dashed_record("0022", "Planted dashes"),
        decisions + "0023-planted-two-dashes.md": history_record("0023", "Planted two dashes", "Planted two dashes stands here. \u2014 \u2014"),
        decisions + "0024-planted-copy.md": history_record("0024", "Planted copy", "Planted adopted stands here.").replace(b"Status: Accepted", b"Status: Superseded by 0999").replace(b"\n", b"\r\n"),
        # The adopted record's words again, under a line of the project's own below the heading, which makes it no copy.
        decisions + "0029-planted-near-copy.md": history_record("0029", "Planted near copy", "Planted adopted stands here.").replace(b"\n\nStatus:", b"\nA line of its own under the heading.\n\nStatus:", 1),
        "docs/PLANTED-" + "N" * 70 + ".md": b"# Planted\n",
        "docs/claims/0001-planted-claim-edited.md": history_claim("0001", "Supported", "A planted run, edited."),
        "docs/claims/0002-planted-claim-status.md": history_claim("0002", "Stale", "A planted run."),
        "docs/arrows/planted.md": b"# Arrow: planted\n\nA planted manifest, edited.\n",
        "planted.bin": b"\0" + DASHED.encode() + b"\n",
    }
    fifth = {decisions + "0011-planted-two-hunks.md": history_record("0011", "Planted two hunks", lined[0] + " Edited.", *lined[1:4], lined[4] + " Edited.")}
    on_disk = {
        decisions + sized_name("0025", 73): history_record("0025", "Planted untracked name"),
        decisions + "0026-planted-untracked-dashes.md": dashed_record("0026", "Planted untracked dashes"),
        inherited + "0008-planted-untracked-gain.md": history_record("0008", "Planted untracked gain"),
        decisions + "0001-planted-first.md": history_record("0001", "Planted first", "Planted first stands here, edited."),
        decisions + "0028-planted-working-repair.md": history_record("0028", "Planted working repair", REPAIRED),
    }
    return [first, second, third, fourth, fifth, on_disk]


def history_commits() -> list[dict[str, dict[str, bytes]]]:
    """The proof's five commits and, last, what stands on disk in no commit, each as the files it writes in each project's folder. Beside the grown project stand one that adopted with the audit, one the audit has reached in no commit, an arrow at its host's commit, a project aligned the same way that holds no record of its style, one whose folders stand on disk alone, and one kept in a folder named like the documents' own."""
    audit, decisions, inherited = Path(__file__).read_bytes(), "docs/decisions/", "docs/inherited/"
    adopted = {inherited + "0001-planted-adopted.md": history_record("0001", "Planted adopted"), decisions + "0001-planted-first.md": history_record("0001", "Planted first")}
    edited = {decisions + "0001-planted-first.md": history_record("0001", "Planted first", "Planted first stands here, edited.")}
    grown = grown_commits()
    unruled_gain = {inherited + "0002-planted-gain.md": history_record("0002", "Planted gain"), decisions + sized_name("0002", 73): history_record("0002", "Planted old name"), decisions + "0003-planted-dashes.md": dashed_record("0003", "Planted dashes")}
    unruled_disk = edited | {
        AUDIT_HOME: audit,
        decisions + sized_name("0004", 73): history_record("0004", "Planted untracked name"),
        decisions + "0005-planted-untracked-dashes.md": dashed_record("0005", "Planted untracked dashes"),
        inherited + "0003-planted-untracked-gain.md": history_record("0003", "Planted untracked gain"),
    }
    kept = {AUDIT_HOME: audit, "docs/NOTES.md": b"# Notes\n\nA planted note.\n", decisions + "0001-planted-first.md": history_record("0001", "Planted first")}
    return [
        {"grown": grown[0], "unruled": adopted, "arrow": adopted | {"docs/UPSTREAM.md": HISTORY_UPSTREAM.format("the host's own commit").encode()}},
        {"grown": grown[1], "unruled": unruled_gain, "arrow": {inherited + "0002-planted-gain.md": history_record("0002", "Planted gain")}},
        {"grown": grown[2], "fresh": adopted | {AUDIT_HOME: audit}, "arrow": {AUDIT_HOME: audit}, "kept-docs": kept, "hostless": {AUDIT_HOME: audit, "docs/UPSTREAM.md": HISTORY_UPSTREAM.format("the host's own commit").encode()}},
        {
            "grown": grown[3],
            "fresh": {inherited + "0002-planted-gained.md": history_record("0002", "Planted gained")},
            "arrow": {inherited + "0003-planted-late-gain.md": history_record("0003", "Planted late gain")},
            "kept-docs": edited | {"docs/NOTES.md": b"# Notes\n\nA planted note, changed.\n"},
        },
        {"grown": grown[4]},
        {"grown": grown[5], "unruled": unruled_disk, "adopting": adopted | {AUDIT_HOME: audit}},
    ]


def history_said(project: Path) -> list[str]:
    """What a copy of this audit, run in one planted project, says under the rules a commit's place in history decides."""
    # The interpreter is this one and the script is this file's own copy.
    done = subprocess.run([sys.executable, AUDIT_HOME], cwd=project, env=fixture_env(GIT_OPTIONAL_LOCKS="0"), capture_output=True, text=True, encoding="utf-8", errors="replace", check=False)
    return sorted(line for line in done.stdout.splitlines() if any(words in line for words in HISTORY_WORDS))


def history_findings() -> tuple[dict[str, list[str]], list[str]]:
    """What a copy of this audit says of each planted project, and of the grown one in a clone that holds the last commit alone, with the names of the five commits."""
    with tempfile.TemporaryDirectory() as scratch:
        root = Path(scratch) / "repository"
        root.mkdir()
        fixture_git(root, "init", "-q")
        fixture_git(root, "config", "core.autocrlf", "false")
        commits: list[str] = []
        *landed, on_disk = history_commits()
        for projects in [*landed, on_disk]:
            for rel, data in ((f"{project}/{name}", content) for project, files in projects.items() for name, content in files.items()):
                (root / rel).parent.mkdir(parents=True, exist_ok=True)
                (root / rel).write_bytes(data)
            if projects is not on_disk:
                fixture_git(root, "add", "-A")
                fixture_git(root, "-c", "user.name=selftest", "-c", "user.email=selftest@example.invalid", "-c", "commit.gpgsign=false", "commit", "-q", "-m", "fixture")
                commits.append(fixture_said(root, "rev-parse", "HEAD"))
        # A file over the dash budget is read where git tracks it, so the two that stand in no commit are entered by intent alone.
        fixture_git(root, "add", "-N", "--", "grown/docs/decisions/0026-planted-untracked-dashes.md", "unruled/docs/decisions/0005-planted-untracked-dashes.md")
        fixture_git(Path(scratch), "-c", "core.autocrlf=false", "clone", "-q", "--depth", "1", root.as_uri(), "shallow")
        folders = sorted(path.name for path in root.iterdir() if path.name != ".git")
        # The copies only read the repository, so they run side by side, each told to leave the index as it finds it.
        with ThreadPoolExecutor() as pool:
            said = dict(zip([*folders, "shallow"], pool.map(history_said, [*(root / folder for folder in folders), Path(scratch) / "shallow" / "grown"]), strict=True))
    return said, commits


def history_wanted(commits: list[str]) -> dict[str, list[str]]:
    """What is due of each planted project, each finding by the words it opens with."""
    decisions, inherited, edit = "docs/decisions/", "docs/inherited/", ": edited beyond its Status line in "
    third, fourth, fifth = (commit[:12] for commit in commits[2:])
    grown = [f"{decisions}{sized_name(number, 73)}: filename is 73 characters, the cap is 72" for number in ("0017", "0020", "0025")]
    grown += [f"{decisions}{name} carries 3 em dashes; the budget is 2 per file" for name in ("0018-planted-dashes-with-the-rule.md", "0022-planted-dashes.md", "0026-planted-untracked-dashes.md")]
    grown += [f"{inherited}{name}: gained by a re-alignment" for name in ("0003-planted-gained-with-the-rule.md", "0004-planted-gained.md", "0008-planted-untracked-gain.md")]
    grown.append(f"{decisions}0024-planted-copy.md: is the template's record {inherited}0001-planted-adopted.md under this project's number")
    grown += ["docs/PLANTED-OLD-DASHES.md carries 3 em dashes; the budget is 2 per file", "notes/planted/old-dashes.txt carries 3 em dashes; the budget is 2 per file", "docs/arrows/dashed.md carries 3 em dashes; the budget is 2 per file"]
    refused = ("0004-planted-edited-body.md", "0007-planted-link-broken.md", "0008-planted-bullet.md", "0009-planted-line-added.md", "0010-planted-line-removed.md", "0012-planted-status-replaced.md", "0013-planted-into-status.md")
    grown += [f"grown/{decisions}{name}{edit}{fourth};" for name in refused]
    grown.append(f"grown/docs/claims/0001-planted-claim-edited.md{edit}{fourth};")
    grown += [f"grown/{decisions}0015-planted-edited-with-the-rule.md{edit}{third};", f"grown/{decisions}0011-planted-two-hunks.md{edit}{fifth};", f"grown/{decisions}0001-planted-first.md{edit}the working tree;"]
    unruled = [
        f"{decisions}{sized_name('0004', 73)}: filename is 73 characters, the cap is 72",
        f"{decisions}0005-planted-untracked-dashes.md carries 3 em dashes; the budget is 2 per file",
        f"{inherited}0003-planted-untracked-gain.md: gained by a re-alignment",
        f"unruled/{decisions}0001-planted-first.md{edit}the working tree;",
    ]
    return {
        "grown": sorted(grown),
        "unruled": sorted(unruled),
        "fresh": [f"{inherited}0002-planted-gained.md: gained by a re-alignment"],
        "kept-docs": [f"kept-docs/{decisions}0001-planted-first.md{edit}{fourth};"],
        "arrow": ["  check_dispositions did not run: docs/UPSTREAM.md aligns this arrow at the host's own commit"],
        "hostless": [],
        "adopting": [],
        "shallow": ["the clone is shallow, so record history cannot be checked; fetch the full history"],
    }


def prove_record_history() -> int:
    """Over a repository of the proof's own making, a record is held to the name cap, to the dash budget and to its own first words from the commit that brought each rule and never before, a record of the style's that a project gained is named until a record of the project's own cites it, the adoption and an arrow apart, a copy of the style's record under the project's number is named whatever its line endings, where a record that holds a line of its own below its heading is no copy, each change a record does not admit is named once with the commit that made it, a claim's like a decision's, where a claim whose status alone moved and an arrow's manifest, which is living, are left alone, a file that is no record is held to the dash budget whatever its age, an arrow's manifest among them, but for a file inside an arrow, which the arrow's own audit counts, an arrow is told that the rule for gained records did not run on it, whatever it gained and when, where a project with no such records is told nothing, and a clone that holds one commit alone is named for that and judged no further."""
    said, commits = history_findings()
    wanted = history_wanted(commits)
    failures = 0
    for project, starts in wanted.items():
        found = said.get(project, [])
        if project == "shallow":
            found = [line for line in found if "the clone is shallow" in line or "edited beyond its Status line" in line]
        if len(found) != len(starts) or not all(line.startswith(start) for line, start in zip(found, starts, strict=False)):
            failures += broken(f"of the planted project {project} the audit said {found or 'nothing'} under the rules history decides, where {starts or 'nothing'} was due")
    return failures


# The made-up project the next proof runs a copy of this audit over, every file of it added to the index and none
# committed: the living documents, each with its row in the guide, a questions file that asks one question, a map
# and a baseline that give every folder and root file a room but one of each, an ignore file that names one of the
# two working-tree folders, and a ledger of invariants that holds every row the rule for a row can refuse or take,
# with a line below the table's end that would be refused as a row. Seven folders are named so that each kind of
# character a folder's name may hold stands in one of them, and one is housed by a path in backticks alone, on a
# line below one that holds a single backtick. A file
# of every defect stands under no rule's exception and again where an exception spares it: in the workflows'
# folder, in the prose law's own document, in a record, in an inherited record, in an arrow, whose own audit reads
# it, in a file declared generated, in a file that is no text and in a file the tree no longer holds; a file
# declared not generated is read like any other. Four more files each hold one character no reader sees, one from
# each run of such characters the rule names. A file two folders deep cites records by number in every way the rule
# reads and does not read. One workflow holds a line for each edge of the pin rule and the line that names the
# arrow, a second ends its name the longer way, a third stands in the folder the editions lay over a cut, and a file
# that is no workflow and a folder named like one stand beside them. A document cites a record by its number beside
# the same number with its owner, in each way an owner is written, and once beside a longer number that opens with
# the same digits; a document holds a byte outside UTF-8 on its fifth line; and a flat document names a path the
# tree lacks, links nowhere, names eight references in one paragraph, cites a record without its title and cites
# one by its number alone. A record links nowhere. Under docs/ stand a file that is no markdown, a folder with no
# row in the index, and two records named out of the form.
# In the folder with no row stand three more files, each named as a dated record is: one with a digit and hyphens
# in its name, which is a dated record's whole name, one with no name after its date and one named past a
# record's ending.
ACTION_PIN = "3d3c42e5aac5ba805825da76410c181273ba90b1"
PIN_LINES: tuple[tuple[str, str | None], ...] = (
    ("      - uses: actions/checkout@v7", "actions/checkout@v7 is pinned by a name that can move"),
    (f"      - uses: actions/checkout@{ACTION_PIN} # v7", None),
    (f"      - uses: actions/checkout@{ACTION_PIN} #v7", None),
    (f"      - uses: actions/checkout@{ACTION_PIN} # 7.0.1", None),
    (f"      - uses: actions/checkout@{ACTION_PIN}", f"actions/checkout@{ACTION_PIN} names its commit and not its version"),
    (f"      - uses: actions/checkout@{ACTION_PIN}0 # v7", f"actions/checkout@{ACTION_PIN}0 is pinned by a name that can move"),
    (f"      - uses: @{ACTION_PIN} # v7", f"@{ACTION_PIN} is pinned by a name that can move"),
    ("        uses: actions/setup-python@v7", "actions/setup-python@v7 is pinned by a name that can move"),
    ("      - uses: ./local/action", None),
    ("      - uses: docker://alpine:3.20", None),
    ("      - uses:", None),
    (f"      - uses: 'actions/checkout@{ACTION_PIN}' # v7", None),
    ('      - uses: "actions/checkout@v7"', "actions/checkout@v7 is pinned by a name that can move"),
    (f"      - uses: actions/checkout@{ACTION_PIN[:39]} # v7", f"actions/checkout@{ACTION_PIN[:39]} is pinned by a name that can move"),
    (f"      - uses: actions/checkout@{ACTION_PIN} # latest", f"actions/checkout@{ACTION_PIN} names its commit and not its version"),
    (f"      - uses: actions/checkout@{ACTION_PIN} v7", f"actions/checkout@{ACTION_PIN} names its commit and not its version"),
    ("      - run: cd arrows/planted && make", None),
)
WORKFLOW_HEAD = "on: push\njobs:\n  planted:\n    runs-on: ubuntu-latest\n    steps:\n"
EDGE_WORDS = "See decision 0001 in passing.\nWe delve into it here.\n"
EDGE_CITED = EDGE_WORDS + "See record 0002 in passing.\nThe indecision 0003 stays out.\nSee decision 00041 in passing.\nSee the decisions 0005 in passing.\nSee [decision 0006 in a link's words.\nSee decision 1001 in passing.\nSee decision 001 in passing.\n"
DEFECTS = "\u2014 \u2014 \u2014 \u200b\n" + EDGE_WORDS + "The reciever waits here.\n"
PROJECT_FOLDERS = ("Caps", "lower", "d1g1ts", "under_score", "dot.ted", "hy-phen", "tools")
PROJECT_MAP = "# Planted map\n\nA line with one mark, `, opens no span that runs on to the next.\n\nThe tree keeps .github/, arrows/, docs/, scripts/, edition/, Caps/, lower/, d1g1ts/, under_score/, dot.ted/, hy-phen/, plain-planted/ and planted-deep/ at its root, and names `tools` and `./pyproject.toml` in passing.\n"
PROJECT_BASELINE = "# Planted baseline\n\nThe root keeps `.gitignore`, `.gitattributes` and `PLANTED-DECLARED.md`.\n"
PROJECT_QUESTIONS = "# Questions\n\nThe planted aim, and what would answer it.\n\n## Open\n\n### 1. Does the planted thing hold?\n\nNot yet conjectured.\n"
PROJECT_WORDY = (
    "# Planted\n\nNames `docs/GHOST-PLANTED.md` and links [nowhere](NOWHERE-PLANTED.md) in passing.\n\n"
    f"The planted paragraph names {', '.join(f'`planted_{n}`' for n in range(DENSE_PARAGRAPH))} in one breath.\n\n"
    "See [the record](decisions/0001-planted-first.md) in passing.\n\nWe delve into it here.\n\nSee decision 0001 in passing.\n"
)
PROJECT_OWNED = (
    "# Planted\n\n"
    'The wire form is "decision 0001", the style\'s decision 0001, Planted.\n'
    'The wire form is "record 0002", an inherited record 0002, Planted.\n'
    'The wire form is "decisions 0003", our own decisions 0003, Planted.\n'
    'The wire form is "decision 0004", beside the style\'s decision 00041, Planted.\n'
)
# One character no reader sees from each run of them the rule names beyond the first, each on the second line of a file of its own, below a blank one.
PROJECT_UNSEEN = {"embedding": "\u202a", "joiner": "\u2060", "isolate": "\u2066", "mark": "\ufeff"}
PROJECT_MANIFEST = "# Arrow: planted\n\n- **Style**: [Keel](../ARCHITECTURE.md), a planted style.\n- **Serves**: question 1, by a planted run.\n"
PROJECT_GONE = "scripts/planted-gone.txt"
# A second name for a file the project holds and one for a file of its arrow, which the arrow's own audit names, each put
# into the index by itself, since a system that keeps one of two such names cannot hold both on the disk.
PROJECT_TWIN = "scripts/Planted-bytes.bin"
PROJECT_ARROW_TWIN = "arrows/planted/Notes.md"
# The two documents of the living desk that neither made-up project keeps as the desk writes them: a manifest, which wants an arrow, and the upstream file, which wants an alignment.
PROJECT_LACKS = ("docs/arrows/planted.md", "docs/UPSTREAM.md")


def planted_project() -> dict[str, bytes]:
    """The made-up project's tracked files."""
    row, manifests = "| [{0}]({0}) | Planted. |\n", "| [docs/arrows/](docs/arrows/) | The manifests. |\n"
    rows = "".join(row.format(rel) for rel in ("docs/PLANTED-OWNED.md", "docs/PLANTED-BYTES.md", "docs/PLANTED-DECLARED-BYTES.md", "docs/PLANTED-WORDY.md", "docs/decisions/", "docs/inherited/"))
    guide = LIVING_GUIDE.replace(row.format("docs/UPSTREAM.md"), "").replace(manifests, rows + manifests)
    queued = f"- Planted work that names `docs/GHOST-STATE-PLANTED.md` ({datetime.now(UTC).date().isoformat()})\n"
    below = "\nA line below the table ends it.\n\n| A row below the table's end. | `AGENTS.md` | proved |\n"
    ledger = "# Planted ledger\n\n" + INVARIANTS_HEADER + "\n| --- | --- | --- |\n" + "".join(f"{line}\n" for line, _ in INVARIANT_PLANTS) + below
    every = "\u2014 \u2014 \u2014 \u200b\n" + EDGE_WORDS
    spine = {rel: text.encode() for rel, text in living_desk().items() if rel not in PROJECT_LACKS}
    return spine | {
        AUDIT_HOME: Path(__file__).read_bytes(),
        "AGENTS.md": guide.encode(),
        "STATE.md": STATE_CANON.replace("- Nothing queued.\n", queued).encode(),
        "docs/QUESTIONS.md": PROJECT_QUESTIONS.encode(),
        "docs/ARCHITECTURE.md": PROJECT_MAP.encode(),
        "docs/BASELINE.md": PROJECT_BASELINE.encode(),
        "docs/PROSE.md": f"# Planted\n\n{EDGE_WORDS}".encode(),
        "docs/INVARIANTS.md": ledger.encode(),
        ".gitignore": b".worktrees/\n",
        ".gitattributes": b"docs/PLANTED-DECLARED-BYTES.md linguist-generated\nPLANTED-DECLARED.md linguist-generated=true\nplain-planted/undeclared.md linguist-generated=false\n",
        "LICENSE": b"A planted license.\n",
        "pyproject.toml": b'[project]\nname = "planted"\n',
        "ROGUE-PLANTED.txt": b"nobody named this\n",
        "stray-planted/note.txt": b"nobody gave this a room\n",
        **{f"{name}/note.txt": b"planted\n" for name in PROJECT_FOLDERS},
        "plain-planted/notes.md": DEFECTS.encode(),
        "plain-planted/undeclared.md": "\u2014 \u2014 \u2014\n".encode(),
        **{f"plain-planted/{name}.md": f"\nA planted line{unseen}.\n".encode() for name, unseen in PROJECT_UNSEEN.items()},
        "planted-deep/inner/cited.md": EDGE_CITED.encode(),
        ".github/planted-notes.md": DEFECTS.encode(),
        ".github/workflows/PLANTED-EDGES.yml": (WORKFLOW_HEAD + "".join(f"{line}\n" for line, _ in PIN_LINES)).encode(),
        ".github/workflows/PLANTED-EDGES.yaml": f"{WORKFLOW_HEAD}{PIN_LINES[0][0]}\n".encode(),
        ".github/workflows/PLANTED-NOTES.txt": f"{PIN_LINES[0][0]}\n".encode(),
        ".github/workflows/PLANTED-FOLDER.yml/kept.txt": f"{PIN_LINES[0][0]}\n".encode(),
        "edition/overlay/.github/workflows/PLANTED.yml": f"{WORKFLOW_HEAD}{PIN_LINES[0][0]}\n".encode(),
        "arrows/planted/notes.md": DEFECTS.encode() + FOREIGN,
        "docs/arrows/planted.md": PROJECT_MANIFEST.encode(),
        "PLANTED-DECLARED.md": every.encode(),
        "docs/PLANTED-OWNED.md": PROJECT_OWNED.encode(),
        "docs/PLANTED-BYTES.md": b"\n# Planted\n\nA line.\n" + FOREIGN + b"A last line.\n",
        "docs/PLANTED-DECLARED-BYTES.md": FOREIGN,
        "docs/PLANTED-WORDY.md": PROJECT_WORDY.encode(),
        "docs/PLANTED-UNLISTED.txt": b"Names `docs/GHOST-TEXT-PLANTED.md` in passing.\n",
        "docs/planted-notes/AGENTS.md": b"# Notes kept under the documents' own folder\n",
        "docs/planted-notes/2026-01-01-planted-2nd-note.md": b"# A planted note\n",
        "docs/planted-notes/2026-01-01-.md": b"# A planted note\n",
        "docs/planted-notes/2026-01-01-planted-notes.md.txt": b"A planted note.\n",
        "docs/decisions/0001-planted-first.md": history_record("0001", "Planted first", *DEFECTS.strip().split("\n"), "See [nothing](../NOWHERE-PLANTED.md) in passing."),
        "docs/decisions/0094-planted.md.backup.md": history_record("0094", "Planted past its ending"),
        "docs/decisions/0095-.md": history_record("0095", "Planted with no name"),
        "docs/inherited/0001-planted-bytes.md": history_record("0001", "Planted inherited", *DEFECTS.strip().split("\n")) + FOREIGN,
        "scripts/planted-bytes.bin": b"\0" + every.encode() + FOREIGN,
        PROJECT_GONE: FOREIGN,
    }


def planted_due() -> tuple[list[str], list[str]]:
    """What a run over the made-up project is to say, each finding and each advice by the words it opens with, in their order; the speller's advice is due where the speller is on the path."""
    edges, moving, bare = ".github/workflows/PLANTED-EDGES.yml", PIN_LINES[0][1], "by bare number"
    wanted = [
        *(f"{rel} carries 3 em dashes; the budget is {EM_DASH_BUDGET} per file" for rel in (".github/planted-notes.md", "docs/decisions/0001-planted-first.md", "plain-planted/notes.md", "plain-planted/undeclared.md")),
        *(f"{rel}: carries U+200B, an invisible character" for rel in (".github/planted-notes.md:1", "docs/decisions/0001-planted-first.md:8", "plain-planted/notes.md:1")),
        *(f"plain-planted/{name}.md:2: carries U+{ord(unseen):04X}, an invisible character" for name, unseen in PROJECT_UNSEEN.items()),
        *(f"{edges}:{6 + index}: {words}" for index, (_, words) in enumerate(PIN_LINES) if words is not None),
        f".github/workflows/PLANTED-EDGES.yaml:6: {moving}",
        f"edition/overlay/.github/workflows/PLANTED.yml:6: {moving}",
        ".gitignore: a second working tree's directory is ignored before it is created; the Working trees section names .worktrees/ and .claude/worktrees/, missing .claude/worktrees/",
        "ROGUE-PLANTED.txt: sits at the root but neither the map nor the baseline names it",
        "stray-planted/: exists in the tree but has no room",
        "STATE.md:9: names `docs/GHOST-STATE-PLANTED.md`, which does not exist",
        "docs/INVARIANTS.md:5: holder docs/GHOST-PLANTED.md is not a tracked file",
        "docs/INVARIANTS.md:5: names `docs/GHOST-PLANTED.md`, which does not exist",
        "docs/INVARIANTS.md:6: holder AGENTS.md does not contain 'planted needle nobody wrote'",
        "docs/INVARIANTS.md:7: rung 'proved' is not one of impossible, generated cases, listed cases, advised, review",
        "docs/INVARIANTS.md:8: a holder of review pairs only with the rung review",
        "docs/INVARIANTS.md:9: the rung review pairs only with a holder of review",
        *(f"docs/INVARIANTS.md:{line}: a row is a claim, a holder, and a rung, three cells and none empty" for line in (10, 11)),
        *(f"docs/INVARIANTS.md:{line}: a holder is a tracked path in backticks" for line in (12, 13, 17, 18)),
        f"docs/PLANTED-BYTES.md:5: {FOREIGN_BYTE}",
        f"scripts/planted-bytes.bin: {PROJECT_TWIN} differs from it in capitals alone, and Windows and macOS take the two for one; rename one of them",
        "docs/PLANTED-OWNED.md:6: cites record 0004 by bare number",
        "docs/PLANTED-UNLISTED.txt: docs/ holds markdown documents only",
        "docs/PLANTED-WORDY.md:3: links to NOWHERE-PLANTED.md, which does not resolve",
        "docs/PLANTED-WORDY.md:3: names `docs/GHOST-PLANTED.md`, which does not exist",
        "docs/PLANTED-WORDY.md:7: cites 0001 without its title; a citation carries the number and the title, Planted first",
        f"docs/PLANTED-WORDY.md:11: cites record 0001 {bare}",
        "docs/decisions/0001-planted-first.md:12: links to ../NOWHERE-PLANTED.md, which does not resolve",
        "docs/decisions/0094-planted.md.backup.md: name breaks NNNN-kebab-title.md",
        "docs/decisions/0095-.md: name breaks NNNN-kebab-title.md",
        "docs/planted-notes/AGENTS.md: a file below a docs/ subfolder is a dated record named",
        "docs/planted-notes/AGENTS.md: docs/planted-notes/ has no row in the AGENTS.md index",
        *(f"docs/planted-notes/2026-01-01-{name}: docs/planted-notes/ has no row in the AGENTS.md index" for name in ("planted-2nd-note.md", ".md", "planted-notes.md.txt")),
        *(f"docs/planted-notes/2026-01-01-{name}: a file below a docs/ subfolder is a dated record named" for name in (".md", "planted-notes.md.txt")),
        f"plain-planted/notes.md:2: cites record 0001 {bare}",
        *(f"planted-deep/inner/cited.md:{line}: cites record {number} {bare}" for line, number in ((1, "0001"), (3, "0002"), (6, "0005"))),
    ]
    advised = [
        "docs/INVARIANTS.md:8: held by review alone, so nothing decides it; Planted claim held by review under another rung.",
        "docs/INVARIANTS.md:14: held by review alone, so nothing decides it; Planted claim held by review.",
        f"docs/PLANTED-WORDY.md:5: this paragraph names {DENSE_PARAGRAPH} references",
        *(f"{rel}: inflated vocabulary or weasel attribution, 'delve'" for rel in ("docs/PLANTED-WORDY.md:9", "plain-planted/notes.md:3", "planted-deep/inner/cited.md:2")),
    ]
    if shutil.which("codespell") is not None:
        advised.append("plain-planted/notes.md:4: reciever ==> receiver")
    return sorted(wanted), sorted(advised)


def planted_said() -> tuple[list[str], list[str], list[str], str]:
    """What a copy of this audit says over the made-up project, its findings and its advice each in order, how it closes, its status with the line that counts its findings, and the end of what it printed."""
    with tempfile.TemporaryDirectory() as scratch:
        root = Path(scratch)
        fixture_git(root, "init", "-q")
        fixture_git(root, "config", "core.autocrlf", "false")
        tracked = planted_project()
        for rel, data in tracked.items():
            (root / rel).parent.mkdir(parents=True, exist_ok=True)
            (root / rel).write_bytes(data)
        fixture_git(root, "add", "--", *tracked)
        (root / PROJECT_TWIN).write_bytes(tracked["scripts/planted-bytes.bin"])
        (root / PROJECT_ARROW_TWIN).write_bytes(tracked["arrows/planted/notes.md"])
        fixture_git(root, "-c", "core.ignorecase=false", "update-index", "--add", "--", PROJECT_TWIN, PROJECT_ARROW_TWIN)
        (root / PROJECT_GONE).unlink()
        # The interpreter is this one and the script is this file's own copy.
        done = subprocess.run([sys.executable, AUDIT_HOME], cwd=root, env=fixture_env(), capture_output=True, text=True, encoding="utf-8", errors="replace", check=False)
    said = done.stdout.splitlines()
    heads = ("each named with what it needs:", "decides nothing and gates nothing:", "problem(s).")
    found = sorted(line for line in said if line and not line.startswith(" ") and not line.endswith(heads))
    advice = sorted(line.strip() for line in said if line.startswith("  ") and "did not run" not in line)
    return found, advice, [f"status {done.returncode}", *said[-2:]], (done.stderr or done.stdout).strip()[-200:]


def prove_planted_project() -> int:
    """A copy of this audit over a made-up project says of it exactly what is due, every finding and every advice and no other, counts its findings on its last line after a blank one, and ends with a failing status.

    It names the one folder and the one root file that neither the map nor the baseline gives a room, and none of
    the seven folders whose names hold each kind of character a name may, nor the one a path in backticks houses;
    the working-tree folder the ignore file leaves out; each row of the ledger that the rule for a row refuses, at
    its own line, both rows held by review as advice, and nothing of a line below the table's end; each line of a
    workflow at an edge of the pin rule, in the workflows' folder under either ending and in the folder the editions
    lay over a cut, and nothing in a file that is no workflow or in a folder named like one. A file of every defect
    is named for its dashes, its character no reader sees, its bare citation and its banned word, and its
    misspelling where a speller stands on the path; the same file in the workflows' folder and in a record is named
    for the first two alone, and the prose law's own document, an inherited record, a file inside an arrow, a file
    declared generated, a file that is no text and a file the tree no longer holds are named for none, while a file
    declared not generated is counted like any other. Each of four more characters no reader sees is named by its
    own number. A record is cited by bare number where the word is whole, singular or plural, and the number is
    four digits that open with a nought, and not where a longer word ends in it, a fifth digit follows, a bracket
    opens the words or the same number stands with its owner on the line, however the owner is written; a longer
    number with its owner clears no shorter one. A byte outside UTF-8 is named at its line in a document and in no
    file that is declared generated, is no text, is inherited, is an arrow's or is gone from the tree. A dead link
    in a record is named by the rule for records.
    """
    found, advice, closed_as, tail = planted_said()
    wanted, advised = planted_due()
    failures = 0
    if closed_as != ["status 1", "", f"{len(wanted)} problem(s)."]:
        failures += broken(f"over the made-up project the run closed as {closed_as}, where a failing status and a last line counting {len(wanted)} findings after a blank one were due")
    if [len(found), len(advice)] == [len(wanted), len(advised)] and all(line.startswith(start) for line, start in zip(found + advice, wanted + advised, strict=True)):
        return failures
    strays = [line for line in found + advice if not any(line.startswith(start) for start in wanted + advised)]
    missed = [start for start in wanted + advised if not any(line.startswith(start) for line in found + advice)]
    return failures + broken(f"of the made-up project the audit said {strays[:3] or tail} beyond what was due and left unsaid {missed[:3]}, in {len(found)} finding(s) and {len(advice)} advice where {len(wanted)} and {len(advised)} were due")


# A made-up project every check passes: the living documents, each with its row in the guide, a questions file that
# asks one question, a map and a baseline that give every folder and root file a room, the ignore file, a ledger of
# invariants with every row the rule takes, one for each rung, a workflow whose action names its commit and its
# version, and one commit on a branch named main. Three things in it would be findings and are none. The guide
# names a path the ignore file holds, under a folder the proof makes on disk, and two files over the dash budget,
# each with a character no reader sees, a banned word and a record cited by its number alone, are declared
# generated, one in each way the attribute is written. The readme holds a banned word and two misspellings, the
# second a term of the project's own list, and a file git does not track holds the first one again. The first
# misspelling also stands in the files the spelling pass's reach is proved on: two it reads, three it passes over,
# under a hidden name and under two names of its skip list, and one path git tracks as a file that the proof turns
# into a folder on disk.
def clean_project() -> dict[str, bytes]:
    """The clean project's tracked files."""
    row = "| [{0}]({0}) | Planted. |\n"
    guide = LIVING_GUIDE.replace(row.format("docs/UPSTREAM.md"), "").replace("| [docs/arrows/](docs/arrows/) | The manifests. |\n", "").replace("None.\n", "Names `.claude/worktrees/` in passing.\n")
    ledger = "# Planted ledger\n\n" + INVARIANTS_HEADER + "\n| --- | --- | --- |\n" + "".join(f"{line}\n" for line, refused in INVARIANT_PLANTS if refused is None)
    declared = ("\u2014 \u2014 \u2014 \u200b\n" + EDGE_WORDS).encode()
    misspelled = b"The reciever waits here.\n"
    spine = {rel: text.encode() for rel, text in living_desk().items() if rel not in PROJECT_LACKS}
    return spine | {
        AUDIT_HOME: Path(__file__).read_bytes(),
        "AGENTS.md": guide.encode(),
        "README.md": b"# Planted\n\nWe delve into it here.\n\nThe reciever waits here.\n\nIt occured here.\n",
        IGNORE_FILE: b"occured\n",
        "docs/QUESTIONS.md": PROJECT_QUESTIONS.encode(),
        "docs/ARCHITECTURE.md": b"# Planted map\n\nThe tree keeps .github/, docs/, planted-reach/ and scripts/ at its root.\n",
        "docs/BASELINE.md": b"# Planted baseline\n\nThe root keeps `.gitignore`, `.gitattributes`, `.codespellignore`, `PLANTED-DECLARED.md`, `PLANTED-DECLARED-TRUE.md` and `zz-planted-reach.md`.\n",
        "docs/INVARIANTS.md": ledger.encode(),
        ".gitignore": b".worktrees/\n.claude/worktrees/\n",
        ".gitattributes": b"PLANTED-DECLARED.md linguist-generated\nPLANTED-DECLARED-TRUE.md linguist-generated=true\n",
        "PLANTED-DECLARED.md": declared,
        "PLANTED-DECLARED-TRUE.md": declared,
        ".github/workflows/ci.yml": f"{WORKFLOW_HEAD}      - uses: actions/checkout@{ACTION_PIN} # v7\n".encode(),
        **dict.fromkeys((*(rel for rel, _ in SPELLING_REACH), SPELLING_TURNED), misspelled),
    }


def fixture_commit(root: Path) -> None:
    """Commit everything a tree of a proof's own making holds."""
    fixture_git(root, "add", "-A")
    fixture_git(root, "-c", "user.name=selftest", "-c", "user.email=selftest@example.invalid", "-c", "commit.gpgsign=false", "commit", "-q", "-m", "fixture")


# What the proof of the clean project asks a copy of this audit, loaded as a module in that project: the paths the
# spelling pass reads there, and what the pass advises with its runs cut at its own limit and at half the paths'
# length, so the last run is read like the first.
SPELLING_ASKED = (
    "import sys\n"
    "sys.path.insert(0, 'scripts')\n"
    "import audit_inquiry as audit\n"
    "paths = audit.spelling_paths(set(audit.tracked_files()) - audit.declared_generated(), audit.ROOT)\n"
    "said = {}\n"
    "for limit in audit.reach_limits(paths):\n"
    "    advice = []\n"
    "    audit.advise_spelling(advice, audit.ROOT, limit)\n"
    "    said[limit] = advice\n"
    "print(repr((paths, said)))\n"
)


def clean_runs() -> tuple[list[tuple[int, list[str], bool, bool, str]], str]:
    """Four runs of a copy of this audit over the clean project, on this machine's path, on a path that holds git's own folder alone, on that path again once the repository names a remote, and on this machine's path from another folder, each as its status, its lines, whether a speller stood on its path, whether a remote was named, and the end of what it printed; and after them what the copy, asked as a module, says of the spelling pass's paths and runs."""
    runs: list[tuple[int, list[str], bool, bool, str]] = []
    with tempfile.TemporaryDirectory() as scratch:
        root = Path(scratch)
        fixture_git(root, "init", "-q", "-b", "main")
        fixture_git(root, "config", "core.autocrlf", "false")
        for rel, data in clean_project().items():
            (root / rel).parent.mkdir(parents=True, exist_ok=True)
            (root / rel).write_bytes(data)
        # The folder the guide's ignored path stands under is on this disk, as it is on a desk that uses it.
        (root / ".claude").mkdir()
        fixture_commit(root)
        (root / "scripts/PLANTED-UNTRACKED.txt").write_bytes(b"The reciever waits here.\n")
        # The path git tracks as a file becomes a folder on disk, which the tool would walk if it were handed it.
        (root / SPELLING_TURNED).unlink()
        (root / SPELLING_TURNED).mkdir()
        (root / SPELLING_TURNED / "notes.md").write_bytes(b"The reciever waits here.\n")
        # The later runs' path holds git's own folder alone, where on most machines no speller stands.
        bare = str(Path(shutil.which("git") or "git").parent)
        for path, remote in ((os.environ.get("PATH", ""), False), (bare, False), (bare, True)):
            if remote:
                fixture_git(root, "remote", "add", "origin", "https://example.invalid/planted.git")
            # The interpreter is this one and the script is this file's own copy.
            done = subprocess.run([sys.executable, AUDIT_HOME], cwd=root, env=fixture_env(PATH=path), capture_output=True, text=True, encoding="utf-8", errors="replace", check=False)
            runs.append((done.returncode, done.stdout.splitlines(), shutil.which("codespell", path=path) is not None, remote, (done.stderr or done.stdout).strip()[-200:]))
        # The last run is started from another folder, by the script's whole path, and reads its own tree all the same.
        with tempfile.TemporaryDirectory() as elsewhere:
            done = subprocess.run([sys.executable, str(root / AUDIT_HOME)], cwd=elsewhere, env=fixture_env(), capture_output=True, text=True, encoding="utf-8", errors="replace", check=False)
        runs.append((done.returncode, done.stdout.splitlines(), shutil.which("codespell") is not None, True, (done.stderr or done.stdout).strip()[-200:]))
        # The interpreter is this one and the module is this file's own copy.
        asked = subprocess.run([sys.executable, "-c", SPELLING_ASKED], cwd=root, env=fixture_env(PYTHONDONTWRITEBYTECODE="1"), capture_output=True, text=True, encoding="utf-8", errors="replace", check=False)
    return runs, asked.stdout.strip() or asked.stderr.strip()[-300:]


def clean_misspelled() -> tuple[str, ...]:
    """Where the clean project's first misspelling is advised, in the pass's own order: the readme, and the files of the reach table the pass reads."""
    return ("README.md:5", *(f"{rel}:1" for rel, read in SPELLING_REACH if read))


def clean_said(spelled: bool, remote: bool) -> list[str]:
    """What a run over the clean project is to print, line for line: the checks that had nothing to run on, the workflow's own among them where the repository names no remote, the advice, with the spelling pass's where the speller is on the path, and the closing words."""
    unrun = [
        "check_upstream did not run: docs/UPSTREAM.md is absent from this tree",
        "check_dispositions did not run: docs/inherited is absent from this tree",
        "check_template_copies did not run: docs/inherited is absent from this tree",
        "check_reviews did not run: docs/reviews is absent from this tree",
        "check_path_menu did not run: docs/PASSES.md is absent from this tree",
        "advise_shallow_reads did not run: docs/reviews is absent from this tree",
        "advise_custom_chains did not run: docs/reviews is absent from this tree",
        "check_arrows did not run: docs/arrows is absent from this tree",
        "check_pins did not run: docs/claims is absent from this tree",
        *([] if spelled else ["advise_spelling did not run: codespell is not on PATH; the arrows' development dependencies carry it, or pipx install codespell"]),
        *([] if remote else ["the workflow did not run: this repository names no remote, so its landed-branches step, the one check beyond the gate's commands it carries, ran nowhere"]),
    ]
    advice = ["README.md:3: inflated vocabulary or weasel attribution, 'delve'; the verdict is review's", "docs/INVARIANTS.md:5: held by review alone, so nothing decides it; Planted claim held by review."]
    if spelled:
        advice += [f"{place}: reciever ==> receiver; correct it, or name a real term of the domain in .codespellignore, one word per line" for place in clean_misspelled()]
    return [
        f"{len(unrun)} check(s) did not run on this tree, each named with what it needs:",
        *(f"  {line}" for line in unrun),
        f"advisory, {len(advice)} item(s), decides nothing and gates nothing:",
        *(f"  {line}" for line in advice),
        "The inquiry agrees with its own rules.",
    ]


def spelling_asked(answer: str) -> str:
    """What is wrong with the answer of a copy asked for the spelling pass's paths and runs in the clean project, or nothing: the paths stand in their order, hold each file the pass reads and none it passes over, and, where a speller stands on the path, every run length gives the same advice, the first misspelling once in each file that holds it."""
    try:
        paths, said = ast.literal_eval(answer)
    except (SyntaxError, ValueError):
        return f"the copy asked as a module answered {answer[-200:]!r}"
    held = {rel: rel in paths for rel in (*(rel for rel, _ in SPELLING_REACH), SPELLING_TURNED, "README.md", "scripts/PLANTED-UNTRACKED.txt")}
    due = dict(SPELLING_REACH) | {SPELLING_TURNED: False, "README.md": True, "scripts/PLANTED-UNTRACKED.txt": False}
    if paths != sorted(paths) or held != due:
        return f"the paths the spelling pass reads were {paths}, where they stand in their order and hold {sorted(rel for rel, read in due.items() if read)} and none of {sorted(rel for rel, read in due.items() if not read)}"
    wanted = [f"{place}: reciever ==> receiver" for place in clean_misspelled()]
    cut = {limit: [line.split(";", 1)[0] for line in advice] for limit, advice in said.items()}
    if shutil.which("codespell") is None:
        return ""
    if len(cut) != 2 or any(advice != wanted for advice in cut.values()):
        return f"with its runs cut at {sorted(cut)} characters the spelling pass advised {cut}, where {wanted} was due at its own limit and at half the paths' length"
    return ""


def prove_clean_project() -> int:
    """A copy of this audit over a made-up project that every check passes ends clean and prints, line for line, the checks that had nothing to run on, its advice, and the closing words, so a path the ignore file holds raises nothing where a living document names it, a file declared generated, in either way the attribute is written, raises nothing and is advised nothing whatever it carries, and a ledger row of each rung is taken; of the misspellings it advises of the one a tracked file holds, in each file the spelling pass reads and in none it passes over, under a hidden name, under a name of its skip list or where the tracked path is a folder on disk, and of neither the one the project's own list of terms names nor the one in a file git does not track; run again where the path holds no speller, it names the spelling pass as not run and advises of no spelling, and once more where the repository names a remote, it no longer names the workflow as not run; started from another folder, it reads its own tree and says the same; the paths the spelling pass reads stand in their order; and where a speller stands on the path, the pass advises the same whether its runs are cut at its own limit or at half the paths' length."""
    runs, answer = clean_runs()
    failures = 0
    for status, said, spelled, remote, tail in runs:
        due = clean_said(spelled, remote)
        if status != 0 or said != due:
            failures += broken(f"over a made-up project that every check passes, the run ended with status {status} and said {[line for line in said if line not in due][:3] or tail} beyond what was due, and left unsaid {[line for line in due if line not in said][:3]}")
    wrong = spelling_asked(answer)
    return failures + (broken(wrong) if wrong else 0)


# What a folder that holds nothing but the audit and a guide is told did not run, each line written out, so a need
# dropped from the audit's own list is missed here.
BARE_UNRUN = (
    "check_state did not run: STATE.md is absent from this tree",
    "check_upstream did not run: docs/UPSTREAM.md is absent from this tree",
    "check_invariants did not run: docs/INVARIANTS.md is absent from this tree",
    "check_dispositions did not run: docs/inherited is absent from this tree",
    "check_template_copies did not run: docs/inherited is absent from this tree",
    "check_reviews did not run: docs/reviews is absent from this tree",
    "check_path_menu did not run: docs/PASSES.md is absent from this tree",
    "advise_shallow_reads did not run: docs/reviews is absent from this tree",
    "advise_custom_chains did not run: docs/reviews is absent from this tree",
    "check_bibliography did not run: docs/BIBLIOGRAPHY.md is absent from this tree",
    "advise_standing did not run: docs/BIBLIOGRAPHY.md is absent from this tree",
    "check_arrows did not run: docs/arrows is absent from this tree",
    "check_pins did not run: docs/claims is absent from this tree",
    "check_record_links did not run: docs is absent from this tree",
    "check_action_pins did not run: .github/workflows is absent from this tree",
    "check_stale_branches did not run: no local branch named main",
    "the workflow did not run: this repository names no remote",
)


def prove_red_exit() -> int:
    """A copy of this audit over a folder that holds nothing else but a guide, in no repository, names what the folder lacks, with each check that had nothing to run on and what it needs and with the path the guide names, which git is not there to call ignored, and ends with a failing status, which is all a workflow reads of a run."""
    with tempfile.TemporaryDirectory() as scratch:
        root = Path(scratch)
        (root / AUDIT_HOME).parent.mkdir(parents=True)
        (root / AUDIT_HOME).write_bytes(Path(__file__).read_bytes())
        (root / "AGENTS.md").write_bytes(b"# Planted\n\nNames `scripts/GHOST-PLANTED.md` in passing.\n")
        # The interpreter is this one and the script is this file's own copy.
        done = subprocess.run([sys.executable, AUDIT_HOME], cwd=root, env=fixture_env(), capture_output=True, text=True, encoding="utf-8", errors="replace", check=False)
    said = done.stdout.splitlines()
    failures = expect_finding(said, "README.md: missing living document", "a folder that holds no readme")
    failures += expect_finding(said, "AGENTS.md:3: names `scripts/GHOST-PLANTED.md`, which does not exist", "a path named in a folder no repository holds")
    failures += sum(expect_finding(said, f"  {line}", "a folder that holds nothing a check needs") for line in BARE_UNRUN)
    if any("codespell is not on PATH" in line for line in said) != (shutil.which("codespell") is None):
        failures += broken("the spelling pass was named as not run where the speller is on the path, or not named where it is not")
    if sum(line.startswith("  ") and " did not run" in line for line in said) != len(BARE_UNRUN) + (shutil.which("codespell") is None) or not any(line.endswith("check(s) did not run on this tree, each named with what it needs:") for line in said):
        failures += broken(f"over a folder that holds nothing but the audit, the checks named as not run were {[line.strip() for line in said if ' did not run' in line]}")
    if done.returncode != 1 or "Traceback" in done.stderr or "problem(s)." not in done.stdout:
        failures += broken(f"over a folder that holds nothing but the audit, the run ended with status {done.returncode} and said {(done.stderr or done.stdout).strip()[-160:]!r}")
    return failures


def prove_branch_edges() -> int:
    """In a repository of the proof's own making, a copy of this audit names the one branch main already holds that no working tree has checked out, and leaves alone main itself, a branch ahead of main and a merged branch that a second working tree holds."""
    with tempfile.TemporaryDirectory() as scratch:
        root = Path(scratch) / "repository"
        (root / AUDIT_HOME).parent.mkdir(parents=True)
        (root / AUDIT_HOME).write_bytes(Path(__file__).read_bytes())
        fixture_git(root, "init", "-q", "-b", "main")
        fixture_git(root, "config", "core.autocrlf", "false")
        fixture_commit(root)
        for name in ("landed", "held"):
            fixture_git(root, "branch", name, "main")
        fixture_git(root, "checkout", "-q", "-b", "work")
        (root / "note.txt").write_bytes(b"ahead of main\n")
        fixture_commit(root)
        fixture_git(root, "branch", "ahead", "work")
        fixture_git(root, "worktree", "add", "-q", str(Path(scratch) / "second"), "held")
        # The interpreter is this one and the script is this file's own copy.
        done = subprocess.run([sys.executable, AUDIT_HOME], cwd=root, env=fixture_env(), capture_output=True, text=True, encoding="utf-8", errors="replace", check=False)
    merged = " is already merged into main"
    named = sorted(line.split(merged, 1)[0] for line in done.stdout.splitlines() if merged in line)
    if named == ["branch landed"]:
        return 0
    return broken(f"of a merged branch, a merged one a second working tree holds, one ahead of main and main itself, the audit named {named or (done.stderr or done.stdout).strip()[-160:]} as landed and left behind, where the merged one alone is")


def splice_points() -> list[tuple[str, str, list[tuple[int, str]]]]:
    """Each point of the colon advice as its name, a record's prose and the clauses due, each with its line."""
    long = " ".join(["word"] * 79 + ["words"])
    wrapped = "The clause begins on this line and ends on the next"
    neighbors = (
        "# A heading\nfirst splice clause: lower case follows.\n| a | b |\nsecond splice clause: lower case follows.\n"
        "Status: Accepted\nthird splice clause: lower case follows.\nDate: 2026-01-01\nfourth splice clause: lower case follows.\n"
    )
    items = "- first bullet has words\n- second bullet clause: lower case follows\n* third bullet clause: lower case follows\n"
    return [
        ("a clause of three words", "three word clause: lower case follows.\n", [(1, "three word clause")]),
        ("a clause of two", "two words: lower case follows.\n", []),
        ("a clause before a capital", "three word clause: Upper case follows.\n", []),
        ("a clause after a full stop", "One sentence stands here. Then a label: lower case follows.\n", [(1, "Then a label")]),
        ("a clause after an exclamation mark", "Stop right here! Then a label: lower case follows.\n", [(1, "Then a label")]),
        ("a clause after a question mark", "Why stop here? Then a label: lower case follows.\n", [(1, "Then a label")]),
        ("a clause after a bold label", "- **A label.** The clause that follows: lower case follows.\n", [(1, "The clause that follows")]),
        ("a clause after a bold word", "**Bold** three more words: lower case follows.\n", [(1, "three more words")]),
        ("a clause behind an earlier colon", "Note: Three more words: lower case follows.\n", []),
        ("a clause of four hundred characters", f"{long}: lower case follows.\n", [(1, long[-40:])]),
        ("a clause on the first line of two", "three word clause: lower case follows\nand the sentence wraps on.\n", [(1, "three word clause")]),
        ("a clause wrapped over two lines", wrapped.replace(" and ends", " and\nends") + ": lower case follows.\n", [(2, wrapped[-40:])]),
        ("a clause whose colon opens the next line", "The clause ends on this line\n: lower case follows.\n", [(2, "The clause ends on this line")]),
        ("a clause inside a fence", "```text\nthree word clause: lower case follows.\n```\n", []),
        ("clauses under a heading, a table's row and the two lines a record opens with", neighbors, [(2, "first splice clause"), (4, "second splice clause"), (6, "third splice clause"), (8, "fourth splice clause")]),
        ("clauses in list items", items, [(2, "second bullet clause"), (3, "third bullet clause")]),
        ("a clause of two words below a blank line, which only the paragraph above would lengthen", "Three words stand here\n\nand then: lower case follows.\n", []),
        ("a clause of two words below a heading, which only the line above the heading would lengthen", "Three words stand here\n# A heading\nand then: lower case follows.\n", []),
    ]


def prove_splice_points() -> int:
    """Each point of the colon advice, read without a run from prose of the proof's own making, gives its clauses at their lines and no other: where a clause may open, what it may hold, how long it may run and how much of it is quoted, the line its colon stands on, one the colon opens among them, and the lines that are no prose or that open a block of their own."""
    failures = 0
    for name, text, due in splice_points():
        found = splice_candidates(text)
        if found != due:
            failures += broken(f"the splice point {name!r} gave {found or 'nothing'}, where {due or 'nothing'} was due")
    return failures


POINT_PAGE = "docs/PLANTED.md"


def form_points() -> list[tuple[str, str, list[int]]]:
    """Each point of the form advice as its name, a document's text and the lines of the paragraphs due an advice, each of eight references."""
    names = [f"`planted_{n}`" for n in range(8)]
    links = [f"[{letter}]({letter}.md)" for letter in "abcdefg"]
    eight, seven = " ".join(names), " ".join(names[:7])
    marked = f"| {eight} |\n# {eight}\n> {eight}\n* {eight}\n- {eight}\n1. {eight}\n"
    return [
        ("eight names in a paragraph", f"The paragraph names {eight} here.\n", [1]),
        ("seven names", f"The paragraph names {seven} here.\n", []),
        ("eight names on a line that opens with a full stop", f". The paragraph names {eight} here.\n", [1]),
        ("eight links, two with a comma alone between them and one with no words", f"The paragraph links {' '.join(links[:5])} {links[5]},{links[6]} [](h.md) here.\n", [1]),
        ("seven names and an empty pair of marks", f"The paragraph names {seven} `` here.\n", []),
        ("seven links and a link with no path", f"The paragraph links {' '.join(links)} [h]() here.\n", []),
        ("seven links and a link with a space in its path", f"The paragraph links {' '.join(links)} [h](h h.md) here.\n", []),
        ("eight names in a table's row, a heading, a quote, a list item under either mark and a numbered item", marked, []),
        ("eight names inside a fence", f"```text\n{eight}\n```\n", []),
        ("eight names on the second line of a paragraph", f"The paragraph opens here\nand names {eight} on its second line.\n", [1]),
        ("eight names in a last paragraph that no line break closes", f"A first paragraph.\n\nThe last paragraph names {eight} here.", [3]),
    ]


def prove_form_points() -> int:
    """Each point of the form advice, read without a run from a text of the proof's own making, advises of a paragraph of eight references at the line it opens on and of no other: what counts as a reference, and the lines that are no prose, one that opens with a full stop not among them."""
    failures = 0
    for name, text, due in form_points():
        advice: list[str] = []
        advise_dense_paragraphs(advice, POINT_PAGE, text)
        wanted = [f"{POINT_PAGE}:{line}: this paragraph names 8 references; " for line in due]
        if len(advice) != len(wanted) or not all(said.startswith(start) for said, start in zip(advice, wanted, strict=False)):
            failures += broken(f"the form point {name!r} was advised {advice or 'nothing'}, where {wanted or 'nothing'} was due")
    return failures


# The proof of the records the colon advice reads keeps its project in a folder of a repository of its own making.
# Main holds two records, the branch brings two more and a record of another project, and on disk one of main's is
# changed, one of the branch's is gone, and a record, an inherited record and a flat document stand in no commit.
SPLICED = "three word clause: lower case follows."
def unlanded_said(project: Path) -> list[str]:
    """The records a copy of this audit, run in one planted project, advises of a colon, each by its path and line."""
    # The interpreter is this one and the script is this file's own copy.
    done = subprocess.run([sys.executable, AUDIT_HOME], cwd=project, env=fixture_env(), capture_output=True, text=True, encoding="utf-8", errors="replace", check=False)
    return sorted(line.strip().split(": the colon after", 1)[0] for line in done.stdout.splitlines() if "opens a lowercase clause" in line)


def unlanded_first(root: Path) -> list[str]:
    """What is advised in a repository whose main is a local branch: the record the branch brings, the one in no commit and the one of main's that the working tree changed."""
    decisions = "seat/docs/decisions/"
    landed = {f"seat/{AUDIT_HOME}": Path(__file__).read_bytes(), decisions + "0001-planted-landed.md": history_record("0001", "Planted landed", SPLICED), decisions + "0004-planted-quiet.md": history_record("0004", "Planted quiet", SPLICED)}
    brought = {decisions + "0002-planted-on-branch.md": history_record("0002", "Planted on branch", SPLICED), decisions + "0005-planted-gone.md": history_record("0005", "Planted gone", SPLICED), "other/docs/decisions/0009-planted-elsewhere.md": history_record("0009", "Planted elsewhere", SPLICED)}
    on_disk = {
        decisions + "0001-planted-landed.md": history_record("0001", "Planted landed", SPLICED, "A line more."),
        decisions + "0003-planted-untracked.md": history_record("0003", "Planted untracked", SPLICED),
        "seat/docs/inherited/0001-planted-inherited.md": history_record("0001", "Planted inherited", SPLICED),
        "seat/docs/PLANTED-FLAT.md": f"# Planted\n\n{SPLICED}\n".encode(),
        "seat/notes/planted/spliced.md": f"{SPLICED}\n".encode(),
    }
    fixture_git(root, "init", "-q", "-b", "main")
    fixture_git(root, "config", "core.autocrlf", "false")
    for files in (landed, brought, on_disk):
        if files is brought:
            fixture_git(root, "checkout", "-q", "-b", "work")
        for rel, data in files.items():
            (root / rel).parent.mkdir(parents=True, exist_ok=True)
            (root / rel).write_bytes(data)
        if files is not on_disk:
            fixture_commit(root)
    (root / decisions / "0005-planted-gone.md").unlink()
    return unlanded_said(root / "seat")


def unlanded_second(origin: Path, clone: Path) -> list[str]:
    """What is advised in a clone that holds main as the remote's branch alone: the record its own branch brings."""
    decisions = "seat/docs/decisions/"
    fixture_git(origin, "init", "-q", "-b", "main")
    fixture_git(origin, "config", "core.autocrlf", "false")
    for rel, data in ((f"seat/{AUDIT_HOME}", Path(__file__).read_bytes()), (decisions + "0001-planted-landed.md", history_record("0001", "Planted landed", SPLICED))):
        (origin / rel).parent.mkdir(parents=True, exist_ok=True)
        (origin / rel).write_bytes(data)
    fixture_commit(origin)
    fixture_git(origin, "-c", "core.autocrlf=false", "clone", "-q", origin.as_uri(), str(clone))
    fixture_git(clone, "checkout", "-q", "-b", "work")
    fixture_git(clone, "branch", "-q", "-D", "main")
    (clone / decisions / "0002-planted-on-branch.md").write_bytes(history_record("0002", "Planted on branch", SPLICED))
    fixture_commit(clone)
    return unlanded_said(clone / "seat")


def prove_unlanded_advice() -> int:
    """A copy of this audit, in a repository of the proof's own making, advises of a colon in the records main does not hold yet, one a branch brings, one in no commit and one the working tree changed, and in no record main holds unchanged, no inherited record, no flat document, no file outside docs/, no record of another project and no record the tree has lost; where main is the remote's branch alone, it is read from there."""
    with tempfile.TemporaryDirectory() as scratch:
        first = Path(scratch) / "first"
        origin = Path(scratch) / "origin"
        first.mkdir()
        origin.mkdir()
        said = (unlanded_first(first), unlanded_second(origin, Path(scratch) / "clone"))
    due = ([f"docs/decisions/{name}:8" for name in ("0001-planted-landed.md", "0002-planted-on-branch.md", "0003-planted-untracked.md")], ["docs/decisions/0002-planted-on-branch.md:8"])
    if said == due:
        return 0
    return broken(f"of the records main does not hold yet, the audit advised {said[0] or 'nothing'} where main is a local branch and {said[1] or 'nothing'} where it is the remote's alone, and {due[0]} and {due[1]} were due")


# The points of the rules that read a living document's text for what it points at: a relative link, a record's
# citation and a path in backticks. The desk is a folder of the proof's own making that holds a page a link may
# resolve to and the records a page may cite, each with the heading its point needs, among them a file named past a
# record's ending and one with no name after its number. A point is the text of one page and the findings due of
# it, each by the words it opens with after the page's own name.
REFERENCE_PAGE = "docs/PLANTED.md"
REFERENCE_DESK: dict[str, str] = {
    "docs/REAL.md": "# Real\n",
    "docs/decisions/0001-planted-title.md": "# 0001. Planted title\n",
    "docs/inherited/0002-planted-inherited.md": "# 0002. Inherited title\n",
    "docs/claims/0003-planted-claim.md": "# 0003. Claim title\n",
    "docs/decisions/0004-planted-two-sentences.md": "# 0004. First part. Second part\n",
    "docs/decisions/0005-planted-2nd-title.md": "# 0005. Second title\n",
    "docs/decisions/0006-planted-untitled.md": "# Untitled\n",
    "docs/decisions/0007-planted-headless.md": "Planted. No heading opens this record.\n",
    "docs/decisions/0008-.md": "# 0008. Nameless title\n",
    "docs/decisions/0009-planted-backup.md.txt": "# 0009. Backup title\n",
    "docs/decisions/0010-planted-spaced.md": "  # 0010. Spaced title  \n\nA second line.\n",
}
REFERENCE_POINTS: tuple[tuple[str, str, tuple[str, ...]], ...] = (
    ("a page that names, links and cites nothing", "# Planted\n\nA planted line.\n", ()),
    ("a link that resolves", "See [it](REAL.md) here.\n", ()),
    ("a link that does not", "See [it](NOWHERE.md) here.\n", ("1: links to NOWHERE.md, which does not resolve",)),
    ("the same below a first line that is blank", "\nSee [it](NOWHERE.md) here.\n", ("2: links to NOWHERE.md, which does not resolve",)),
    ("the same with no words in its brackets", "See [](NOWHERE.md) here.\n", ("1: links to NOWHERE.md, which does not resolve",)),
    ("the same inside a code span", "See `[it](NOWHERE.md)` here.\n", ()),
    ("the same inside a fenced block, and one below the block", "```text\n[it](NOWHERE.md)\n```\n\nSee [it](NOWHERE.md) here.\n", ("5: links to NOWHERE.md, which does not resolve",)),
    ("a link with a title after its path", "See [it](NOWHERE.md \"A title\") here.\n", ()),
    ("an address, a secure address and a mail address", "See [one](http://example.invalid/page), [two](https://example.invalid/page) and [three](mailto:planted@example.invalid) here.\n", ()),
    ("a link to a part of its own page", "See [it](#a-part) here.\n", ()),
    ("a link to a part of a page that is there", "See [it](REAL.md#a-part) here.\n", ()),
    ("a link to a part of a page that is not", "See [it](NOWHERE.md#a-part) here.\n", ("1: links to NOWHERE.md#a-part, which does not resolve",)),
    ("a link to a folder that is there", "See [the records](decisions/) here.\n", ()),
    ("a link up and down again", "See [it](../docs/REAL.md) here.\n", ()),
    ("two links on one line, the second dead", "See [one](REAL.md) and [two](NOWHERE.md) here.\n", ("1: links to NOWHERE.md, which does not resolve",)),
    ("two dead links with a comma alone between them", "See [one](NOWHERE.md),[two](NOWHERE-TWO.md) here.\n", ("1: links to NOWHERE.md, which does not resolve", "1: links to NOWHERE-TWO.md, which does not resolve")),
    ("a citation without the title", "See [the record](decisions/0001-planted-title.md) here.\n", ("1: cites 0001 without its title; a citation carries the number and the title, Planted title",)),
    ("a citation with it", "See [record 0001, Planted title](decisions/0001-planted-title.md) here.\n", ()),
    ("one without it below a first line that is blank", "\nSee [the record](decisions/0001-planted-title.md) here.\n", ("2: cites 0001 without its title; a citation carries the number and the title, Planted title",)),
    ("the title on another line of the paragraph", "See [the record](decisions/0001-planted-title.md) here.\nIts title is Planted title.\n", ()),
    ("the title in the paragraph after", "See [the record](decisions/0001-planted-title.md) here.\n\nIts title is Planted title.\n", ("1: cites 0001 without its title; a citation carries the number and the title, Planted title",)),
    ("the title in a paragraph parted by a line of spaces alone", "See [the record](decisions/0001-planted-title.md) here.\n   \nIts title is Planted title.\n", ("1: cites 0001 without its title; a citation carries the number and the title, Planted title",)),
    ("the path named in prose above the citation", "The file decisions/0001-planted-title.md is cited below.\n\nSee [the record](decisions/0001-planted-title.md) here.\n", ("3: cites 0001 without its title; a citation carries the number and the title, Planted title",)),
    ("a citation of a section of the record", "See [the record](decisions/0001-planted-title.md#context) here.\n", ("1: cites 0001 without its title; a citation carries the number and the title, Planted title",)),
    ("a citation into the inherited folder", "See [the record](inherited/0002-planted-inherited.md) here.\n", ("1: cites 0002 without its title; a citation carries the number and the title, Inherited title",)),
    ("a citation into a folder of claims", "See [the claim](claims/0003-planted-claim.md) here.\n", ("1: cites 0003 without its title; a citation carries the number and the title, Claim title",)),
    ("half of a title of two sentences", "See [record 0004, First part](decisions/0004-planted-two-sentences.md) here.\n", ("1: cites 0004 without its title; a citation carries the number and the title, First part. Second part",)),
    ("a record whose name holds a digit", "See [the record](decisions/0005-planted-2nd-title.md) here.\n", ("1: cites 0005 without its title; a citation carries the number and the title, Second title",)),
    ("a record whose heading is out of form", "See [the record](decisions/0006-planted-untitled.md) here.\n", ()),
    ("a record that opens with no heading", "See [the record](decisions/0007-planted-headless.md) here.\n", ()),
    ("a file with no name after its number", "See [the record](decisions/0008-.md) here.\n", ()),
    ("a file named past a record's ending", "See [the record](decisions/0009-planted-backup.md.txt) here.\n", ()),
    ("a record that is not there", "See [the record](decisions/0099-planted-ghost.md) here.\n", ("1: links to decisions/0099-planted-ghost.md, which does not resolve",)),
    ("a record whose heading stands among spaces", "See [the record](decisions/0010-planted-spaced.md) here.\n", ("1: cites 0010 without its title; a citation carries the number and the title, Spaced title",)),
    ("a record whose heading stands among spaces, with its title", "See [record 0010, Spaced title](decisions/0010-planted-spaced.md) here.\n", ()),
    ("two citations in one paragraph, the second without its title", "See [record 0001, Planted title](decisions/0001-planted-title.md) and [another](decisions/0005-planted-2nd-title.md) here.\n", ("1: cites 0005 without its title; a citation carries the number and the title, Second title",)),
    ("a path the tree does not hold", "Names `docs/GHOST-PLANTED.md` here.\n", ("1: names `docs/GHOST-PLANTED.md`, which does not exist",)),
    ("the same below a first line that is blank", "\nNames `docs/GHOST-PLANTED.md` here.\n", ("2: names `docs/GHOST-PLANTED.md`, which does not exist",)),
    ("the same between doubled marks", "Names ``docs/GHOST-PLANTED.md`` here.\n", ("1: names `docs/GHOST-PLANTED.md`, which does not exist",)),
    ("the same behind a dot and a slash", "Names `./docs/GHOST-PLANTED.md` here.\n", ("1: names `./docs/GHOST-PLANTED.md`, which does not exist",)),
    ("the same behind a slash", "Names `/docs/GHOST-PLANTED.md` here.\n", ("1: names `/docs/GHOST-PLANTED.md`, which does not exist",)),
    ("a path the tree holds, a folder it holds named with its slash and without", "Names `docs/REAL.md`, `docs/decisions/` and `docs/decisions` here.\n", ()),
    ("a folder the tree does not hold, named with its slash", "Names `docs/ghosts/` here.\n", ("1: names `docs/ghosts/`, which does not exist",)),
    ("a path in no folder the tree knows", "Names `elsewhere/GHOST-PLANTED.md` here.\n", ()),
    ("a bare name", "Names `GHOST-PLANTED.md` here.\n", ()),
    ("a path with a space in it", "Names `docs/GHOST PLANTED.md` here.\n", ()),
    ("paths with a placeholder, a star, a brace, a dollar, a bar, a backslash, an equals sign or a quote in them", "Names `docs/<planted>.md`, `docs/*.md`, `docs/{a,b}.md`, `docs/$PLANTED.md`, `docs/a|b.md`, `docs/a\\b.md`, `docs/a=b.md`, `docs/\"a\".md` and `docs/'a'.md` here.\n", ()),
    ("a path with an address's mark in it", "Names `docs/planted://ghost` here.\n", ()),
    ("two paths on one line that the tree does not hold", "Names `docs/GHOST-PLANTED.md` and `docs/GHOST-TWO.md` here.\n", ("1: names `docs/GHOST-PLANTED.md`, which does not exist", "1: names `docs/GHOST-TWO.md`, which does not exist")),
)
# A desk where a dead link stands in every kind of file: the guide, a flat document, a manifest, three records of
# the project's own, one of them a folder deeper, an inherited record, and two files that are no markdown. Below it,
# the files whose links the audit holds, in its order, and what each rule is due to say of the desk.
LINKED_DESK: dict[str, str] = {
    "AGENTS.md": "# Planted guide\n\nSee [nothing](docs/NOWHERE.md) here.\n",
    "docs/REAL.md": "# Real\n",
    "docs/FLAT.md": "# Flat\n\nSee [nothing](NOWHERE.md) here.\n",
    "docs/NOTES.txt": "See [nothing](NOWHERE.md) here.\n",
    "docs/arrows/planted.md": "# Arrow: planted\n\nSee [nothing](../NOWHERE.md) here.\n",
    "docs/decisions/0001-planted-links.md": "# 0001. Planted links\n\nSee [the page](../REAL.md) and [nothing](../NOWHERE.md) here.\n",
    "docs/decisions/NOTES.txt": "See [nothing](../NOWHERE.md) here.\n",
    "docs/claims/0002-planted-links.md": "# 0002. Planted links\n\nSee `[nothing](../NOWHERE.md)` in a span, and [nothing](../NOWHERE.md#a-part) here.\n",
    "docs/reviews/2026-01-01-planted-pass.md": "# Planted pass\n\n\nSee [nothing](../NOWHERE.md) here.\n",
    "docs/reviews/deeper/2026-01-01-planted-deeper.md": "# Planted deeper\n\nSee [nothing](../../NOWHERE.md) here.\n",
    "docs/inherited/0003-planted-links.md": "# 0003. Planted links\n\nSee [nothing](../NOWHERE.md) here.\n",
}
LINK_BEARERS: tuple[str, ...] = (
    "AGENTS.md",
    "docs/FLAT.md",
    "docs/REAL.md",
    "docs/arrows/planted.md",
    "docs/claims/0002-planted-links.md",
    "docs/decisions/0001-planted-links.md",
    "docs/reviews/2026-01-01-planted-pass.md",
    "docs/reviews/deeper/2026-01-01-planted-deeper.md",
)
RECORD_LINKS_DUE: tuple[str, ...] = (
    "docs/claims/0002-planted-links.md:3: links to ../NOWHERE.md#a-part, which does not resolve",
    "docs/decisions/0001-planted-links.md:3: links to ../NOWHERE.md, which does not resolve",
    "docs/reviews/2026-01-01-planted-pass.md:4: links to ../NOWHERE.md, which does not resolve",
    "docs/reviews/deeper/2026-01-01-planted-deeper.md:3: links to ../../NOWHERE.md, which does not resolve",
)
LIVING_LINKS_DUE: tuple[str, ...] = (
    "AGENTS.md:3: links to docs/NOWHERE.md, which does not resolve",
    "docs/FLAT.md:3: links to NOWHERE.md, which does not resolve",
    "docs/arrows/planted.md:3: links to ../NOWHERE.md, which does not resolve",
)
# A desk that is a repository of its own: an ignore file written with carriage returns and a blank line, which
# covers a folder at the root, a folder under docs/ and a file there, and one document added to the index; and
# beside them on the disk, written after the add, a guide and three records that name and link what the ignore
# file covers, what the tree lacks, and one file outside the tree, with one covered file that lies on the disk.
WITHHELD_HELD: dict[str, str] = {
    ".gitignore": "kept-out/\r\n\r\ndocs/planted-covered/\r\ndocs/planted-covered.json\r\n",
    "docs/REAL.md": "# Real\n",
}
WITHHELD_LOOSE: dict[str, str] = {
    "AGENTS.md": "# Planted guide\n\nNames `docs/planted-ghost/`, `docs/planted-covered/` and `docs/planted-covered.json` in passing,\nand links [a run](kept-out/run.json), [a kept run](kept-out/here.json) and [nothing](docs/NOWHERE.md).\n",
    "kept-out/here.json": "{}\n",
    "docs/decisions/0001-planted-withheld.md": "# 0001. Planted withheld\n\nSee [a run](../../kept-out/run.json), [the same run](../../kept-out/run.json) and [nothing](../NOWHERE.md) here.\n",
    "docs/claims/0002-planted-outside.md": "# 0002. Planted outside\n\nSee [a run](../../kept-out/other.json) and [a file outside the tree](../../../planted-outside-the-desk.md) here.\n",
    "docs/inherited/0003-planted-withheld.md": "# 0003. Planted withheld\n\nSee [a run](../../kept-out/inherited.json) here.\n",
}
WITHHELD_ASKED: tuple[str, ...] = ("docs/planted-covered/", "docs/planted-ghost/", "docs/planted-covered.json", "docs/REAL.md", "kept-out/run.json")
WITHHELD_LIVING_DUE: tuple[str, ...] = (
    "AGENTS.md:4: links to docs/NOWHERE.md, which does not resolve",
    "AGENTS.md:3: names `docs/planted-ghost/`, which does not exist",
)
WITHHELD_RECORDS_DUE: tuple[str, ...] = (
    "docs/claims/0002-planted-outside.md:3: links to ../../../planted-outside-the-desk.md, which does not resolve",
    "docs/decisions/0001-planted-withheld.md:3: links to ../NOWHERE.md, which does not resolve",
)
WITHHELD_LINES: tuple[str, ...] = (
    "check_record_links did not run on `kept-out/run.json` for AGENTS.md: the ignore file keeps it outside the tree, which no checkout can vouch for; absent from this machine",
    "check_record_links did not run on `kept-out/here.json` for AGENTS.md: the ignore file keeps it outside the tree, which no checkout can vouch for; present on this machine",
    "check_record_links did not run on `../../kept-out/other.json` for docs/claims/0002-planted-outside.md: the ignore file keeps it outside the tree, which no checkout can vouch for; absent from this machine",
    "check_record_links did not run on `../../kept-out/run.json` for docs/decisions/0001-planted-withheld.md: the ignore file keeps it outside the tree, which no checkout can vouch for; absent from this machine",
    "check_record_links did not run on `../../kept-out/run.json` for docs/decisions/0001-planted-withheld.md: the ignore file keeps it outside the tree, which no checkout can vouch for; absent from this machine",
)
WITHHELD_COVERED: tuple[str, ...] = ("docs/planted-covered.json", "docs/planted-covered/", "kept-out/run.json")


def prove_reference_points() -> int:
    """Each point of the rules that read a living document's links, its citations of records and the paths it names, read without a run from one page on a desk of the proof's own making, raises its findings at their own lines and no other."""
    failures = 0
    with tempfile.TemporaryDirectory() as scratch, no_other_repository():
        desk = desk_of(scratch, REFERENCE_DESK)
        for name, text, due in REFERENCE_POINTS:
            (desk / REFERENCE_PAGE).write_text(text, encoding="utf-8", newline="\n")
            problems: list[str] = []
            check_references(problems, desk)
            said = [problem.removeprefix(f"{REFERENCE_PAGE}:") for problem in problems]
            if not read_as(said, due):
                failures += broken(f"of {name} the rules for a document's references said {said or 'nothing'}, where {list(due) or 'nothing'} was due")
    return failures


def prove_link_bearers() -> int:
    """Of a desk of the proof's own making where a dead link stands in every kind of file, the audit holds the links of the living documents and of the project's own records and of no other file: a record's dead link is named by the rule for records, a living document's by the rule for references, and an inherited record's, a manifest's as a record and a file's that is no markdown by neither."""
    with tempfile.TemporaryDirectory() as scratch, no_other_repository():
        desk = desk_of(scratch, LINKED_DESK)
        bearers = tuple(rel for rel, _ in link_bearing(desk))
        records: list[str] = []
        check_record_links(records, desk)
        living: list[str] = []
        check_references(living, desk)
    failures = 0
    if bearers != LINK_BEARERS:
        failures += broken(f"the files whose links the audit holds were read as {bearers}, where {LINK_BEARERS} was due")
    if not read_as(records, RECORD_LINKS_DUE):
        failures += broken(f"of the records' dead links the rule said {records or 'nothing'}, where {list(RECORD_LINKS_DUE)} was due")
    if not read_as(living, LIVING_LINKS_DUE):
        failures += broken(f"of the living documents' dead links the rule said {living or 'nothing'}, where {list(LIVING_LINKS_DUE)} was due")
    return failures


def prove_withheld_points() -> int:
    """On a desk of the proof's own making that is a repository of its own, whose ignore file is written with carriage returns and a blank line, a link whose target that file covers is no dead link, in a living document and in a record, and is named as a check not run, present or absent, once for each time it is written and never for an inherited record; a path the file covers is named for nothing and a folder the tree lacks is still named where a document names it with its slash or a claim records it; the folders are told apart when git is asked in one call, and a call git refuses whole, for a path outside the tree, is asked again path by path."""
    with tempfile.TemporaryDirectory() as outer, no_other_repository():
        desk = desk_of(str(Path(outer) / "desk"), WITHHELD_HELD)
        fixture_git(desk, "init", "-q")
        fixture_git(desk, "add", "-A")
        desk_of(str(desk), WITHHELD_LOOSE)
        living: list[str] = []
        check_references(living, desk)
        records: list[str] = []
        check_record_links(records, desk)
        withheld = tuple(withheld_links(desk))
        covered = tuple(sorted(ignored_many(list(WITHHELD_ASKED), desk)))
        none = ignored_many([], desk)
        recorded: list[str] = []
        check_recorded(recorded, "the claim", "one paid run, preserved as `docs/planted-ghost-runs/` and `docs/planted-covered/`.", desk)
    failures = 0
    if not read_as(recorded, ("the claim: recorded evidence names `docs/planted-ghost-runs/`, which the tree does not hold",)):
        failures += broken(f"of a recorded folder the tree lacks and one the ignore file covers the rule said {recorded or 'nothing'}, where the first alone was due")
    if not read_as(living, WITHHELD_LIVING_DUE):
        failures += broken(f"of a guide that names and links what the ignore file covers the rules said {living or 'nothing'}, where {list(WITHHELD_LIVING_DUE)} was due")
    if not read_as(records, WITHHELD_RECORDS_DUE):
        failures += broken(f"of records that link what the ignore file covers the rule said {records or 'nothing'}, where {list(WITHHELD_RECORDS_DUE)} was due")
    if withheld != WITHHELD_LINES:
        failures += broken(f"the links named as not run were {withheld or 'none'}, where {WITHHELD_LINES} was due")
    if covered != WITHHELD_COVERED or none:
        failures += broken(f"asked in one call, the ignore file was read to cover {covered} and, of no path at all, {none or 'nothing'}, where {WITHHELD_COVERED} and nothing were due")
    return failures


# The words of an ignore file, or none where the tree holds no such file, and what the rule for the working-tree
# folders is then due to name as missing, nothing where both stand on lines of their own.
IGNORE_POINTS: tuple[tuple[str, str | None, str], ...] = (
    ("an ignore file that names both folders", ".worktrees/\n.claude/worktrees/\n", ""),
    ("one that names them among other lines, with spaces about them", "build/\n  .worktrees/  \n\n.claude/worktrees/\n*.log\n", ""),
    ("one written with carriage returns", ".worktrees/\r\n.claude/worktrees/\r\n", ""),
    ("one that names the first alone", ".worktrees/\n", ".claude/worktrees/"),
    ("one that names the second alone", ".claude/worktrees/\n", ".worktrees/"),
    ("one that names neither", "build/\n", ".worktrees/, .claude/worktrees/"),
    ("one that names each inside a longer path", "kept/.worktrees/\n.claude/worktrees/old\n", ".worktrees/, .claude/worktrees/"),
    ("no ignore file at all", None, ".worktrees/, .claude/worktrees/"),
)


def prove_ignore_points() -> int:
    """Each point of the rule for the working-tree folders, read without a run from an ignore file of the proof's own making, names exactly the folders that file leaves out, each on a line of its own or not at all."""
    failures = 0
    opening = ".gitignore: a second working tree's directory is ignored before it is created; the Working trees section names .worktrees/ and .claude/worktrees/, missing "
    for name, text, missing in IGNORE_POINTS:
        with tempfile.TemporaryDirectory() as scratch:
            problems: list[str] = []
            check_ignored_working_trees(problems, desk_of(scratch, {".gitignore": text}))
        if problems != ([opening + missing] if missing else []):
            failures += broken(f"of {name} the rule for the working-tree folders said {problems or 'nothing'}, where {missing or 'nothing'} was due as missing")
    return failures


def prove_bare_ledger() -> int:
    """A ledger of invariants that holds no table under the header is named for that, read without a run on a desk of the proof's own making, and a desk with no ledger is held to none."""
    failures = 0
    for text, due in (("# Planted ledger\n\nNo table stands here.\n\n| Claim | Held by |\n| --- | --- |\n", [f"docs/INVARIANTS.md: no table under the header {INVARIANTS_HEADER}"]), (None, [])):
        with tempfile.TemporaryDirectory() as scratch:
            problems: list[str] = []
            advice: list[str] = []
            check_invariants(problems, advice, desk_of(scratch, {"docs/INVARIANTS.md": text}))
        if problems != due or advice:
            failures += broken(f"of a desk whose ledger {'holds no table' if text else 'is not there'} the rule said {problems or 'nothing'} and advised {advice or 'nothing'}, where {due or 'nothing'} was due")
    return failures


def prove_other_root() -> int:
    """The rules that read git's list of this tree's own files say nothing of another root: over a desk of the proof's own making that holds a file of every defect under two names every tree tracks, a workflow pinned by a name that can move, a record named past the cap, an inherited record and no map, each of them is silent, since the files it would read are this tree's and not the desk's."""
    with tempfile.TemporaryDirectory() as scratch, no_other_repository():
        desk = desk_of(scratch, {
            "AGENTS.md": DEFECTS,
            ".github/workflows/planted.yml": f"{WORKFLOW_HEAD}{PIN_LINES[0][0]}\n",
            f"docs/decisions/{sized_name('0001', NAME_CAP + 1)}": "# 0001. Planted\n",
            "docs/inherited/0001-planted-gained.md": "# 0001. Planted\n",
        })
        (desk / "README.md").write_bytes(DEFECTS.encode() + FOREIGN)
        problems: list[str] = []
        advice: list[str] = []
        for check in (check_record_names, check_dispositions, check_em_dashes, check_bare_citations, check_stale_branches, check_invisible, check_encoding, check_capitals, check_upstream_kept, check_rooms, check_action_pins, check_record_immutability):
            check(problems, desk)
        check_docs_below_top(problems, desk, "")
        for advise in (advise_splices, advise_vocabulary, advise_spelling):
            advise(advice, desk)
    if problems or advice:
        return broken(f"of another root the rules that read this tree's own files said {problems[:3] or 'nothing'} and advised {advice[:3] or 'nothing'}, where nothing was due")
    return 0


# The made-up inquiry the next proof runs a copy of this audit over, every file of it added to the index and none
# committed: the living documents, each with its row in the guide, a map and a baseline that give every folder and
# root file a room, the ignore file, the project's own list of terms, which names the one word of the inquiry's
# vocabulary a speller flags, a ledger of invariants with the rows the rule takes, and over them one plant
# for each rule of the inquiry layer, so that a run which leaves one rule out is a line short. The questions file
# asks one question and links four of five claims. The bibliography declares a floor and holds a reviewed work, a
# standard below the floor, a preprint checked years ago and a work with no standing. One claim rests on the
# reviewed work, which the one reading read by its abstract alone; one rests on the standard; two quote one figure
# at one pin with two values, the pin no commit of this history, and the arrow's manifest lists one of them; and
# one, which no question links, cites a work the bibliography lacks. The prose law's document writes a key out of
# the form. Two custom passes that main does not hold yet, on the disk and in no index, ran the same blocks, a
# fourth pass ran no Fold, the guide of a pass gives one type a core the audit does not hold it to, a screening log
# opens its table with another header, and no workflow names the arrow.
INQUIRY_BIBLIOGRAPHY = (
    "# Bibliography\n\nEvidence floor: reviewed\n\n"
    + PLANTED_ENTRY.decode()
    + "- **ab-2019**: Ab. 2019. A planted standard. Source: grey, third tier.\n"
    + "- **ab12019**: Ab, A. 2019. A planted preprint. Source: preprint, checked 2020-01-01.\n"
    + "- **a1999**: A, A. 1999. A planted work with no standing.\n"
)
INQUIRY_CLAIMS: tuple[tuple[str, str, str], ...] = (
    ("0002-planted-below-the-floor", "Supported", "A planted standard says so [ab-2019]."),
    ("0003-planted-figure-first", "Supported", "run at arrows/planted at 0123456789ab.\n\nfigure drift: 5.000"),
    ("0004-planted-figure-second", "Supported", "run at arrows/planted at 0123456789ab.\n\nfigure drift: 6.000"),
)
INQUIRY_UNLINKED = "# 0005. Planted unlinked\n\nStatus: Conjecture\nDate: 2026-01-01\n\n## Claim\n\nIt may hold, as [nobody9999] has it.\n\n## Evidence\n\nNone.\n\n## Threats\n\n- None named.\n"
INQUIRY_MANIFEST = "# Arrow: planted\n\n- **Style**: [Keel](../ARCHITECTURE.md), a planted style.\n- **Serves**: question 1, by a planted run.\n- **Claims resting on it**: 0003-planted-figure-first.md.\n"


def inquiry_project() -> dict[str, bytes]:
    """The made-up inquiry's tracked files."""
    row, manifests = "| [{0}]({0}) | Planted. |\n", "| [docs/arrows/](docs/arrows/) | The manifests. |\n"
    rows = "".join(row.format(rel) for rel in ("docs/PASSES.md", "docs/claims/", "docs/reviews/", "docs/screening/"))
    guide = LIVING_GUIDE.replace(row.format("docs/UPSTREAM.md"), "").replace(manifests, rows + manifests)
    ledger = "# Planted ledger\n\n" + INVARIANTS_HEADER + "\n| --- | --- | --- |\n" + "".join(f"{line}\n" for line, refused in INVARIANT_PLANTS if refused is None)
    linked = ("0001-planted-shallow-claim", "Planted shallow claim"), *((name, "Planted advisory") for name, _, _ in INQUIRY_CLAIMS)
    links = "".join(f"- [Claim {name[:4]}, {title}](claims/{name}.md)\n" for name, title in linked)
    questions = f"# Questions\n\nThe planted aim, and what would answer it.\n\n## Open\n\n### 1. Does the planted thing hold?\n\n{links}"
    spine = {rel: text.encode() for rel, text in living_desk().items() if rel not in PROJECT_LACKS}
    return spine | {
        AUDIT_HOME: Path(__file__).read_bytes(),
        "AGENTS.md": guide.encode(),
        ".gitignore": b".worktrees/\n.claude/worktrees/\n",
        "docs/ARCHITECTURE.md": b"# Planted map\n\nThe tree keeps arrows/, docs/ and scripts/ at its root.\n",
        "docs/BASELINE.md": b"# Planted baseline\n\nThe root keeps `.gitignore` and `.codespellignore`.\n",
        IGNORE_FILE: b"grey\n",
        "docs/QUESTIONS.md": questions.encode(),
        "docs/INVARIANTS.md": ledger.encode(),
        "docs/BIBLIOGRAPHY.md": INQUIRY_BIBLIOGRAPHY.encode(),
        "docs/PROSE.md": b"# Planted\n\nThe prose law writes a key as [Smith2020] here.\n",
        "docs/PASSES.md": menu_guide().replace("| Reading | The works are in hand | Read |", "| Reading | The works are in hand | Read, Fetch |").encode(),
        "docs/claims/0001-planted-shallow-claim.md": SHALLOW_CLAIM.format(num="0001", threats="- None named.").encode(),
        **{f"docs/claims/{name}.md": ADVISORY_BODY.format(num=name[:4], status=status, evidence=evidence).encode() for name, status, evidence in INQUIRY_CLAIMS},
        "docs/claims/0005-planted-unlinked.md": INQUIRY_UNLINKED.encode(),
        "docs/reviews/2026-01-01-planted-logged.md": planted_reading("2026-01-01", "abstract").encode(),
        "docs/reviews/2026-01-04-planted-no-fold.md": planted_reading("2026-01-04", "abstract").replace("- Fold: ran by the agent, the ledger did not move.\n", "").encode(),
        "docs/screening/2026-01-01-planted-log.md": SCREENING_LOG.format(header="| Planted | Id | Work | Decision | Reason |", rows=ONE_PASSED).encode(),
        "arrows/planted/README.md": b"# Planted\n",
        "docs/arrows/planted.md": INQUIRY_MANIFEST.encode(),
    }


def inquiry_unlanded() -> dict[str, bytes]:
    """The made-up inquiry's two custom passes, which stand on the disk in no index and no commit, so main does not hold them yet."""
    custom = planted_custom().replace("- [planted9999] full", "- [planted9999] abstract")
    return {f"docs/reviews/2026-01-0{day}-planted-custom-{name}.md": custom.replace("Date: 2026-01-01", f"Date: 2026-01-0{day}").encode() for day, name in ((2, "first"), (3, "second"))}


def inquiry_due() -> tuple[list[str], list[str]]:
    """What a run over the made-up inquiry is to say, each finding and each advice by the words it opens with, in their order."""
    wanted: list[str] = [
        f"arrows/planted/: {UNNAMED}",
        "docs/BIBLIOGRAPHY.md: [a1999] closes with no standing",
        "docs/PASSES.md: the table gives the reading another core than this audit holds it to, Read",
        "docs/PROSE.md: [Smith2020] reads as a key and is outside the form",
        "docs/arrows/planted.md: does not list 0004-planted-figure-second.md, a current claim pinned to this arrow",
        "docs/claims/0003-planted-figure-first.md: pin 0123456789ab is not a commit in this history",
        "docs/claims/0004-planted-figure-second.md: figure drift at pin 0123456789ab is 6.000, but 0003-planted-figure-first.md quotes 5.000",
        "docs/claims/0004-planted-figure-second.md: pin 0123456789ab is not a commit in this history",
        "docs/claims/0005-planted-unlinked.md: cited key [nobody9999] not in the bibliography",
        "docs/claims/0005-planted-unlinked.md: is linked from no question in docs/QUESTIONS.md",
        "docs/reviews/2026-01-04-planted-no-fold.md: block Fold did not run",
        f"docs/screening/2026-01-01-planted-log.md: a screening log opens its table with {LOG_HEADER}",
    ]
    advised: list[str] = [
        "docs/BIBLIOGRAPHY.md: [ab12019] is a preprint last checked for a published version on 2020-01-01, past the 90-day horizon",
        "docs/INVARIANTS.md:5: held by review alone, so nothing decides it; Planted claim held by review.",
        "docs/claims/0001-planted-shallow-claim.md: Evidence cites [planted9999], read at abstract depth in docs/reviews/2026-01-04-planted-no-fold.md",
        "docs/claims/0002-planted-below-the-floor.md: Evidence cites [ab-2019], standing grey, third tier, below the floor reviewed",
        "docs/reviews/2026-01-02-planted-custom-first.md: runs the custom chain Scope, Read, Checks, Fold, which docs/reviews/2026-01-03-planted-custom-second.md ran as well",
        "docs/reviews/2026-01-03-planted-custom-second.md: runs the custom chain Scope, Read, Checks, Fold, which docs/reviews/2026-01-02-planted-custom-first.md ran as well",
    ]
    return sorted(wanted), sorted(advised)


def inquiry_said() -> tuple[list[str], list[str], str]:
    """What a copy of this audit says over the made-up inquiry, its findings and its advice each in order, and the end of what it printed."""
    with tempfile.TemporaryDirectory() as scratch:
        root = Path(scratch)
        fixture_git(root, "init", "-q")
        fixture_git(root, "config", "core.autocrlf", "false")
        tracked = inquiry_project()
        for rel, data in tracked.items():
            (root / rel).parent.mkdir(parents=True, exist_ok=True)
            (root / rel).write_bytes(data)
        fixture_git(root, "add", "--", *tracked)
        for rel, data in inquiry_unlanded().items():
            (root / rel).write_bytes(data)
        # The interpreter is this one and the script is this file's own copy.
        done = subprocess.run([sys.executable, AUDIT_HOME], cwd=root, env=fixture_env(), capture_output=True, text=True, encoding="utf-8", errors="replace", check=False)
    said = done.stdout.splitlines()
    heads = ("each named with what it needs:", "decides nothing and gates nothing:", "problem(s).")
    found = sorted(line for line in said if line and not line.startswith(" ") and not line.endswith(heads))
    advice = sorted(line.strip() for line in said if line.startswith("  ") and "did not run" not in line)
    return found, advice, (done.stderr or done.stdout).strip()[-200:]


def prove_inquiry_project() -> int:
    """A copy of this audit over a made-up inquiry says of it exactly what is due, every finding and every advice and no other, one for each rule of the inquiry layer, so that a run which leaves a rule out is a line short."""
    found, advice, tail = inquiry_said()
    wanted, advised = inquiry_due()
    if [len(found), len(advice)] == [len(wanted), len(advised)] and all(line.startswith(start) for line, start in zip(found + advice, wanted + advised, strict=True)):
        return 0
    strays = [line for line in found + advice if not any(line.startswith(start) for start in wanted + advised)]
    missed = [start for start in wanted + advised if not any(line.startswith(start) for line in found + advice)]
    return broken(f"of the made-up inquiry the audit said {strays[:3] or tail} beyond what was due and left unsaid {missed[:3]}, in {len(found)} finding(s) and {len(advice)} advice where {len(wanted)} and {len(advised)} were due")


# A question no git answers, asked by the proof of the memory under a subcommand of each kind: its answer is
# nothing, which is an answer the memory keeps like any other, and asking it changes nothing in any tree.
UNANSWERED = "--planted-question-no-git-answers"


def prove_run_memory() -> int:
    """What git answers of history is kept for the life of the process and what it answers of the tree for one run alone: before a run the tree's memory is shut and a question of the tree is asked and not kept, inside a run it is open and holds what is asked there, a run inside a run neither opens nor shuts it, and after the run it is gone; an answer once kept comes back as kept, with git not asked again."""
    kept, tree = ("log", UNANSWERED, ""), ("ls-files", UNANSWERED, "")
    shut = RUN_ANSWERS is None and all(memory_for(command) is HISTORY_ANSWERS for command in ("log", "show", "rev-list", "rev-parse", "ls-tree")) and memory_for("ls-files") is None
    unkept = git("ls-files", UNANSWERED)
    with run_memory():
        inside = RUN_ANSWERS
        opened = inside is not None and inside is not HISTORY_ANSWERS and all(memory_for(command) is inside for command in ("ls-files", "diff", "check-attr", "for-each-ref"))
        with run_memory():
            nested = RUN_ANSWERS is inside
        still = RUN_ANSWERS is inside
        HISTORY_ANSWERS[kept] = "a planted answer"
        try:
            remembered = git("log", UNANSWERED)
            asked = (git("ls-files", UNANSWERED), git("show", UNANSWERED))
            held = inside is not None and tree in inside and ("show", UNANSWERED, "") in HISTORY_ANSWERS
        finally:
            for key in (kept, ("show", UNANSWERED, "")):
                HISTORY_ANSWERS.pop(key, None)
    said = (shut, unkept, opened, nested, still, remembered, asked, held, RUN_ANSWERS is None)
    if said != (True, "", True, True, True, "a planted answer", ("", ""), True, True):
        return broken(f"the memory of git's answers was read as {said}: shut before a run, a tree question unkept there, open inside, unmoved by a run inside it, a kept answer given back, new answers kept where their kind belongs, and gone after, were due")
    return 0


def prove_postponements() -> int:
    """The entry that postpones a re-alignment counts in the Deferred section alone, opening its line as the rule gives it, naming the aligned commit in any spelling of seven to forty characters and going on to a reason, and one that names another commit is named for it."""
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
        (entry.replace("- Re-alignment", "- Planted work, as - Re-alignment"), False),
        (entry.replace(ALIGNED_AT, ALIGNED_AT[:6]), False),
        (entry.replace(ALIGNED_AT, ALIGNED_AT + "0" * 28), True),
        (entry.replace(ALIGNED_AT, ALIGNED_AT + "0" * 29), False),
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
    """A project a day past the horizon is named and one on the horizon's day is not, a postponement in writing answers it and one past another commit is named, a commit spelled anew keeps its first day and one moved to starts a new one, a project older than the rule is counted from the rule's arrival and one the rule has not reached is not counted, a commit no record names is named, each file the style carries verbatim that changed since the alignment is named and no other, but for one an open entry carries, where a word above the open entries carries none, an arrow at its host's commit is left alone, and a project whose commit carries its style's records and no upstream file is named where one that carries neither is not; a project a day past the horizon that keeps no state file is named, since nothing there can postpone; a row of the guide is one the freeze reads where it opens at the margin with a link of words and a path, whatever stands between its last bar and the mark, and not where it opens past the margin or its link lacks words or a path; a commit the upstream file names on disk alone holds the project to nothing yet; a second tree handed to a copy that stands in one of these projects is judged by nothing of that project's own; and no project's run ends in a trace."""
    today = datetime.now(UTC).date()
    said = alignment_findings(today)
    if datetime.now(UTC).date() != today:
        # The day turned while the proof ran, so every age it planted is a day off; the proof starts over.
        return prove_alignment()
    overdue = [f"docs/UPSTREAM.md: aligned at {ALIGNED_AT} for {HORIZON_DAYS + 1} days, past the {HORIZON_DAYS}-day horizon"]
    drifted = ["docs/RULES.md: differs", "docs/inherited/0001-planted.md: was not there", f"{AUDIT_HOME}: differs", "scripts/cut_edition.py: differs", "scripts/save_work.py: differs"]
    unrecorded = [f"docs/UPSTREAM.md: aligned at {ALIGNED_AT}, and {UNRECORDED}"]
    answered = [f"STATE.md:{STATE_CANON.split(chr(10)).index('- Nothing deferred.') + 1}: postpones the re-alignment past {ELSEWHERE}"]
    wanted = {"aged": overdue, "respelled": overdue, "drifted": drifted, "noted": drifted[:1], "unrecorded": unrecorded, "answered": answered, "fileless": [f"docs/UPSTREAM.md: {UPSTREAMLESS}"]}
    wanted |= {"stateless": overdue, "edged": ["docs/TIGHT.md: differs"]}
    failures = 0
    for project in ("aged", "answered", "arrow", "bare", "carried", "drifted", "edged", "fileless", "fresh", "late", "moved", "noted", "postponed", "respelled", "stateless", "uncommitted", "unrecorded", "unruled", "a second tree beside fileless", "a second tree beside unrecorded"):
        found, starts = said.get(project, []), wanted.get(project, [])
        if len(found) != len(starts) or not all(line.startswith(start) for line, start in zip(found, starts, strict=False)):
            failures += broken(f"of the planted project {project} the audit said {found or 'nothing'} of its alignment, where {starts or 'nothing'} was due")
    return failures + prove_postponements()


def free_number(folder: Path, start: int) -> str:
    """The lowest record number from the start that no record in the folder uses, for a plant that must not collide."""
    taken = {p.name[:4] for p in folder.glob("*.md")}
    return next(f"{n:04d}" for n in range(start, 10000) if f"{n:04d}" not in taken)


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
    """A short tree is cut at the pass's own limit and at half its paths' length, a tree whose half reaches that limit at the pass's own alone, and the pass refuses a run longer than its own, one of seven thousand and one characters among them."""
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
    for over in (SPELLING_BATCH + 1, 7001):
        try:
            advise_spelling([], ROOT, over)
        except ValueError:
            continue
        failures += broken(f"a run of {over} characters, longer than the spelling pass allows itself, was taken")
    return failures


# The branch the tree's plants put at main's tip, and the call that takes it back.
STALE_BRANCH = "planted-stale-branch"
STALE_BRANCH_BACK = ("branch", "-D", STALE_BRANCH)


def prove_refused_branch() -> int:
    """Where the planted branch's name is taken, the proof that plants a branch stops in git's words and leaves standing the branch it did not make."""
    if not local_main():
        print("refused branch plant skipped: no local branch named main")
        return 0
    said = refusal("branch", STALE_BRANCH, "main")
    if said:
        raise NotPlanted(said)
    failures = 0
    try:
        if not stops_or_skips(prove_tree_plants):
            failures += broken("the proof that plants a branch judged a branch it could not make")
    finally:
        if refusal("rev-parse", "--verify", "--quiet", f"refs/heads/{STALE_BRANCH}"):
            failures += broken("the proof that plants a branch removed a branch it did not make")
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


# The plants that stand in the tree itself, one firing case for each check, all at once for one run of the whole
# audit. What no folder of a proof's own making can show is that each check is one this tree's own run makes over
# this tree's own files, so that much is shown here and no more: every further point of a rule, and every case a
# rule leaves alone but the few below, is read without a run or in a project of a proof's own making. What a plant
# is due is where it is read, among the findings, the advice or the checks named as not run, or in what a run over
# another folder says, the words, and whether they are due or must stay unsaid.
TreeDue = tuple[str, str, bool]


@contextmanager
def planted_files(files: dict[str, bytes], tracked: bool = False) -> Generator[None]:
    """Files written for the length of the block, each entered in the index where asked, and taken away again with every folder the block built."""
    built: list[Path] = []
    try:
        for rel, data in files.items():
            built += [folder for folder in (ROOT / parent for parent in reversed(Path(rel).parents[:-1])) if not folder.exists()]
            (ROOT / rel).parent.mkdir(parents=True, exist_ok=True)
            (ROOT / rel).write_bytes(data)
            if tracked:
                track(rel)
        yield
    finally:
        for rel in files:
            untrack(rel)
            (ROOT / rel).unlink(missing_ok=True)
        for folder in reversed(built):
            if folder.is_dir() and not any(folder.iterdir()):
                folder.rmdir()


@contextmanager
def borrowed(rel: str, change: Callable[[bytes], bytes], made: bytes | None = None) -> Generator[bool]:
    """A file of the tree's own with its bytes changed for the length of the block and written back as they were; a file the tree lacks is made from the bytes given and taken away again, or left alone where none are given, and the block is told whether the change stands."""
    path = ROOT / rel
    original = path.read_bytes() if path.is_file() else None
    base = original if original is not None else made
    try:
        if base is not None:
            path.write_bytes(change(base))
        yield base is not None
    finally:
        if original is not None:
            path.write_bytes(original)
        elif base is not None:
            path.unlink(missing_ok=True)


def free_numbers(folder: Path, count: int) -> list[str]:
    """The lowest record numbers from 900 that no record in the folder uses, as many as asked, for plants that must collide with no record and with no other plant."""
    taken = {path.name[:4] for path in folder.glob("*.md")} if folder.is_dir() else set()
    return [f"{n:04d}" for n in range(900, 10000) if f"{n:04d}" not in taken][:count]


def tree_claim(number: str, status: str = "Conjecture", claim: str = "x.", evidence: str = "None.") -> bytes:
    """A planted claim with its number, its status, its words and its evidence."""
    return f"# {number}. Planted\n\nStatus: {status}\nDate: 2026-01-01\n\n## Claim\n\n{claim}\n\n## Evidence\n\n{evidence}\n\n## Threats\n\n- None named.\n".encode()


@contextmanager
def tree_document() -> Generator[list[TreeDue]]:
    """A flat document no row registers, with a link that resolves nowhere, a path the tree lacks and a paragraph of eight references."""
    names = ", ".join(f"`planted_{n}`" for n in range(DENSE_PARAGRAPH))
    text = f"# Planted\n\nSee [gone](ghost/none.md) and `docs/ghost-none.md` in passing.\n\nThe planted paragraph names {names} in one breath.\n"
    with planted_files({"docs/PLANTED.md": text.encode()}):
        yield [
            ("finding", "docs/PLANTED.md: not registered in the AGENTS.md index", True),
            ("finding", "docs/PLANTED.md:3: links to ghost/none.md, which does not resolve", True),
            ("finding", "docs/PLANTED.md:3: names `docs/ghost-none.md`, which does not exist", True),
            ("advice", f"docs/PLANTED.md:5: this paragraph names {DENSE_PARAGRAPH} references", True),
        ]


@contextmanager
def tree_records() -> Generator[list[TreeDue]]:
    """Claims and decisions that each break one rule, a status off the list, a number two share, a name past the cap, no question's link, a key the bibliography lacks, a key off the form, a dead link and a spliced clause, beside two claims the rules must take."""
    wrong, twin, long, keyless, shaped, legal, mention = free_numbers(ROOT / "docs/claims", 7)
    dead, spliced = free_numbers(ROOT / "docs/decisions", 2)
    capped = f"docs/claims/{long}-planted-{'n' * (NAME_CAP - 15)}.md"
    record = "# {0}. Planted\n\nStatus: Accepted\nDate: 2026-01-01\n\n## Decision\n\n{1}\n"
    files = {
        f"docs/claims/{wrong}-planted-wrong-status.md": tree_claim(wrong, status="Wrong"),
        f"docs/claims/{twin}-planted-twin-a.md": tree_claim(twin),
        f"docs/claims/{twin}-planted-twin-b.md": tree_claim(twin),
        capped: tree_claim(long),
        f"docs/claims/{keyless}-planted-keyless.md": tree_claim(keyless, claim="It cites [nobody9999] here."),
        f"docs/claims/{shaped}-planted-key-form.md": tree_claim(shaped, claim="It cites [planted9999word] here."),
        f"docs/claims/{legal}-planted-legal.md": tree_claim(legal, status="Superseded by 0002"),
        f"docs/claims/{mention}-planted-legal-mention.md": tree_claim(mention, status="Superseded by 0002", claim="A key written as `[nobody9999]` names the citation form and cites nothing."),
        f"docs/decisions/{dead}-planted-dead-link.md": record.format(dead, "See [gone](../GONE-PLANTED.md) here.").encode(),
        f"docs/decisions/{spliced}-planted-splice.md": record.format(spliced, "The reader found the second defect, which is why: the dot was gone.").encode(),
    }
    with planted_files(files):
        yield [
            ("finding", f"docs/claims/{wrong}-planted-wrong-status.md: no legal Status line", True),
            ("finding", f"share the number {twin}", True),
            ("finding", f"{capped}: filename is {NAME_CAP + 1} characters, the cap is {NAME_CAP}", True),
            ("finding", f"docs/claims/{keyless}-planted-keyless.md: is linked from no question", True),
            ("finding", f"docs/claims/{keyless}-planted-keyless.md: cited key [nobody9999] not in the bibliography", True),
            ("finding", f"docs/claims/{shaped}-planted-key-form.md: [planted9999word] reads as a key", True),
            ("finding", f"docs/decisions/{dead}-planted-dead-link.md:8: links to ../GONE-PLANTED.md, which does not resolve", True),
            ("advice", f"docs/decisions/{spliced}-planted-splice.md:8: the colon after", True),
            ("finding", f"{legal}-planted-legal", False),
            ("finding", f"{mention}-planted-legal-mention", False),
        ]


@contextmanager
def tree_arrow() -> Generator[list[TreeDue]]:
    """An arrow no workflow names, whose manifest names no style, no question and none of the claims pinned to it, one claim recording an artifact the tree lacks at a pin that is no commit, and two quoting one figure at one pin with two values."""
    recorded, first, second = free_numbers(ROOT / "docs/claims", 3)
    pinned = "run at arrows/planted-arrow at 0123456789ab."
    files = {
        "docs/arrows/planted-arrow.md": b"# Arrow: planted-arrow\n",
        f"docs/claims/{recorded}-planted-recorded.md": tree_claim(recorded, "Supported", evidence=f"Recorded: one paid run, preserved as `docs/ghost-artifact.json`.\n\n{pinned}"),
        f"docs/claims/{first}-planted-figure-a.md": tree_claim(first, "Supported", evidence=f"{pinned}\n\nfigure drift: 5.000"),
        f"docs/claims/{second}-planted-figure-b.md": tree_claim(second, "Supported", evidence=f"{pinned}\n\nfigure drift: 6.000"),
    }
    with planted_files({"arrows/planted-arrow/README.md": b"# Planted\n"}, tracked=True), planted_files(files):
        yield [
            ("finding", f"arrows/planted-arrow/: {UNNAMED}", True),
            ("finding", "docs/arrows/planted-arrow.md: names no style", True),
            ("finding", "docs/arrows/planted-arrow.md: Serves names no question by number", True),
            ("finding", f"docs/arrows/planted-arrow.md: does not list {recorded}-planted-recorded.md", True),
            ("finding", f"docs/claims/{recorded}-planted-recorded.md: pin 0123456789ab is not a commit in this history", True),
            ("finding", f"docs/claims/{recorded}-planted-recorded.md: recorded evidence names `docs/ghost-artifact.json`, which the tree does not hold", True),
            ("finding", f"docs/claims/{second}-planted-figure-b.md: figure drift at pin 0123456789ab is 6.000, but {first}-planted-figure-a.md quotes 5.000", True),
        ]


@contextmanager
def tree_tracked() -> Generator[list[TreeDue]]:
    """Files git is told of that the tracked-tree checks name, a folder and a root file with no room, a folder under docs/ with no row, a file there that is no markdown, a file over the dash budget, one with a character no reader sees, one that cites a record by bare number and one with a byte outside UTF-8, beside a file declared generated, which carries the first three and is named for none."""
    declared = "docs/PLANTED-DECLARED.md"
    files = {
        "ROGUE-PLANTED.txt": b"nobody named this\n",
        "stray-planted/note.txt": b"nobody gave this a room\n",
        "docs/planted-legacy/OLD.md": b"# Old\n",
        "docs/planted-diagram.png": b"not a document\n",
        "docs/PLANTED-DASHES.md": "\u2014 \u2014 \u2014\n".encode(),
        "docs/PLANTED-INVISIBLE.md": "a\u200bb\n".encode(),
        "docs/PLANTED-CITED.md": b"# Planted\n\nSee decision 0001 in passing.\n",
        "docs/PLANTED-BYTES.md": b"# Planted\n\nA line.\n" + FOREIGN + b"A last line.\n",
        declared: "\u2014 \u2014 \u2014 \u200b\nWe delve into it here.\n".encode(),
    }
    with borrowed(".gitattributes", lambda data: data + f"\n{declared} linguist-generated\n".encode(), made=b""), planted_files(files, tracked=True):
        yield [
            ("finding", "ROGUE-PLANTED.txt: sits at the root but neither the map nor the baseline names it", True),
            ("finding", "stray-planted/: exists in the tree but has no room", True),
            ("finding", "docs/planted-legacy/OLD.md: docs/planted-legacy/ has no row in the AGENTS.md index", True),
            ("finding", "docs/planted-diagram.png: docs/ holds markdown documents only", True),
            ("finding", f"docs/PLANTED-DASHES.md carries 3 em dashes; the budget is {EM_DASH_BUDGET} per file", True),
            ("finding", "docs/PLANTED-INVISIBLE.md:1: carries U+200B, an invisible character", True),
            ("finding", "docs/PLANTED-CITED.md:3: cites record 0001 by bare number", True),
            ("finding", f"docs/PLANTED-BYTES.md:4: {FOREIGN_BYTE}", True),
            ("finding", f"{declared} carries", False),
            ("finding", f"{declared}:1: carries", False),
            ("advice", f"{declared}:2: inflated vocabulary", False),
        ]


@contextmanager
def tree_workflow() -> Generator[list[TreeDue]]:
    """A workflow whose action is pinned by a name that can move."""
    text = "on: push\njobs:\n  planted:\n    runs-on: ubuntu-latest\n    steps:\n      - uses: actions/checkout@v7\n"
    with planted_files({".github/workflows/PLANTED.yml": text.encode()}):
        yield [("finding", ".github/workflows/PLANTED.yml:6: actions/checkout@v7 is pinned by a name that can move", True)]


@contextmanager
def tree_ignore() -> Generator[list[TreeDue]]:
    """The ignore file without its working-tree lines, and with a folder it withholds, which a claim records an artifact in and a document links into: the first is a finding, and the other two are checks named as not run and never findings."""
    number = free_numbers(ROOT / "docs/claims", 1)[0]
    files = {
        f"docs/claims/{number}-planted-withheld.md": tree_claim(number, "Supported", evidence="Recorded: one paid run, preserved as `planted-withheld/run.json`."),
        "docs/PLANTED-LINKED.md": b"# Planted\n\nSee [the run](../planted-withheld/run.json) kept outside the tree.\n",
    }

    def changed_ignore(data: bytes) -> bytes:
        kept = [line for line in data.decode("utf-8").splitlines() if line.strip() not in WORKING_TREE_DIRS]
        return ("\n".join(kept) + "\n\n# Planted\nplanted-withheld/\n").encode("utf-8")

    with borrowed(".gitignore", changed_ignore) as stands, planted_files(files if stands else {}):
        if not stands:
            print("ignore plants skipped: no .gitignore in this tree")
        yield [
            ("finding", ".gitignore: a second working tree's directory is ignored before it is created", True),
            ("not run", f"check_recorded did not run on `planted-withheld/run.json` for docs/claims/{number}-planted-withheld.md", True),
            ("not run", "check_record_links did not run on `../planted-withheld/run.json` for docs/PLANTED-LINKED.md", True),
            ("finding", "planted-withheld/run.json", False),
        ] if stands else []


@contextmanager
def tree_branch() -> Generator[list[TreeDue]]:
    """A local branch main already holds."""
    if not local_main():
        print("stale branch plant skipped: no local branch named main")
        yield []
        return
    plant_git(("branch", STALE_BRANCH, "main"), STALE_BRANCH_BACK)
    try:
        yield [("finding", f"branch {STALE_BRANCH} is already merged into main", True)]
    finally:
        unplant_git(STALE_BRANCH_BACK)


@contextmanager
def tree_upstream() -> Generator[list[TreeDue]]:
    """An upstream file whose one open entry has no Kind line, in place of the tree's own or where it has none."""
    text = (
        "# Upstream\n\nAligned to Planted at 0123456789ab.\n\nEvery entry is a lead, not a verdict.\n\n## Open\n\n"
        f"### {datetime.now(UTC).date().isoformat()} Planted entry\n\nPin: 0123456789ab\n\n"
        "**What it is.** x.\n\n**How the work surfaced it.** x.\n\n**Why it is believed better.** x.\n\n**Records checked.** None.\n"
    )
    with borrowed("docs/UPSTREAM.md", lambda _: text.encode(), made=b""):
        yield [("finding", "Planted entry: no Kind line", True)]


@contextmanager
def tree_state_file() -> Generator[list[TreeDue]]:
    """The state file with a blocked entry past the horizon, six entries in flight and, where nothing is queued, an entry queued today, which no history has aged and no finding may call long-standing."""
    state = ROOT / "STATE.md"
    text = state.read_bytes().decode("utf-8").replace("\r\n", "\n") if state.is_file() else ""
    today = datetime.now(UTC).date().isoformat()
    six = "".join(f"- Planted in-flight work {n} ({today})\n" for n in range(NOW_CAP + 1))
    plants = [("## Blocked\n", "## Blocked\n\n- Planted stale blocked work (2025-01-01)\n"), ("## Now\n", "## Now\n\n" + six)]
    if any(old not in text for old, _ in plants):
        print("STATE plants skipped: no STATE.md in this tree, or one without the sections the plants stand in")
        yield []
        return
    for old, new in [*plants, ("## Next\n\n- Nothing queued.\n", f"## Next\n\n- Planted queued work, written today ({today})\n")]:
        text = text.replace(old, new, 1)
    with borrowed("STATE.md", lambda _: text.encode("utf-8")):
        yield [
            ("finding", f"against the {HORIZON_DAYS}-day horizon of Blocked", True),
            ("finding", f"entries against the cap of {NOW_CAP}", True),
            ("finding", "has stood unchanged", False),
        ]


@contextmanager
def tree_record_edit() -> Generator[list[TreeDue]]:
    """A line added to an accepted record the last commit holds."""
    record = accepted_record()
    if record is None:
        print("immutability plant skipped: the last commit holds no accepted record of this project's own to plant on")
        yield []
        return
    with borrowed(f"docs/decisions/{record.name}", lambda data: data + b"\nplanted body edit\n"):
        yield [("finding", f"docs/decisions/{record.name}: edited beyond its Status line in the working tree", True)]


@contextmanager
def tree_passes() -> Generator[list[TreeDue]]:
    """A counted pass whose log excludes a record without a reason, a pass with no Date line, a well-formed pass, a work read at abstract depth under a supported claim, two custom passes that ran the same blocks, and in the bibliography a retracted work under a supported claim, a preprint checked long ago and an entry with no standing."""
    shallow, retracted = free_numbers(ROOT / "docs/claims", 2)
    entries = PLANTED_SEED + (
        b"- **planted7777**: Planted, P. 7777. A work withdrawn after it was entered. Source: retracted, noticed 2026-01-01.\n"
        b"- **planted6666**: Planted, P. 6666. A preprint checked long ago. Source: preprint, checked 2020-01-01.\n"
        b"- **planted5555**: Planted, P. 5555. A work entered with no standing.\n"
    )
    reviews = "docs/reviews/2026-01-01-planted-"
    files = {
        f"{reviews}no-date.md": REVIEW_TEMPLATE.replace("Date: 2026-01-01\n", "").encode(),
        f"{reviews}legal-pass.md": REVIEW_TEMPLATE.encode(),
        f"{reviews}shallow-pass.md": planted_reading("2026-01-01", "abstract").replace("planted9999", "planted8888").encode(),
        f"{reviews}first-custom.md": planted_custom().encode(),
        f"{reviews}second-custom.md": planted_custom().encode(),
        f"docs/claims/{shallow}-planted-shallow-claim.md": SHALLOW_CLAIM.format(num=shallow, threats="- None named.").replace("planted9999", "planted8888").encode(),
        f"docs/claims/{retracted}-planted-retracted-claim.md": SHALLOW_CLAIM.format(num=retracted, threats="- None named.").replace("planted9999", "planted7777").encode(),
    }
    with planted_logs() as (review, log), borrowed("docs/BIBLIOGRAPHY.md", lambda data: data + entries), planted_files(files):
        review.write_text(COUNTED_TEMPLATE, encoding="utf-8")
        log.write_text(SCREENING_LOG.format(header=LOG_HEADER, rows=ONE_PASSED + "| abstract | 10.2/planted | Planted 9998 | excluded |  |\n"), encoding="utf-8")
        yield [
            ("finding", "excludes a record without a reason", True),
            ("finding", f"{reviews}no-date.md: no Date line", True),
            ("finding", "planted-legal-pass", False),
            ("advice", f"docs/claims/{shallow}-planted-shallow-claim.md: Evidence cites [planted8888], read at abstract depth in {reviews}shallow-pass.md", True),
            ("advice", f"{reviews}first-custom.md: runs the custom chain", True),
            ("advice", f"{reviews}second-custom.md: runs the custom chain", True),
            ("advice", f"docs/claims/{retracted}-planted-retracted-claim.md: Evidence cites [planted7777], retracted since it was entered", True),
            ("advice", "[planted6666]", True),
            ("finding", "[planted5555] closes with no standing", True),
        ]


@contextmanager
def tree_menu() -> Generator[list[TreeDue]]:
    """The guide of a pass with a type in its table that the audit does not know."""
    row = "| Browse | Nothing fits | Read | What it likes |\n| Custom |"
    with borrowed("docs/PASSES.md", lambda data: changed(data.decode("utf-8"), ("| Custom |", row)).encode("utf-8")) as stands:
        if not stands:
            print("menu plant skipped: no docs/PASSES.md in this tree")
        yield [("finding", "the table of types lists browse, a type this audit does not know", True)] if stands else []


@contextmanager
def tree_questions() -> Generator[list[TreeDue]]:
    """A question appended to the questions file out of count."""
    asked = asked_questions(ROOT)
    plant = f"\n\n### {(asked[-1] if asked else 0) + 8}. A planted question?\n\n- Not yet conjectured.\n"
    with borrowed(QUESTIONS_FILE, lambda data: data.rstrip(b"\n") + plant.encode()) as stands:
        if not stands:
            print("questions plant skipped: no questions file in this tree")
        yield [("finding", "count from 1 without a gap", True)] if stands else []


@contextmanager
def tree_ledger() -> Generator[list[TreeDue]]:
    """A row of the ledger of invariants whose holder git does not track."""
    ledger = ROOT / "docs/INVARIANTS.md"
    lines = ledger.read_text(encoding="utf-8", errors="replace").split("\n") if ledger.is_file() else []
    if INVARIANTS_HEADER not in lines:
        print("ledger plant skipped: no table of invariants in this tree")
        yield []
        return
    at = lines.index(INVARIANTS_HEADER) + 2
    planted = [*lines[:at], "| Planted claim with a ghost holder. | `docs/GHOST-PLANTED.md` | listed cases |", *lines[at:]]
    with borrowed("docs/INVARIANTS.md", lambda _: "\n".join(planted).encode("utf-8")):
        yield [("finding", f"docs/INVARIANTS.md:{at + 1}: holder docs/GHOST-PLANTED.md is not a tracked file", True)]


@contextmanager
def tree_copy() -> Generator[list[TreeDue]]:
    """A record in the inherited folder and its body again under a number of the project's own; where the last commit holds that folder, the first is also one a re-alignment gained that no record cites."""
    gained = free_number(ROOT / "docs/inherited", 1)
    own = free_numbers(ROOT / "docs/decisions", 1)[0]
    body = "\n\nStatus: Accepted\nDate: 2026-01-01\n\n## Decision\n\nPlanted twice.\n"
    files = {
        f"docs/inherited/{gained}-planted-template.md": (f"# {gained}. Planted template" + body).encode(),
        f"docs/decisions/{own}-planted-template.md": (f"# {own}. Planted template" + body.replace("Status: Accepted", "Status: Superseded by 0999")).encode(),
    }
    stood = bool(git("ls-tree", "-r", "--name-only", "HEAD", "--", "docs/inherited"))
    if not stood:
        print("disposition plant skipped: the last commit holds no inherited folder, so no record can be one a re-alignment gained")
    with planted_files(files):
        yield [
            ("finding", f"docs/decisions/{own}-planted-template.md: is the template's record docs/inherited/{gained}-planted-template.md", True),
            *([("finding", f"docs/inherited/{gained}-planted-template.md: gained by a re-alignment", True)] if stood else []),
        ]


@contextmanager
def tree_guide() -> Generator[list[TreeDue]]:
    """A banned word on a last line appended to the guide. It enters last, since a plant that gave the guide's index a row after it would move its line."""
    with borrowed("AGENTS.md", lambda data: data + b"\nWe delve into it here.\n") as stands:
        line = (ROOT / "AGENTS.md").read_bytes().count(b"\n") if stands else 0
        yield [("advice", f"AGENTS.md:{line}: inflated vocabulary or weasel attribution, 'delve'", True)] if stands else []


@contextmanager
def tree_elsewhere() -> Generator[list[TreeDue]]:
    """Nothing planted: what a run over an empty folder must not say while the plants above stand in the tree, since a rule that reads this tree's own files is silent of every other folder."""
    yield [("another folder", "lanted", False), ("another folder", "LANTED", False), ("another folder", "edited beyond its Status line", False)]


TREE_PLANTS: tuple[Callable[[], contextlib.AbstractContextManager[list[TreeDue]]], ...] = (
    tree_document,
    tree_records,
    tree_arrow,
    tree_tracked,
    tree_workflow,
    tree_ignore,
    tree_branch,
    tree_upstream,
    tree_state_file,
    tree_record_edit,
    tree_passes,
    tree_menu,
    tree_questions,
    tree_ledger,
    tree_copy,
    tree_guide,
    tree_elsewhere,
)


def tree_said() -> tuple[list[tuple[str, TreeDue]], dict[str, list[str]]]:
    """Every plant's dues, each under its plant's name, and what one run of the whole audit says with all of them standing, its findings, its advice and the checks it names as not run, beside what a run over an empty folder says meanwhile."""
    with contextlib.ExitStack() as stack:
        due = [(plant.__name__, one) for plant in TREE_PLANTS for one in stack.enter_context(plant())]
        with run_memory():
            problems, advice = run(ROOT)
            said = {"finding": problems, "advice": advice, "not run": unrun_checks(ROOT)}
        with tempfile.TemporaryDirectory() as scratch:
            said["another folder"] = [line for lines in run(Path(scratch)) for line in lines]
    return due, said


def prove_tree_plants() -> int:
    """With one plant for each check standing in the tree itself, all at once, one run of the whole audit raises every finding and every advice the plants are due and names the checks a withheld path keeps from running, and it raises none of what the few legal plants among them must not; a run over an empty folder meanwhile says nothing of any plant; every plant leaves and every borrowed file comes back byte for byte."""
    due, said = tree_said()
    among = {"finding": "the findings", "advice": "the advice", "not run": "the checks named as not run", "another folder": "what a run over an empty folder says"}
    failures = 0
    for name, (where, words, wanted) in due:
        if any(words in line for line in said[where]) != wanted:
            failures += broken(f"with every plant standing in the tree, {words!r} was {'not said' if wanted else 'said'} among {among[where]}, against what {name} is due")
    return failures


# The proofs that plant in the index, each of which an index git cannot write must stop before the audit runs.
INDEX_PROOFS = (
    prove_tree_plants,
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
    """A proof git kept from planting is named once with git's refusal and counted apart from the rules that did not fire, no proof runs after the first that fails or is refused where the first alone is asked for, and the last lines say every rule fires only when nothing is broken, unproven or still planted."""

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
    ran: list[str] = []

    def counted(name: str, count: int) -> Callable[[], int]:
        def proof() -> int:
            ran.append(name)
            return count

        return proof

    with redirect_stdout(io.StringIO()):
        stopped = (run_proofs((counted("sound", 0), counted("broken", 2), counted("after", 1)), first=True), run_proofs((refused_proof, counted("after a refusal", 1)), first=True))
    if stopped != ((2, 0), (0, 1)) or ran != ["sound", "broken"]:
        failures += broken(f"asked for the first proof that fails alone, the proofs that ran were {ran} and they counted {stopped}")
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


def run_proofs(proofs: tuple[Callable[[], int], ...], first: bool = False) -> tuple[int, int]:
    """The rules that did not fire and the proofs git kept from running, each of those named with git's refusal and never counted as a broken rule; asked for the first alone, no proof runs after one that failed or was kept from running."""
    failures = unproven = 0
    for proof in proofs:
        if first and (failures or unproven):
            break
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
    # The proofs that cost least stand first, so a run asked for the first that fails finds it soon.
    proofs = (
        prove_refusal_words,
        prove_kept_refusal,
        prove_proof_count,
        prove_unrun_proofs,
        prove_plant_folders,
        prove_pass_points,
        prove_menu_points,
        prove_ledger_points,
        prove_source_points,
        prove_manifest_reads,
        prove_recorded_lines,
        prove_shallow_points,
        prove_custom_points,
        prove_linked_artifact,
        prove_splice_points,
        prove_form_points,
        prove_run_memory,
        prove_ignore_points,
        prove_bare_ledger,
        prove_other_root,
        prove_link_bearers,
        prove_withheld_points,
        prove_entry_leaks,
        prove_upstream_points,
        prove_capitals,
        prove_key_form,
        prove_spelling_batches,
        prove_reach_limits,
        prove_landed_choice,
        prove_edition_halves,
        prove_living_points,
        prove_empty_tree,
        prove_arrow_points,
        prove_screening_points,
        prove_review_folder,
        prove_recorded_points,
        prove_reference_points,
        prove_spelling_plant,
        prove_refused_index,
        prove_state_points,
        prove_folder_named_as_file,
        prove_refused_branch,
        prove_plant_round_trip,
        prove_custom_history,
        prove_workflow_names,
        prove_red_exit,
        prove_rule_arrivals,
        prove_planted_project,
        prove_branch_edges,
        prove_inquiry_project,
        prove_anchors,
        prove_pinned_history,
        prove_unlanded_advice,
        prove_plain_locale,
        prove_tree_plants,
        prove_record_history,
        prove_queue_firing,
        prove_alignment,
        prove_clean_project,
    )
    failures, unproven = run_proofs(proofs, "--first" in sys.argv)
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
