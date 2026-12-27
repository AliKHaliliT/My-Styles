# 0098. Plant the findings no proof of an audit raised

Status: Accepted
Date: 2026-12-26

## Context

The measurement set out in
[treasury 0096, Prove the failing status of an audit that finds a problem](0096-prove-the-failing-status-of-an-audit-that-finds-a-problem.md)
found eight findings of the docs audit that no proof raised, so that a
change taking one out passed every step of the gate. This is the third
of its repairs and the last the owner ruled for, after the failing
status of every audit and
[treasury 0097, Prove every rule of the family audit on a plant of its own](0097-prove-every-rule-of-the-family-audit-on-a-plant-of-its-own.md).

## Evidence

The seats' records set it out. In the package seat's tree the selftest
caught 109 of 161 breaks in the functions those findings stand in at
d172349 and catches 130 with the change, and each of the eight findings,
taken out, fails it. The host's audit and the client's audit carry the
ledger's check with the docs audit's own table of planted rows, read on
2026-12-26, and lacked the same two plants.

## Decision

The docs audit's selftest plants each of the eight findings and three
gaps the breaks of this change showed beside them, and the host's audit
and the client's audit gain the plants of the ledger. The package seat's
0160, mirrored into the arrow's inherited folder, the server seat's
0172, the client seat's 0163, the host seat's 0159 and the design seat's
0023.

With this the repairs the owner ruled for on 2026-12-26 are landed. What
the measurement found beyond them stays as its record left it, for the
draft of the tool.

## What is refused, and what would reopen it

- Plants for the 25 breaks of those functions that still pass every step
  asked, and for the like of them through the rest of the audits. Left
  out, as the seats' records say. It reopens with the draft of the tool,
  whose ledger is where a break that changes nothing is told from a gap.
- Finishing the measurement of the client's audit and starting the
  host's. Left out. The lists come again from the tool, on the code as
  it then stands.
