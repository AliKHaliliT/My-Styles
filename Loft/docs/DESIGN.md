# The rules of design

The hard rules a design in this tree satisfies, read whole before any work on it. They belong to the template this project was built from and are frozen with its rulebook, [CONVENTIONS.md](CONVENTIONS.md), so they change only inside the template and are never edited in a project built from it. The rules the code satisfies are in [RULES.md](RULES.md), and the rules a worker keeps are in [CONDUCT.md](CONDUCT.md).

## What is fixed and what is free

Six rules are fixed in every design, whatever is being designed. Each is held by a check, and what the check cannot decide is named beside the rule as review's, the work of whoever writes a change and whoever reads it.

Two tools do the checking. The design audit, `scripts/audit_design.py`, reads the tree and decides what a tree can show. The harness, `scripts/design_harness.py`, is loaded by the test suite and holds every design check while it runs, which is the only time a measured number exists. Both are carried from the template unchanged, with the release tool, and are recopied when the project re-aligns to it, and the design audit holds an aligned project to that.

Three things are free. The steps a design goes through are the project's own, written in [CHAIN.md](CHAIN.md) and changed as the work decides. The software is the project's own, and one program is exchanged for another by a change this document describes. The field is the project's own, and a design of any kind fits as long as it can be written as text and measured by a program. Nothing here compares a project's steps or its software with what the family's treasury lists. The treasury suggests, and the project decides.

## The six rules

### 1. A requirement is written with numbers, names its test, and says what a pass does not show

Every requirement stands in `brief.toml` at the root, one entry each, in this form.

```toml
[[requirement]]
id = "R1"
states = "The filter's gain is 3 dB down at a frequency between 950 Hz and 1050 Hz."
measure = "cutoff_hz"
unit = "Hz"
at_least = 950.0
at_most = 1050.0
repeats_within = 0.01
test = "tests/design/test_filter.py::test_the_cutoff_sits_inside_its_limits"
tools = ["ngspice"]
does_not_show = "That a built board lands there. The parts are simulated at their drawn values."
broken = { file = "design/filter.toml", find = "c1 = { value = 22e-9,", put = "c1 = { value = 220e-9," }
```

A requirement limits one measured number, from below with `at_least`, from above with `at_most`, or both. A demand that is no number is made one. A rule checker that must report nothing becomes a count of violations with `at_most = 0`, and a gap that must stay open becomes a distance with `at_least`. `repeats_within` is a distance in the measure's own unit, here a hundredth of a hertz, and the fourth rule uses it. The sentence under `states` says the demand to a reader, and the limits beside it are what is judged. The sentence under `does_not_show` says what a pass leaves unproven, because a green check is a statement about a model, and the design's claims stop where that sentence stops.

One requirement has one measure and one test, and one test holds one requirement. The test lives under `tests/design`. The harness hands it two things by name, `design_folder`, the folder to read the design from, and `held`, and the test hands its one number back by calling `held.measure`. It states no limit of its own, so no number stands in the tree twice.

The design audit decides the form, that the named test exists, and that each test under `tests/design` is named exactly once. Whether the limits are the right ones, whether the sentence says what the numbers say, and whether `does_not_show` is honest stay review's. A limit changes by a decision record, never to make a failing design pass.

### 2. The design lives in text, and everything else is rebuilt

The design is the files under `design/`, in whatever text language its tools read, a parameter table, a netlist, a hardware description, a geometry script. Every one of them is tracked text. Everything a tool derives from them, a solid, a mesh, a simulation's output, a drawing, the maker's package, is built into `build/` or outside the repository and is never tracked.

The design audit decides that `design/` holds tracked text and nothing else, that git ignores `build/` and tracks nothing under it, and that no tracked file anywhere is anything but text, the images the repository embeds under `util_resources/` apart. A tool cannot tell a source from an export once both are text, so whether a tracked text file was written by a person or by a program stays review's. A part bought in, whose model arrives as a file, is a source and is tracked where its license allows it.

### 3. Every test proves it can fail on a deliberately broken design

Each requirement plants one break under `broken`, a text that stands exactly once in a file of the design and what to put in its place. The harness runs every design check twice, on the design as drawn and on a copy with the break planted. The second run is counted as passed only when the requirement's limit refuses the broken copy's number. A test whose number stays inside its limits on the broken copy fails the suite, since a test that cannot fail proves nothing. So does a test that stops on the broken copy before it measured anything, as when the broken design cannot be built at all, because then it was not the limit that refused it.

