# Loft Agent Guide

Loft is a strict, AI-ready template for the design of a physical thing, kept as text and checked by programs, demonstrated on an active filter and the printed case that holds its board. It is a style template and living blueprint rather than a finished product, so some gaps are intentional and must not be "fixed" unprompted. Here those are the suites, which demonstrate the test shape rather than covering the surface, and the design, which leaves out the board's layout, a strength analysis of the case, the case's lid and every bought part's own model, so the amplifier is a one-pole model of the demo's own. The permanent gaps are the ones named here; anything temporary appears in STATE.md. This guide, [docs/RULES.md](docs/RULES.md), [docs/DESIGN.md](docs/DESIGN.md), [docs/CONDUCT.md](docs/CONDUCT.md) and [docs/LANDING.md](docs/LANDING.md) are read to their ends before any work, and so are the rulebook, the gate, the state file, the map, the invariants ledger, the baseline and the three ledgers at the root where the work touches what they govern; a document is read whole, never by its first and last lines, and the index below names every other document and when it is read.

## Documentation index

This is the single index of the project's technical documentation. A document that is not listed here does not exist as far as this project is concerned: when you create a document, register it here in the same change; when you remove one, delist it here.

| Document | What it is and when to read it |
| --- | --- |
| [README.md](README.md) | Human-facing overview: philosophy, structure, and setup. |
| [STATE.md](STATE.md) | Living project state (Now / Next / Deferred / Blocked). Read first, always. |
| [docs/RULES.md](docs/RULES.md) | The hard rules of the tree, what its code, checks and records must satisfy. Frozen; do not edit. Read whole before any work. |
| [docs/DESIGN.md](docs/DESIGN.md) | The rules of design, the six things fixed in every design and the three left free, with the form of each ledger. Frozen; do not edit. Read whole before any work. |
| [docs/CONDUCT.md](docs/CONDUCT.md) | The hard rules of conduct, how a worker reads, writes, pauses and speaks in this tree. Frozen; do not edit. Read whole before any work. |
| [docs/LANDING.md](docs/LANDING.md) | The hard rules of landing, how a change travels from its branch to main. Frozen; do not edit. Read whole before any work. |
| [docs/GATE.md](docs/GATE.md) | The delivery gate, the closed list a change is weighed against before it is delivered. Frozen; do not edit. Read before delivering any change. |
| [docs/ADOPTION.md](docs/ADOPTION.md) | Adopting this style, how an existing repository comes under the law and how a child re-aligns. Frozen; do not edit. Read when adopting or re-aligning. |
| [docs/REPORTING.md](docs/REPORTING.md) | The upstream report, what a project sends its template, in what shape, what it leaves unsaid, and how an entry is resolved. Frozen; do not edit. Read before writing or sending an upstream entry. |
| [docs/EDITIONS.md](docs/EDITIONS.md) | Editions, the tiers a project is published at and the two versions of a tier, with the style named or not. Frozen; do not edit. Read before any part of the project is made public. |
| [docs/WRITEUPS.md](docs/WRITEUPS.md) | Writing the work up for a reader outside it, the types a report is asked for by, what each holds, the target it is written to and who judges it. Frozen; do not edit. Read whole before writing a progress report, a decision brief, a technical report or a proposal. |
| [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) | The annotated map of the whole template. Read before any structural change. |
| [docs/INVARIANTS.md](docs/INVARIANTS.md) | What must stay true about the bench that measures the design, one row per claim with the holder that refuses a violation and the rung that says what its green is worth; what must stay true about the design itself is the brief's. Read before changing what the product promises; a change to a claim changes its row. |
| [docs/CHAIN.md](docs/CHAIN.md) | The plan, the steps and checks this design runs from its brief to the maker's package, each with where it lives here or why it is left out. Read before adding a step or a check, and rewritten as the work decides. |
| [docs/FIELDS.md](docs/FIELDS.md) | The fields the family's treasury holds a chain for, each with the file it stands in. Frozen; do not edit. Read when starting a design, to find the chain a plan is copied from. |
| [docs/CONVENTIONS.md](docs/CONVENTIONS.md) | The documentation rulebook's core: document species, the spine, the index contract, naming and code-level documentation; its parts are the rows below. Frozen; do not edit. Read before writing or changing any documentation. |
| [docs/LIVING.md](docs/LIVING.md) | The rulebook's rules for living documents and the invariants ledger. Frozen; do not edit. Read before writing or changing a living document. |
| [docs/RECORDS.md](docs/RECORDS.md) | The rulebook's rules for decision records. Frozen; do not edit. Read before writing a record. |
| [docs/PROSE.md](docs/PROSE.md) | The prose law, the rulebook's rules for every tracked byte of prose. Frozen; do not edit. Read before writing prose. |
| [docs/BASELINE.md](docs/BASELINE.md) | The repository baseline: always-present files, never-tracked files, and their modification rules. Read before adding, removing, or reshaping root-level or dot files. |
| [docs/decisions/](docs/decisions/) | Immutable decision records holding the project's "why". Read the relevant record before revisiting a settled topic; never edit an accepted record beyond its status line and a dead link's target. |

