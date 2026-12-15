# 0007. Prove every design check on a planted break

Status: Accepted
Date: 2026-12-15

## Context

The third rule says every test proves it can fail on a deliberately
broken design. The family already holds that a test is proved by the
failure it catches, and carries the proof in review, by a mutation made
in thought or in a scratch copy. A design check deserves more, because
its failure mode is quiet. A check that reads the wrong file, or a
number that does not depend on what it claims to, passes forever.

## Evidence

The harness was first run on the demo on 2026-12-14, ten requirements
with one planted break each. Nine breaks were refused by their limits.
The tenth was not. Requirement R4 limits how far the tolerance corners
move the cutoff, at most 100 Hz, and measures 64.48 Hz as drawn. Its
first break raised the first capacitor's tolerance from 5 to 20 percent,
and the run on the broken design measured 68.45 Hz and passed, so the
harness failed the suite with the words that a test that cannot fail
proves nothing. At 30 percent it measured 78.27 Hz. The capacitor moves
the filter's natural frequency and its sharpness in opposite directions,
and the two nearly cancel at the frequency where the gain is 3 dB down.
The break was moved to the first resistor's tolerance, 1 to 20 percent,
which measured 180.41 Hz and was refused.

The harness's selftest builds a project of its own making with 19 checks
that each go wrong in one way and requires every one to come to what its
rule says, on the drawn design and on the broken one, with every tool
demanded and without, and through a run that accepts. The harness holds
16 findings of its own. Each was taken out in turn, one at a time, and
the selftest noticed every one.

## Options considered

- A second test for each requirement, written by hand, that builds a
  broken design and asserts the first test's failure. Refused, because
  the second test is free to break something the first never reads.
- Mutation of the design by a tool that perturbs every value. Refused,
  because most perturbations of a real design are harmless by intent,
  and a suite that must fail on all of them holds the design to its
  drawn values and not to its requirements.
- One break named in the brief for each requirement, and the same test
  run again on a copy of the design that carries it. Accepted.

## Decision

Each requirement plants one break, which names a file of the design, a
text that stands in it exactly once, and what to put in its place. The
harness runs every design check twice. On the design as drawn the number
must lie within the limits. On a copy with the break planted the run
passes only when a limit refuses the number. A check that passes on the
broken design fails, and so does a check that fails there before a limit
judged its number, since a break must leave the design measurable for
the failure to be the limit's. A break whose text no longer stands
exactly once is stale, and the run says so.

The design audit holds the break's form and that its text stands once.
The harness holds the refusal. The form is a check that gates, the
strongest here, since nothing can make a test sensitive to what it
claims to read.

## Consequences

A design check that cannot fail does not survive its first run, and the
evidence above is that case caught on the first day. The break is one
point and proves the check against that point alone. Whether it is the
point that matters, and what other breaks would slip through, stay
review's, as they do for any test. Every design check costs two runs of
its tool, which the demo pays in one more simulation and one more solid
for each requirement.
