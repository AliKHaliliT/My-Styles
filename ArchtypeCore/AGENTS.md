# ArchetypeCore Agent Guide

ArchetypeCore is a strict, AI-ready Clean Architecture template for FastAPI servers, demonstrated on a VPN (WireGuard) control-plane domain. It is a style template and living blueprint rather than a production deployment, so some gaps are intentional and must not be "fixed" unprompted. Here those are the suites, which demonstrate the test shape rather than covering the surface, and the `engines/` directory, which stays deliberately empty because a style is not a product (its own README carries the rules for filling it). The permanent gaps are the ones named here; anything temporary appears in STATE.md. This guide, [docs/RULES.md](docs/RULES.md), [docs/CONDUCT.md](docs/CONDUCT.md) and [docs/LANDING.md](docs/LANDING.md) are read to their ends before any work, and so are the rulebook, the gate, the state file, the map, the ledger and the baseline where the work touches what they govern; a document is read whole, never by its first and last lines, and the index below names every other document and when it is read.

## Documentation index

This is the single index of the project's technical documentation. A document that is not listed here does not exist as far as this project is concerned: when you create a document, register it here in the same change; when you remove one, delist it here.

| Document | What it is and when to read it |
| --- | --- |
| [README.md](README.md) | Human-facing overview: philosophy, structure, and setup. |
| [STATE.md](STATE.md) | Living project state (Now / Next / Deferred / Blocked). Read first, always. |
| [docs/RULES.md](docs/RULES.md) | The hard rules of the tree, what its code, checks and records must satisfy. Frozen; do not edit. Read whole before any work. |
| [docs/CONDUCT.md](docs/CONDUCT.md) | The hard rules of conduct, how a worker reads, writes, pauses and speaks in this tree. Frozen; do not edit. Read whole before any work. |
| [docs/LANDING.md](docs/LANDING.md) | The hard rules of landing, how a change travels from its branch to main. Frozen; do not edit. Read whole before any work. |
| [docs/GATE.md](docs/GATE.md) | The delivery gate, the closed list a change is weighed against before it is delivered. Frozen; do not edit. Read before delivering any change. |
| [docs/ADOPTION.md](docs/ADOPTION.md) | Adopting this style, how an existing repository comes under the law and how a child re-aligns. Frozen; do not edit. Read when adopting or re-aligning. |
| [docs/REPORTING.md](docs/REPORTING.md) | The upstream report, what a project sends its template, in what shape, what it leaves unsaid, and how an entry is resolved. Frozen; do not edit. Read before writing or sending an upstream entry. |
| [docs/EDITIONS.md](docs/EDITIONS.md) | Editions, the tiers a project is published at and the two versions of a tier, with the style named or not. Frozen; do not edit. Read before any part of the project is made public. |
| [docs/WRITEUPS.md](docs/WRITEUPS.md) | Writing the work up for a reader outside it, the types a report is asked for by, what each holds, the target it is written to and who judges it. Frozen; do not edit. Read whole before writing a progress report, a decision brief, a technical report or a proposal. |
| [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) | The annotated map of the whole template. Read before any structural change. |
| [docs/INVARIANTS.md](docs/INVARIANTS.md) | What must stay true about the server, one row per claim with the holder that refuses a violation and the rung that says what its green is worth. Read before changing what the product promises; a change to a claim changes its row. |
| [docs/CONVENTIONS.md](docs/CONVENTIONS.md) | The documentation rulebook's core: document species, the spine, the index contract, naming and code-level documentation; its parts are the rows below. Frozen; do not edit. Read before writing or changing any documentation. |
| [docs/LIVING.md](docs/LIVING.md) | The rulebook's rules for living documents and the invariants ledger. Frozen; do not edit. Read before writing or changing a living document. |
| [docs/RECORDS.md](docs/RECORDS.md) | The rulebook's rules for decision records. Frozen; do not edit. Read before writing a record. |
| [docs/PROSE.md](docs/PROSE.md) | The prose law, the rulebook's rules for every tracked byte of prose. Frozen; do not edit. Read before writing prose. |
| [docs/BASELINE.md](docs/BASELINE.md) | The repository baseline: always-present files, never-tracked files, and their modification rules. Read before adding, removing, or reshaping root-level or dot files. |
| [docs/decisions/](docs/decisions/) | Immutable decision records holding the project's "why". Read the relevant record before revisiting a settled topic; never edit an accepted record beyond its status line and a dead link's target. |
| [engines/README.md](engines/README.md) | What engines are, why they live outside `app/`, and the rules for adding one. |

