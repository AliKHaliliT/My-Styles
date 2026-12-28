# Architecture

This arrow follows Keel's Hexagonal Architecture (Ports and Adapters) shape and enforces Clean Architecture's Dependency Rule with import-linter; the reasoning behind the shape lives in the inherited decision records, [0004, Describe the architecture as Hexagonal rather than DDD](inherited/0004-describe-the-architecture-as-hexagonal.md) for the naming and [0005, Translate only outward at the facade boundary](inherited/0005-translate-only-outward-at-the-facade-boundary.md) for the boundary. The domain holds the two rounding strategies as pure functions, the service accumulates a stream under a strategy, and the facade runs the deterministic experiment and answers through its own schemas, translated outward so no inner layer's object crosses the public surface.

Two layout conventions hold throughout, as in Keel. Every directory contains either subpackages or modules, never a mix, with the package root as the sole exception, and an `__init__.py` appears only where it re-exports, so the grouping directories are bare namespace packages.

```text
coinwise/
├── AGENTS.md                   # Agent entry point and the single documentation index
├── pyproject.toml              # PEP 621 metadata, build backend, tool config
├── README.md                   # Project documentation and setup guide
├── STATE.md                    # Living project state (Now / Next / Deferred / Blocked)
│
├── docs/                       # Technical documentation (indexed in AGENTS.md)
│   ├── ARCHITECTURE.md         # This file; the annotated map of the arrow
│   ├── BASELINE.md             # The repository baseline (always-present files and their rules)
│   ├── CONVENTIONS.md          # The documentation rulebook (frozen; do not edit)
│   ├── LIVING.md               # The rulebook's rules for living documents (frozen; do not edit)
│   ├── RECORDS.md              # The rulebook's rules for records (frozen; do not edit)
│   ├── PROSE.md                # The prose law (frozen; do not edit)
│   ├── INVARIANTS.md           # What must stay true about the product, each claim with its holder and rung
│   ├── UPSTREAM.md             # What this arrow has for its style, until re-alignment resolves it
│   ├── decisions/              # This arrow's own immutable decision records
│   └── inherited/              # Keel's decision records, carried whole and byte-identical at the pin
│
├── edition/                    # What the project's editions need of their own (docs/EDITIONS.md)
│   └── overlay/                # Files the public receives in another form, the plain workflow first
│
├── scripts/
│   ├── audit_docs.py           # The Docs command; checks the living documents mechanically
│   ├── cut_edition.py          # The edition tool; cuts the tree a public repository receives
│   └── save_work.py            # The save tool; keeps unfinished work where it outlives the machine
│
├── src/                        # The src layout; prevents importing the uninstalled tree
│   └── coinwise/               # The installable package
│       ├── __init__.py         # Curated public surface
│       ├── py.typed            # PEP 561 marker; ships the package as typed
│       │
│       ├── domain/             # Absolute source of truth: business logic (no frameworks)
│       │   └── rounding/       # The two strategies and the tie test they disagree on
│       │
│       ├── services/           # Business logic orchestration
│       │   └── accumulation/   # Summing a stream twice and measuring the drift
│       │
│       └── facade/             # Public surface: what an embedding caller touches
│           ├── experiment/     # The deterministic grid and the one-call experiment
│           ├── schemas/        # The public report records
│           └── translators/    # Flatten service results into the public reports (outbound only)
│
└── tests/                      # Automated test suite (mirrors the src structure)
    └── src/coinwise/           # One suite per unit at its mirrored path, plus the citizenship suite test_package.py
```

## Testing

Suites live in `tests/`, mirroring the source tree, one suite named after the unit it covers. Nothing here is substituted, because every collaborator is deterministic and runs in process, so each suite composes the real thing. The seam rule stands unchanged for the day a port reaches outside; a collaborator is then replaced only by a hand-written fake satisfying the port it stands in for, never by patching a module's internals, since a test bound to an implementation voids the substitutability the ports exist to provide. No coverage threshold is imposed, so breadth stays a judgment call while placement and substitution do not. And where an optional dependency sits behind a port with a fallback implementation, the suite executes both paths and holds them to a tolerance a decision record states with the measurement that set it, over a fixture on which the two can disagree, because a fallback that only the machines without the dependency ever run is dead code that reviews well. A test is proved by the failure it catches, named before it is written, watched failing against a mutation after, and watched failing again when the fix it guards is reverted (see [Keel's decision 0059, Prove a test by the failure it catches](inherited/0059-prove-a-test-by-the-failure-it-catches.md)). No request leaves the loopback, the test configuration refusing one and a test that must reach a host naming it in the open (see [Keel's decision 0071, Refuse every connection that leaves the loopback in a suite](inherited/0071-refuse-every-connection-that-leaves-the-loopback-in-a-suite.md)).

The strategies suite also carries the property shape (see [Keel's decision 0035, Test stated invariants with derandomized properties](inherited/0035-test-stated-invariants-with-derandomized-properties.md)). The domain's stated invariants, agreement everywhere off ties, at most half a cent of movement, idempotence, and the tie behavior of each rule, hold over generated amounts rather than hand-picked ones. Every property runs derandomized with no example database, so the pinned tree reproduces the same result on every run, and a green property test claims no counterexample in its generated cases, never a proof.

## Exemplars

The map says where things live; these files say how they read. An artifact of a kind listed here is cut from its exemplar and rewritten, never written fresh from the rule, because the rule names what must exist and only these bytes carry the dialect. The demo's named incompleteness bounds what the exemplars cover, not how closely they are followed.

- A pure strategy module: `src/coinwise/domain/rounding/strategies.py`.
- The outbound translator: `src/coinwise/facade/translators/services_to_facade.py`.
- The service: `src/coinwise/services/accumulation/simulate.py`.
- A suite with examples and properties side by side: `tests/src/coinwise/domain/rounding/test_strategies.py`.
- The upstream file: `docs/UPSTREAM.md`.
- A decision record, in Keel's dialect carried whole: `docs/inherited/0035-test-stated-invariants-with-derandomized-properties.md`; this arrow's own records under `docs/decisions/` follow it.
