# 0001. Adopt the documentation system and extend it for design

Status: Accepted
Date: 2026-12-15

## Context

The family's documentation system, the two species, the agent guide and
its index, the bounded living documents and the immutable records,
exists to keep a project's text true as reality moves. A design needs
all of it, and it needs homes for four things a code project does not
keep. They are what the design must do in numbers, what it was last
measured to do, which tools measured it, and who approved what was sent
to a maker.

Treasury study 0007 read how 61 fields of design work and found the same
five steps in nearly every one, a brief, a concept, a description of the
design, its simulation and a package for the maker. It also found the
practices this family takes for granted named in few of the fields' own
sources, regression testing in 7 of 53, the comparison of versions in 8,
continuous integration in 4 and version control in 2. So the seat was
built to supply those practices to a design, and its documents had to
give each of the four things a place a check can read.

## Options considered

- Requirements as a living document of prose. Refused, because a
  sentence in a document binds no test, and the study's own guide says a
  project's claims stop where its checks stop. A requirement a tool
  cannot read is a requirement nothing holds.
- Requirements as rows of the invariants ledger. Refused, because the
  ledger's row has three cells and a requirement needs its numbers, its
  tools and its planted break beside it, and because the ledger's five
  rungs are fixed for the whole family and say nothing of a limit.
- Measured values kept in the tests. Refused, because a number in a test
  is a second copy of a number in the brief, and the two drift.
- Sign-offs as decision records. Refused, because a decision is a choice
  with its reasons and a sign-off is an approval of bytes, with a commit
  and a digest, and the two are read by different people for different
  questions.

## Decision

Adopt the family's system whole, as the package seat carries it, and
extend it with four homes. Three are ledgers at the root, read by tools
and written in a form the rules of design fix: `brief.toml` for the
requirements, `measures.toml` for the accepted measures and `tools.toml`
for the tools. The fourth is a record folder, `docs/releases/`, whose
records are dated, immutable, and carry a commit, a package and a
person's name. Three documents join the spine. They are the rules of
design, frozen like the rulebook, the list of fields the treasury holds
a chain for, frozen too, and the chain, the project's own living plan.
The invariants ledger keeps its form and its rungs and speaks for the
bench, and its opening says the brief speaks for the design.

## Consequences

A requirement, a measured value, a tool and an approval each have one
place, and each place has a check. The cost is three files at the root
beside the manifest, and a second audit, since the shared docs audit
reads none of them. A reader who knows another seat finds every document
of that seat here unchanged and has four new things to learn.