There are no assistant-specific instruction files. Every assistant reads this file directly. If a tool genuinely cannot read AGENTS.md, give it a one-line shim that imports or points to this file and nothing more.

## Commands

- Install: `pip install -r requirements.txt` (Python 3.14+; add the tooling with `pip install -r requirements-dev.txt`)
- Run: `uvicorn main:app --reload`
- Test: `pytest`
- Test one share: `pytest --share 2/3` (the second of three shares of the suite's files; the shares together hold every file once, so every case runs in exactly one share; each of the workflow's test jobs runs one share, and the map's testing section says when a project adds one)
- Lint: `ruff check . && lint-imports` (ruff checks style, docstring presence, and the function-shape limits; import-linter checks the Dependency Rule)
- Type-check: `mypy app main.py db scripts tests`
- Docs: `python scripts/audit_docs.py` (the living documents against the tree and the calendar)
- Prove the audit itself: `python scripts/audit_docs.py --selftest` (every rule against a planted defect, because a check that never fires and a check that cannot fire look identical; `--first` stops at the first proof that fails)
- Cut an edition: `python scripts/cut_edition.py hand-made <destination>` (the tree a public repository receives, at a tier and in a version the editions document defines; `--silent` cuts the version that names nothing of the style)
- Prove the edition tool: `python scripts/cut_edition.py --selftest` (every tier and version cut from a project of the tool's own making)
- Save unfinished work: `python scripts/save_work.py "<what is done and what comes next>"` (the whole tree as it stands, pushed to a branch of its own that never lands; with no words, how the tree stands against its last save; `--resume <save>` brings one back, `--take <save>` another session's, and `--drop` ends this tree's own; [docs/LANDING.md](docs/LANDING.md) says when)
- Prove the save tool: `python scripts/save_work.py --selftest` (work saved, lost and brought back between machines of the tool's own making)
- Migrate: `alembic upgrade head`
- Generate a migration: `alembic revision --autogenerate -m "what changed"` (the post-write hook in `alembic.ini` runs ruff's fix over the file Alembic writes, so the revision lands in the gate's shape; ruff comes with the dev requirements)
- Docker: `docker-compose up --build -d`

The checks report at two levels. A failure is a verdict, it stops the
command, and it means a rule the tool fully decides has been broken. A warning is
advice, it leaves the exit status clean, and it comes from a check that cannot
decide its own question and so is not allowed to gate. Advice is not noise and
not optional reading. Every warning is looked at and then either fixed or
dismissed in writing in the commit message of the change that produced it, so
the judgment outlives the run that asked for it, and a warning is never
silenced with a suppression comment to make a run look clean. A finding
printed on every run by design, like a review row of the invariants ledger,
was answered by the record that made it so and needs no repetition. The advisory checks here are the credential heuristics, run as `ruff check --select S105,S106 .`, which read any suggestive string as a possible secret and are wrong often enough that they cannot be a gate, the dependency audit, `pip-audit -r` over the packages the install took from the index, as the workflow's step lists them, so that no name of a package kept in a folder is sent out, whose verdict follows the advisories the index has published by the day it runs and so changes with no change to the tree, which is why it advises and a finding is review's to fix or dismiss in writing, the docs audit's vocabulary advisory, which reads an honest domain term the same as a tell and so advises for review, its spelling advisory, which runs where codespell is installed over the files git tracks and no other, reads the project's own terms from `.codespellignore`, and names itself as not run elsewhere, and its form advisory, which counts the references a prose paragraph names and cannot tell an enumeration from an argument, so it advises a list or a table and gates nothing. Its splice advisory names a colon that opens a lowercase clause in a record main does not hold yet, because a list colon and a spliced one look alike to a machine, and it falls silent once the record has landed, since a defect found in a merged record stays. A check the tree gave nothing to run is named as not run, with what it needs, so a clean verdict never hides a check that never looked.
