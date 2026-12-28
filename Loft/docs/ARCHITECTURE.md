# Architecture

This project follows a strict Hexagonal Architecture (Ports and Adapters), adapted to the shape of a design kept as text, and enforcing Clean Architecture's Dependency Rule throughout. The design itself is no code. It is the text files under `design/`, held to its requirements by the three ledgers at the root, and the package under `src/` is the bench that measures it. The domain holds what the design is and what can be asked of a tool, the services derive every measure, and every tool sits behind a port, so that one program is exchanged for another by writing an adapter; the reasoning is recorded in [decision 0003, Build the seat from the package seat's bytes](decisions/0003-build-the-seat-from-the-package-seat-s-bytes.md). The core (`domain` and `services`) is completely isolated from the public surface (`facade`) and the concrete implementations (`adapters`).

Two layout conventions hold throughout the package. First, every directory contains either subpackages or modules, never a mix; the package root is the sole exception, because Python requires `__init__.py`, `__main__.py`, and the PEP 561 `py.typed` marker to live there beside the layer packages. Second, an `__init__.py` appears only where it does real work (re-exporting a subpackage's public names), so the grouping directories are bare [namespace packages](https://peps.python.org/pep-0420/) with no `__init__.py` at all. A bare grouping directory below a door is named as an import-linter root of its own, as the layers are, because the graph reader walks a bare root whole and sees a door's subdirectories only through their own doors.

A `translators/` package marks a layer boundary. In `facade/` it holds the outbound bridge that carries domain measures into the public report schemas; there is no inbound counterpart, because the bench is given a folder and reads the design from it. A leaf adapter's own translation (the simulator's deck and table, the kernel's solids and probes) instead lives as plain modules beside it, `domain_to_provider.py` for what the tool is given and `provider_to_domain.py` for what is read back, never in a nested `translators/` folder.

```text
my_design/
├── AGENTS.md                   # Agent entry point and the single documentation index
├── brief.toml                  # The requirements: numbers, test, tools, planted break, what a pass does not show
├── measures.toml               # The ledger of accepted measures, appended to and never edited
├── tools.toml                  # The ledger of tools with their versions, and the release commands
├── pyproject.toml              # PEP 621 metadata, build backend, extras, entry points, tool config
├── README.md                   # Project documentation and setup guide
├── STATE.md                    # Living project state (Now / Next / Deferred / Blocked)
│
├── design/                     # The design itself, in text (the demo: a filter, its board's outline, its case)
│
├── build/                      # What tools derive from the design; never tracked
│
├── docs/                       # Technical documentation for maintainers and agents (indexed in AGENTS.md)
│   ├── ARCHITECTURE.md         # This file; the annotated map of the template
│   ├── BASELINE.md             # The repository baseline (always-present files and their rules)
│   ├── CHAIN.md                # The plan: this design's steps and checks, each with where it lives
│   ├── CONVENTIONS.md          # The documentation rulebook (frozen; do not edit)
│   ├── DESIGN.md               # The rules of design: six fixed, three free (frozen; do not edit)
│   ├── FIELDS.md               # The fields the treasury holds a chain for (frozen; do not edit)
│   ├── LIVING.md               # The rulebook's rules for living documents (frozen; do not edit)
│   ├── RECORDS.md              # The rulebook's rules for records (frozen; do not edit)
│   ├── PROSE.md                # The prose law (frozen; do not edit)
│   ├── INVARIANTS.md           # What must stay true about the bench, each claim with its holder and rung
│   ├── decisions/              # Immutable decision records; the project's "why" log
│   └── releases/               # Immutable release records, one for each package a person approved
│
├── edition/                    # What the project's editions need of their own (docs/EDITIONS.md)
│   ├── withheld.txt            # What the workshop keeps back beyond the style's own list: the design audit and the release tool
│   └── overlay/                # Files the public receives in another form, the plain workflow first
│
├── local_util_resources/       # Internal development and repository management scripts
│
├── scripts/                    # Tracked repository tooling that ships with the template
│   ├── audit_docs.py           # The docs audit; the first half of the gate's Docs command
│   ├── audit_design.py         # The design audit; the three ledgers against the six rules
│   ├── design_harness.py       # The harness; holds every design check to the brief while it runs
│   ├── cut_release.py          # The release tool; cuts the maker's package and writes its record
│   ├── cut_edition.py          # The edition tool; cuts the tree a public repository receives
│   └── save_work.py            # The save tool; keeps unfinished work where it outlives the machine
│
├── src/                        # The src layout; prevents importing the uninstalled tree
│   └── loft/                   # The installable bench (rename to your package name)
│       ├── __init__.py         # Curated public surface and __version__ resolution
│       ├── __main__.py         # `python -m loft` delegation to the CLI
│       ├── py.typed            # PEP 561 marker; ships the package as typed
│       │
│       ├── facade/             # Public surface: the simplified entry point consumers touch
│       │   ├── bench/          # Bench facade + BenchBuilder (guarded fluent construction)
│       │   ├── cli/            # Argparse CLI wired to the console script and __main__
│       │   ├── schemas/        # Pydantic models for the public reports
│       │   └── translators/    # Carry domain measures into the public reports (outbound only)
│       │
│       ├── core/               # Package-wide infrastructure and configuration
│       │   ├── config/         # BenchConfig (frozen Pydantic model; no env at import)
│       │   └── logging/        # Package logger with NullHandler (library citizenship)
│       │
│       ├── domain/             # Absolute source of truth: what the design is (no tools)
│       │   ├── exceptions/     # Pure Python domain-level exceptions
│       │   ├── interfaces/     # Protocols (ICircuitSimulator, ISolidModeler)
│       │   └── schemas/        # Domain models (circuit, enclosure, design, measures)
│       │
│       ├── adapters/           # Concrete implementations of the domain interfaces
│       │   ├── simulators/     # One subpackage per circuit simulator
│       │   │   └── ngspice/    # The program run in batch mode + deck and table translators
│       │   ├── modelers/       # One subpackage per solid modeler
│       │   │   └── build123d/  # The CAD kernel (behind the `cad` extra) + solid and probe translators
│       │   └── sources/        # One subpackage per language the design is written in
│       │       └── toml/       # Reads the design's files and finds a program through the tools ledger
│       │
│       └── services/           # Derivation of every measure (coordinates the ports)
│           └── measurement/    # FilterSurveyor and CaseSurveyor; one request to a tool, every measure from its answer
│
├── tests/                      # Automated test suite
│   ├── conftest.py             # Names the design harness as a plugin, and nothing else
│   ├── design/                 # The design's checks, one for each requirement of the brief
│   └── src/                    # The bench's own suites (mirror the src structure)
│       └── loft/
│           ├── adapters/       # Translators against text worked by hand; the kernel against arithmetic
│           ├── domain/         # The readers of a response and the geometry of a board, against closed forms
│           ├── facade/         # The bench through its builder, with counting fakes at the ports
│           ├── services/       # Each surveyor's derivations, with a fake at its port
│           └── test_package.py # Library citizenship, pinned (logger, environment, tools, version)
│
└── util_resources/             # Tracked repository assets
    └── readme/                 # Every image the repository embeds (logo, screenshots, figures)
```

## The design and its three ledgers

A change to the design is a change to a file under `design/`, and three files at the root say what that change is held to. `brief.toml` binds every requirement to one measure, one test under `tests/design`, the tools that test runs and one planted break. `measures.toml` holds the value last accepted for every measure. `tools.toml` names every tool with its version. [DESIGN.md](DESIGN.md) fixes the form of each and says which check holds it.

Two tools hold them. The design audit reads the tree and decides what can be decided with nothing run, the form of each ledger and what binds it to the tree. The harness is a plugin the suite loads, and it decides what only a run can show. It hands each design check the folder to read the design from, the project's own or a copy with the requirement's break planted, judges the one number the check hands back against the requirement's limits, turns the verdict around on the broken copy, and holds the number to its accepted value. A check whose tool is missing is reported as not run.

The bench, the package under `src/`, knows none of this. It reads a design folder, asks its ports, and reports numbers, the same through its command line as through a design check, which is what lets a check run against a broken copy by being given another folder.

## Testing

Seven rules hold however broad the suite is. Suites live in `tests/src`, mirroring the source tree, one suite named after the unit it covers. A collaborator is replaced only at an architectural seam, by a hand-written fake satisfying the port in `domain/interfaces` that it stands in for, never by patching a module's internals, since a test bound to an implementation voids the substitutability the ports exist to provide. And no coverage threshold is imposed, because a percentage gate buys assertions that assert nothing, so breadth stays a judgment call while placement and substitution do not. And an expected value is worked without the code under test, from a closed form or from arithmetic on the dimensions, because the accepted measures only show that a number has not moved and never that it was right. And a test is proved by the failure it catches, named before it is written, watched failing against a mutation after, and watched failing again when the fix it guards is reverted, because a test that has never failed has proved only that it runs. And no request leaves the loopback, the setup refusing one and a test that must reach a host naming it in the open. And a design check is no unit suite: it lives under `tests/design`, runs the real tools, and is held by the harness to the brief.

`tests/src/loft/services/measurement/test_filter_surveyor.py` is the worked example of a fake at a port. The simulator is the one thing a surveyor reaches outside for, so it is stood in for by a first-order response whose corner the suite can work by hand, for the drawn circuit and for each extreme of its parts. The suite pins what the service derives rather than how: the drawn circuit and its corners go out in one request, the cutoff reported is the drawn circuit's, the corner shift is the farthest any corner moves it, and the gap to the textbook is measured against the closed form.

`tests/src/loft/adapters/modelers/build123d/test_modeler.py` is the worked example of holding a tool to arithmetic. It builds the tray with the real kernel and requires the volume, the thinnest wall, the overhang and the clearance to be the numbers the dimensions give by hand, so the probes are trusted because they agree with something that is not the probes. It skips itself where the kernel is not installed.

`tests/src/loft/facade/translators/test_domain_to_facade.py` is the worked example of the property shape. It states the translator's invariant, that a measure crosses the boundary unchanged, over generated numbers rather than hand-picked ones, and every property runs derandomized with no example database so the suite reproduces on every run. A green property test claims no counterexample in its generated cases, never a proof.

## Exemplars

The map says where things live; these files say how they read. An artifact of a kind listed here is cut from its exemplar and rewritten, never written fresh from the rule, because the rule names what must exist and only these bytes carry the dialect. The demo's named incompleteness bounds what the exemplars cover, not how closely they are followed.

- A guarded builder class with a `Usage` block: `src/loft/facade/bench/builder.py`.
- An outbound translator: `src/loft/facade/translators/domain_to_facade.py`.
- An adapter that runs a program behind a port: `src/loft/adapters/simulators/ngspice/simulator.py`.
- An adapter that drives a library behind a port: `src/loft/adapters/modelers/build123d/modeler.py`.
- A domain schema that carries its own derivations: `src/loft/domain/schemas/circuit/response.py`.
- A service that derives measures from one request to a port: `src/loft/services/measurement/filter_surveyor.py`.
- A design check: `tests/design/test_filter.py`.
- A suite with a fake at a port: `tests/src/loft/services/measurement/test_filter_surveyor.py`.
- A suite holding a tool to arithmetic: `tests/src/loft/adapters/modelers/build123d/test_modeler.py`.
- A property suite over a stated invariant: `tests/src/loft/facade/translators/test_domain_to_facade.py`.
- A requirement with its planted break: the entry `R1` of `brief.toml`.
- A decision record: `docs/decisions/0007-prove-every-design-check-on-a-planted-break.md`.
