# 0002. Adopt the repository baseline

Status: Accepted
Date: 2026-12-15

## Context

The family's repository baseline predates this seat. It exists because
always-present files used to accumulate by inheritance rather than by
decision, line endings depended on each machine's git configuration, and
a tracked file once carried context that should never have been public.
The seat adopts the baseline at birth, so the question was what a design
adds to it.

A design adds a hazard the other seats do not have. Its tools write
files, a solid, a mesh, a simulation's table, and such a file looks like
a source once it is tracked. A stale export that sits beside the text it
was built from is the commonest way a maker receives something other
than what was checked.

## Options considered

- Track the built files, so a reader can open them without the tools.
  Refused, because a tracked export is a second copy of the design that
  nothing rebuilds, and the first edit of the text makes it false.
- A closed list of derived file types the audit refuses. Refused,
  because the list would name the demo's two tools and no others, and a
  seat for every field cannot know every format.
- One folder for everything built, ignored by git, with the design's
  text in a folder of its own and every tracked file held to be text.
  Accepted.

## Decision

Adopt the baseline as the package seat carries it, with the
public-audience rule and its untracked local ledger, and add what a
design needs. Always present are the three ledgers and the `design/`
folder, which holds tracked text and nothing else. Never tracked is
anything built from the design. It is written under `build/` where it is
kept at all, and the maker's package is cut into a folder outside the
repository. The images a repository embeds stay where the baseline
already sends them, and they are the one kind of tracked file that is
not text.

## Consequences

The design's text is the one source, and a clone holds nothing that can
disagree with it. The design audit holds the tree to this as far as a
tool sees. A derived file saved as text and tracked outside the build
folder still looks like a source, and telling the two apart stays
review's. A part bought in, whose model arrives as a file, is a source
and is tracked where its license allows, which is a judgment the
baseline leaves to the project.