There are no assistant-specific instruction files. Every assistant reads this file directly. If a tool genuinely cannot read AGENTS.md, give it a one-line shim that imports or points to this file and nothing more.

## Commands

- Install (editable): `pip install -e ".[cad]"` (Python 3.14+; add the tooling with `pip install --group dev`; the circuit simulator, ngspice, is a program and no Python package, installed from the system's package manager or from the conda-forge channel; every design tool is installed at the version `tools.toml` names for it, since a check whose tool is another version reports not run; if an import fails after the tree moves, check where the editable install points with `pip list` before debugging code)
- Measure the design: `loft measure` or `python -m loft measure`; `loft package <folder>` writes the maker's files alone, with no check run and no manifest, and a release is cut by the release tool below
- Test: `pytest --every-tool` (the unit suites, then every design check twice, on the design as drawn and on its planted break; plain `pytest` reports a check whose tool is missing as not run, which serves work in progress and never a delivery)
- Lint: `ruff check . && lint-imports` (ruff checks style, docstring presence, and the function-shape limits; import-linter checks the Dependency Rule)
- Type-check: `mypy src tests scripts` (strict mode is configured in `pyproject.toml`)
- Docs: `python scripts/audit_docs.py && python scripts/audit_design.py` (the living documents against the tree and the calendar, then the design's three ledgers against the six rules)
- Prove the audits themselves: `python scripts/audit_docs.py --selftest`, `python scripts/audit_design.py --selftest` and `python scripts/design_harness.py --selftest` (every rule against a planted defect, because a check that never fires and a check that cannot fire look identical; `--first` stops the docs audit's at the first proof that fails)
- Accept a measured value: `pytest tests/design --accept "<reason>"` (appends every value the run measured that is new or has moved to `measures.toml`, with the reason; no tool reads the reason, so that it is true is the writer's to answer for)
- Cut a release: `python scripts/cut_release.py cut <destination>`, then `python scripts/cut_release.py sign <destination> --name <record-name> --approved-by "<person>"` once a person has approved the package (the first names the release record and the second the person who approved; the person's name is theirs to give, and no agent writes it on its own; `--selftest` proves the tool)
- Cut an edition: `python scripts/cut_edition.py hand-made <destination>` (the tree a public repository receives, at a tier and in a version the editions document defines; `--silent` cuts the version that names nothing of the style)
- Prove the edition tool: `python scripts/cut_edition.py --selftest` (every tier and version cut from a project of the tool's own making)
- Save unfinished work: `python scripts/save_work.py "<what is done and what comes next>"` (the whole tree as it stands, pushed to a branch of its own that never lands; with no words, how the tree stands against its last save; `--resume <save>` brings one back, `--take <save>` another session's, and `--drop` ends this tree's own; [docs/LANDING.md](docs/LANDING.md) says when)
- Prove the save tool: `python scripts/save_work.py --selftest` (work saved, lost and brought back between machines of the tool's own making)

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
