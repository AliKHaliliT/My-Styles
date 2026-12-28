# Loft

![License](https://img.shields.io/github/license/AliKHaliliT/My-Styles) ![Last Commit](https://img.shields.io/github/last-commit/AliKHaliliT/My-Styles) ![Open Issues](https://img.shields.io/github/issues/AliKHaliliT/My-Styles)

A Strict, AI-Ready Template for Designs Kept as Text and Checked by Programs.

Loft is the design-side sibling of [Keel](https://github.com/AliKHaliliT/My-Styles/tree/main/Keel). It is a template for the design of a physical thing, a circuit, a part, a machine, held to its requirements the way a codebase is held to its tests. The design lives in text files, programs measure it, and three ledgers say what every number must be, what it was last accepted at and which tool produced it. It is built on Keel's **Hexagonal Architecture (Ports and Adapters)**, so every design tool sits behind a port and one program is exchanged for another by writing an adapter. A loft is the floor of a shipyard where a hull is drawn at full size before anything is cut.

## The Philosophy: Why Does This Exist?

A design checked by programs fails in ways a codebase does not. A green simulation is read as a working product, when it is a statement about a model. A number moves when a tool is upgraded, and nobody decided that it should. A check is written that could never have failed. A requirement lives in a document no test is tied to, and the files a maker receives are not the files that were checked. An AI assistant makes each of these easier to do and harder to see, because it produces a plausible check as readily as a true one.

Loft was built to mitigate this. It fixes six rules, each held by a check, and leaves everything else to the project. A requirement is written with numbers, names its test and says what a pass does not show. The design lives in text and everything else is rebuilt. Every test is run against a deliberately broken design and must fail there. Every measured number has an accepted value, and a change is stopped until it is accepted with a reason. Tools are written down with their versions, and a check whose tool is missing reports not run, never a pass. The maker's package is cut by a tool and signed off by a named person.

The steps, the software and the field stay free. Loft ships with a filter and its printed case not because the template is "for electronics," but because two fields with one seam between them exercise every rule; replace the demo's design and the skeleton holds a design of any kind that can be written as text and measured by a program. The family's [treasury](https://github.com/AliKHaliliT/My-Styles/tree/main/treasury) holds the steps and checks of each field it has read, as suggestions, and a project copies its field's chain as a plan it is free to change.

## The Domain Example: Why a Filter and Its Case?

Many templates demonstrate on one tool and one file, which is too simple to show where a design goes wrong, since most of the trouble sits where two disciplines meet.

Loft implements the design of a **second-order low-pass filter** and the **printed case** that holds its board. One half is a circuit a simulator answers for, the other is a solid a CAD kernel builds, and one file, the board's outline and mounting holes, is where they meet.

Holding that design to its requirements forces the template to handle practical, awkward problems:

- **Parts That Stray:** A filter that meets its cutoff at drawn values can miss it with bought parts, so the circuit is simulated at every corner of its parts' tolerances, sixteen circuits in one run of the simulator.
- **A Model That Must Earn Belief:** The simulated cutoff is held against the textbook formula, and the brief says what agreement shows and what it does not.
- **Geometry Measured, Not Assumed:** The thinnest wall is found by driving probes into the built solid, the overhanging area by reading every face against the print direction, and neither is taken from the parameters the solid was built from.
- **The Seam Between Two Halves:** The board's mounting holes come from one file and the case's posts are found on the built solid, so a hole moved in one half and not the other fails a check instead of a first assembly.

> **On what the demo leaves out:** there is no board layout, no strength analysis of the case, no lid, and no bought part's own model, so the amplifier is a one-pole model written for the demo. Every requirement says in its own entry what a pass does not show, and nothing here stands in for measuring the built thing.

---

## Core Architectural Pillars

Loft enforces the **Dependency Rule**: what the design is and how its measures are derived must not depend on any tool.

1. **Three Ledgers at the Root**
   `brief.toml` states every requirement with its limits, its test, its tools, a planted break and what a pass does not show. `measures.toml` holds the value last accepted for every number, appended to and never edited. `tools.toml` names every tool with its version. The form of each is fixed in [docs/DESIGN.md](docs/DESIGN.md).
2. **Every Check Proved on a Broken Design**
   A design check hands one measured number to the harness and states no limit of its own. The harness judges it, then runs the same check on a copy of the design with the requirement's break planted, and passes that run only when the limit refuses the number (see [decision 0007, Prove every design check on a planted break](docs/decisions/0007-prove-every-design-check-on-a-planted-break.md)).
3. **Ports & Adapters for Tools**
   The services depend only on pure Python `Protocols`, and the `BenchBuilder` injects the concrete tools at construction time. The two ports:

   - `ICircuitSimulator`
   - `ISolidModeler`
4. **Measured, Never Echoed**
   A number the bench reports is taken from what a tool built or simulated. An adapter that returned a parameter as a measurement would agree with the design file forever, so the suites hold each adapter to numbers worked by hand.
5. **A Release a Person Signs**
   The maker's package is cut from one commit by a tool that first requires every check to have run and held, and its record carries the name of the person who approved it. No agent writes that name, and the agent guide gives the two commands.

---

## Project Structure

```text
loft/
├── brief.toml                  # The requirements, with their numbers, tests, tools and planted breaks
├── measures.toml               # The ledger of accepted measures
├── tools.toml                  # The ledger of tools and their versions
├── design/                     # The design itself, in text (the filter, its board, its case)
│
├── src/
│   └── loft/                   # The bench that measures the design (rename to your package name)
│       ├── facade/             # Public surface (Builder, Bench facade, CLI, public schemas + translators)
│       ├── core/               # Package-wide infrastructure (Config, Logging)
│       ├── domain/             # Absolute source of truth (Interfaces, Domain Schemas, Exceptions)
│       ├── adapters/           # Concrete tools (Simulators, Modelers, Sources)
│       └── services/           # Derivation of every measure (the two surveyors)
│
├── docs/                       # Technical documentation (the annotated map lives at docs/ARCHITECTURE.md)
├── scripts/                    # Tracked repository tooling (the audits, the harness, the release, edition and save tools)
├── tests/                      # The design's checks, and the bench's suites mirroring the src structure
├── AGENTS.md                   # Agent entry point and the documentation index
├── STATE.md                    # Living project state
└── pyproject.toml              # PEP 621 metadata, hatchling build backend, extras, entry points
```

---

## Key Features

- **Guarded Fluent Builder:** `BenchBuilder` validates every injected tool against its `Protocol` at wiring time, and looks for a default tool only when a measure first needs it, so a missing simulator stops the filter's measures and not the case's.
- **Not Run Is Not a Pass:** A design check whose tool is missing, or is another version than the one written down, is reported by name as not run, and fails where every tool is demanded.
- **An Append-Only Ledger of Measures:** A number that moved is stopped until a run accepts it with a reason, and the ledger shows how every number moved and why.
- **Self-Proving Tools:** The design audit, the harness and the release tool each carry a selftest that plants the defect every rule refuses and watches it fire.
- **Reproducible Packages:** The exchange file is stamped with a fixed moment and the manifest carries no clock, so one commit cut twice with the same tools is one package.
- **Modern Packaging:** src layout, PEP 621 metadata, PEP 561 `py.typed`, PEP 735 dev dependency group, console script plus `python -m` execution, and an optional-dependency extra for the CAD library.

---

## Getting Started

### 1. Local Development (Python)

Ensure you have Python 3.14+ installed, and the circuit simulator at the version `tools.toml` writes.

```bash
# Clone the repository
git clone https://github.com/AliKhaliliT/YOUR_REPO.git
cd loft

# Create and activate a virtual environment
python -m venv venv
source venv/bin/activate  # On Windows use: venv\Scripts\activate

# Install the bench in editable mode, with the CAD library and the tooling
pip install -e ".[cad]"
pip install --group dev

# Measure the design through the console script
loft measure

# Run the bench's suites and every design check, on the design as drawn and on its planted breaks
pytest --every-tool
```

### 2. Programmatic Usage

```python
from loft import BenchBuilder

bench = BenchBuilder().build()
print(bench.filter_report().cutoff_hz)
print(bench.case_report().thinnest_wall_mm)
```

### 3. Changing the Design

Edit a value under `design/`, then run the checks. A number that moved is stopped until it is accepted with a reason:

```bash
pytest tests/design --accept "The second capacitor was raised to lower the cutoff."
```

### 4. Exchanging a Tool

Write an adapter that satisfies the port, name the program in `tools.toml`, and inject it. The brief and the design checks do not change:

```python
from loft import BenchBuilder

bench = BenchBuilder().with_simulator(YourSimulator()).build()
```

---

## Conventions

The project's conventions live in the rulebook, [docs/CONVENTIONS.md](docs/CONVENTIONS.md) and the documents it names. It holds the documentation system (a vendor-neutral [AGENTS.md](AGENTS.md) as the agent entry point and the single index of every document, [STATE.md](STATE.md) as the living project state, [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) as the current map, and immutable decision records under [docs/decisions/](docs/decisions/) as the reasoning behind every settled choice), the docstring convention in its code-level section, and the rules for living documents, the rules for records and the prose law in the documents it names. Those files are normative and must not be modified; the rationale behind the system itself is recorded in the style's founding decision record, 0001.

The rulebook is owned at the style level. A project built from this template never changes it locally, and an improvement discovered while refactoring against the template is not kept as a private advantage; the project's `UPSTREAM.md` carries it back to the template as [AGENTS.md](AGENTS.md) describes, where it is verified and, if it holds, adopted for every project that follows the style.

---

## License

This work is under an [MIT](https://choosealicense.com/licenses/mit/) License.
