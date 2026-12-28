# 0108. Prove in each audit the points its siblings prove

Status: Accepted
Date: 2026-12-27

## Context

The docs audit, the host's audit and the client's hold many rules in
common, and each has been broken one point at a time. What a selftest
lets pass is judged on a ledger, with a reason for each line. The docs
audit's ledger landed with
[treasury 0104, Bring the docs audit under the tool, its run cut into shares](0104-bring-the-docs-audit-under-the-tool-its-run-cut-into-shares.md),
and the other two are written and wait to land.

## Evidence

Laid side by side, the three ledgers disagree. The docs audit's said
that the pattern which clears a record's bare number by its owner may
lose a word and change nothing. It changes what is said of a line that
mentions a record twice, once bare and once with its owner, and the
host's selftest and the client's each hold such a line. The same ledger
let pass every break of the memory that keeps git from being asked
twice, since the audit's findings are the same without it. The host's
selftest proves that memory on its own.

In all, 18 lines of the docs audit's ledger speak of a break that a
sibling's selftest catches, and so do three of the host's and three of
the client's.

Two reasons on the host's ledger did not hold, and no selftest had a
line for either. Two links to claims with nothing between them, the
first through an anchor, would be read as one. A path written with every
mark a pattern can hold would be looked up as a plain name.

One reason on the docs audit's ledger spoke of the wrong thing. Two
arguments swapped where two records are compared put a carriage return
before every line break of both, and the line explained why the call as
it stands finds nothing to replace. The verdict was right.

## Options considered

- The reasons put right and the lines kept. Refused, because a reason is
  read once, when it is written, and a proof runs every time.
- One list of points that all three selftests read. Refused, because
  each audit travels alone into the projects built from its seat, and
  the three are written in two languages.

## Decision

Where two audits hold a rule in common, a break of it that one selftest
catches is no line on the other's ledger. The point is carried over, and
the line goes.

A reason on a ledger says why the broken text gives the same answer, and
never why the sound one is right.

The docs audit's selftest takes the points for a citation with its
owner, a record that is nearly a copy, a colon that opens its line, a
paragraph that opens with a full stop, an index whose own words name its
heading and three rows of the guide the freeze reads, and it takes the
proof of the memory. The host's takes the colon and the full stop, and
the client's the near copy and the three rows. The host's also takes the
two points no selftest had.

The breaks the docs audit's proofs let pass fall from 153 to 131, and
its selftest takes 5.2 seconds on Linux with the points as without them.
No rule of any seat changes, so no seat writes a record of its own.

## What is refused, and what would reopen it

- A tool that lays the ledgers side by side. Left out, because each
  audit words a rule its own way, so which lines are the same is a
  reader's to say. It reopens if the ledgers are found apart again.
