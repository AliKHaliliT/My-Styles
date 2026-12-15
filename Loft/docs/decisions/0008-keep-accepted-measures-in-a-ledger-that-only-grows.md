# 0008. Keep accepted measures in a ledger that only grows

Status: Accepted
Date: 2026-12-15

## Context

The fourth rule says every measured number has an accepted value, and a
change is stopped until it is accepted with a reason. A limit catches a
number that left its range. It says nothing of a number that moved
inside it, and a cutoff that shifts by 30 Hz when a tool is upgraded is
a finding even where both values pass. The study found regression
testing named in the sources of 7 of the 53 product fields, so the
practice had to arrive with the template.

## Options considered

- One value for each measure with its reason beside it, edited in place.
  Refused, because a value can then be changed with the old reason left
  standing, and no check on the file alone can tell. History could tell,
  but a rule that reads each commit against its parent can never go
  green again once one commit broke it.
- The accepted values typed by hand. Refused, because a number a hand
  writes is a number a hand rounds, and the next run reads the rounding
  as a move.
- Tolerances as a share of the value. Refused, because two of the demo's
  ten measures are zero as drawn, the overhanging area and the offset of
  a hole from its post, and a share of zero is zero.
- A ledger of acceptances, each one value for one measure on one day
  with one reason, appended by the harness and never edited. Accepted.

## Decision

`measures.toml` is a ledger. Each entry accepts one value for one
measure, with the day and a reason, and the last entry for a measure is
the value a rerun is held to. A requirement states how closely a rerun
repeats, as a distance in the measure's own unit.

On the design as drawn, the harness fails a design check whose number
has no accepted value, and one whose number sits farther from the
accepted value than its requirement allows. A run with `--accept` and a
reason appends every value it measured that is new or has moved, written
by the tool in full, and accepts nothing that lies outside its limits.
The design audit decides the form of every entry, that its dates never
run backward, that every requirement's measure has a value inside its
limits, and that the file extends the one main holds, so an entry main
already carries is neither changed nor removed. The form is a check that
gates, and the last part reads history only through the branch's
distance from main, so a tree that breaks it is repaired by restoring
the entry.

## Consequences

The file shows how every number moved and why, in the order it happened,
and a reviewer sees an acceptance as lines added and never as a number
quietly replaced. The ledger grows with the design's history and is
never pruned. Whether a reason is true stays review's. A repository with
no branch named main is told that the ledger was not held to it, since
the check had nothing to read.
