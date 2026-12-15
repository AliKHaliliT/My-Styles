# 0145. Give a design arrow its row in the stale-pin scan

Status: Accepted
Date: 2026-12-15

## Context

The family gained a fifth style, for the design of a physical thing kept
as text and checked by programs. An inquiry that builds a design carries
it as an arrow like any other, and this seat's
[record 0074, Watch the paths of the style each arrow's manifest names](0074-watch-the-paths-of-the-style-each-arrow-s-manifest-names.md)
says what that takes. The scan keeps one row of paths for each style,
the audit fails a manifest whose Style line names a style with no row,
and a style the family gains adds its row here with its record. Until
this record a manifest naming the design style failed the audit.

## Evidence

Read on 2026-12-14 over the design seat's tracked tree. Its code stands
in `src` and its suites in `tests`, as a package's do, and its
dependencies and warning behavior in `pyproject.toml`. The design itself
stands in `design`, as text files a run reads. Three files at its root
decide what a run comes to. `brief.toml` holds the limits every measured
number is judged by, `measures.toml` the value each is held to, and
`tools.toml` the versions of the programs that produce the numbers. One
file under `scripts`, `design_harness.py`, is loaded by the suite and
judges every design check while it runs. The other files under
`scripts` are audits and tools that execute nothing during a run.

## Options considered

- The package row for a design arrow, its code, its suites and its
  manifest. Refused, because the design would then move with the scan
  silent, and the design is what a claim about a design rests on.
- The whole of the arrow's `scripts` folder. Refused on the ground this
  seat's record 0074 gives, that the folder holds audits the template
  recopies at every landing, so the row would advise on every landing.
  The harness alone runs inside an experiment.
- The ledgers left out as documentation. Refused, because a limit, an
  accepted value or a tool's version changes what a run comes to with no
  line of code or design moved.

## Decision

The scan gains the design style's row, which is `src`, `tests`,
`design`, `brief.toml`, `measures.toml`, `tools.toml`,
`scripts/design_harness.py` and `pyproject.toml`. A manifest whose Style
line links that style is legal, and a claim pinned to such an arrow is
advised when any of those paths moves past its pin. The proofs of the
scan stand as they were, since the rule is unchanged and the row is data
a person reads against the seat's tree, as this seat's record 0074 has
it for every row but the package's.

## Consequences

An inquiry can carry a design as an arrow, and a number measured on the
built thing has a claim to stand in, pinned to the commit that was
built. The demo carries no design arrow, so the row is first read by
the first inquiry that mounts one.
