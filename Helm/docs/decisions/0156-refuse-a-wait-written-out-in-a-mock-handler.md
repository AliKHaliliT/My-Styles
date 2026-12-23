# 0156. Refuse a wait written out in a mock handler

Status: Accepted
Date: 2026-12-23

## Context

The mock backend's handlers wait by the mock library's own clock since
[record 0155, Let the mock backend wait by its library's own clock](0155-let-the-mock-backend-wait-by-its-library-s-own-clock.md),
which found every suite that asked the backend waiting 300 milliseconds
for each answer and took the number out. That record left the rule
unheld, and a number written back passed every check, since nothing in
the gate read a handler's wait. The seat's rules ask a rule to land in
the strongest form its mistake allows, and a wait written out is a
mistake the linter can read.

## Evidence

Run on 2026-12-23 at 02a0df8. The lint configuration's suite gained nine
cases. Before the rule existed, the four that hand the linter a wait
written out in a handler failed and the rest passed. With the rule all
nineteen cases of the suite pass and the lint is clean on the tree. With
the number put back into the six handlers, the lint refused each of the
six lines. Eight breaks of the configuration, each one point, each
failed a case.

## Options considered

- Holding the rule in the docs audit, beside the ban on module mocking.
  Refused, because the audit reads a line by its letters and the linter
  reads the call itself, bare or through the library's name.
- Letting through the library's word for a wait that never ends.
  Refused, because a handler that never answers serves no page of the
  demo, and a suite that needs one places a handler of its own ahead of
  the backend's, outside this folder.
- A sentence in the rules. Refused, because the linter makes the mistake
  a failed gate, and a rule that lands there needs no sentence.

## Decision

In the mock backend's folder the linter refuses a call of the library's
wait that carries an argument, a number, a name or a mode, bare or
through the library's name, and the refusal says why. A wait written out
elsewhere, in a suite's own handler, is left alone. The environment rule
travels with the new one by name, because a block that adds a selector
for some files replaces the rule's whole list for them, and two cases
hold it in the folder and outside. The ledger holds the claim.

## Consequences

A wait written back into a handler fails the lint at the desk and in the
workflow, in this seat and in a project that carries its lint
configuration. A suite that holds an answer in flight does so in its own
file, as the schedule-arrival suite does.