A break changes one point. It is chosen where the requirement's number depends on the design, and it is found by its text. When the design changes so that the text no longer stands there exactly once, the suite says the break is stale, and the break is written again for the design as it now is.

The harness decides that each break is refused. Whether one break is the one that matters, and whether other breaks would slip through, stay review's, as they do for any test.

### 4. Every measured number has an accepted value, and a change is stopped until it is accepted with a reason

`measures.toml` at the root is a ledger. Each entry accepts one value for one measure on one day with one reason, and the last entry for a measure is the value a rerun is held to.

```toml
[[accepted]]
measure = "cutoff_hz"
value = 1020.6287271395287
on = "2026-12-14"
reason = "First measured on the design as drawn."
```

A design check that measures a number with no accepted value fails. So does one whose number sits farther from the accepted value than its requirement's `repeats_within`, even inside its limits, because a number that moved when nobody meant it to is a finding. A cutoff accepted at 1020.6 Hz and measured at 1030 Hz is inside limits of 950 and 1050 and still fails, until the new value is accepted. The change is accepted by a run with `--accept` and the reason, which appends the new value. No entry is edited and none is removed, so the file shows how every number moved and why.

The harness decides the comparison. The design audit decides the form, that every requirement's measure has a value inside its limits, and that the file only adds to the one the main branch holds. Whether a reason is true stays review's.

### 5. Tools are written down with their versions, and a check whose tool is missing reports not run

`tools.toml` at the root names every program and library a design check runs, each with what it does, how this machine is asked for its version, and the version the accepted measures were taken with. A requirement lists the tools its test runs.

A check whose tool is not installed, or is another version than the one written, is not run, and the run says so by name. It is never a pass. Run with `--every-tool`, which is how the gate and the workflow run, a check that was not run fails. A tool changes version by a change to its line in the ledger, and each measure the new version moved is accepted again, with the change of version as its reason.

The design audit decides the form, that each tool a requirement names is written, and that no tool is written that no test runs. The harness decides what is installed. Whether a tool is fit for the question put to it stays review's, and the treasury's study of simulation credibility is where that judgment starts.

### 6. The maker's package is built by a tool and signed off by a named person

What a maker receives is cut by `scripts/cut_release.py` from one commit with a clean tree, into a folder outside the repository. The tool runs every design check with every tool demanded and stops unless each requirement held as drawn and was refused on its break. It then runs the project's package command and writes a manifest, which names the commit, each file with its digest, the tools with their versions, and what each requirement measured beside what a pass does not show. The manifest carries no date and no time of day, so one commit cut twice with the same tools is one package, byte for byte.

A person reads the package and approves it. The tool's second step then writes a release record, named by its date, in a `releases/` folder under `docs/`, which arrives with the first release. The record carries the commit, the digest of the manifest, and that person's name on the line `Approved by:`. The tool refuses a package that is no longer the one its manifest describes. Like a decision record, a release record is never edited once it has landed.

The name is the person's to give. An agent cuts the package, reports what the tool printed, and asks. It never writes a name on its own, and it never sends a package anywhere. The design audit decides the record's form and that its commit is in this history. That the name is a person's and that the person agreed stay review's.

## Where each kind of work lives

A step a program performs is a design check, run by the gate on every change. A choice a designer makes, a topology, a material, a margin, is a decision record, since nothing reruns a judgment. An approval is a release record. A number measured on the built thing is evidence, and no design check can produce it. A project that needs to hold such evidence is hosted in the family's research style, where a claim pins the measurement to the commit that was built.

## Changing the software

A tool sits behind a port in `domain/interfaces`, and its adapter is the only code that knows it. Another program is brought in by writing an adapter that satisfies the same port, naming the program in `tools.toml` in place of the old one, and running the design checks. The brief does not change, and neither does any design check. Each measure the new program moved is accepted again with the reason.

A design written in another language is brought in the same way. Its files go under `design/`, and an adapter reads them. A step that only a program with a screen can do is done by hand. The chain says so in that step's row, and a release record says so where it lists what the checks do not show. Such a step is never dressed as a check.

## Starting a design

[FIELDS.md](FIELDS.md) lists the fields the family's treasury holds a chain for. The start tool in the family's repository copies a field's chain into `docs/CHAIN.md`, stamped with the commit it was copied from, and from that line on the file is the project's own. A field the list does not hold starts from the five steps every field shares, the brief, the concept, the description of the design, its simulation and the package for the maker, and from the eight practices shared by every field, which are the list's first eight rows.

The first act of a new design is to replace the demo, its files under `design/`, its requirements, its measures, its tools, its adapters and its chain, keeping the six rules and the form of each ledger.
