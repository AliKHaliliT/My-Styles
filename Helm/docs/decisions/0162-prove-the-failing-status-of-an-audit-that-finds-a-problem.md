# 0162. Prove the failing status of an audit that finds a problem

Status: Accepted
Date: 2026-12-26

## Context

A workflow reads one thing of an audit's run, the status it ends with.
Every audit of the family ends with a failing status when it finds a
problem, and no proof held that. A selftest proves that each rule raises
its finding, by calling the checks or by reading what a run printed, and
none asked a run that found something how it ended.

## Evidence

Measured on 2026-12-25 at d172349, at a Windows desk. In each of the six
audits the family carries, the docs audit of the package, server and
design seats and the arrow, the host's audit, the client's, the design
audit, the family audit and the treasury audit, the status a run ends
with on a finding was changed from one to zero. Every selftest still
said that every rule fires. The docs audit so changed, run over a tree
whose guide names a document that does not exist, printed two problems
and ended with status zero, and its selftest, the linter, the type
checker and the family audit all passed that copy. The adoption
rehearsal asks each seat's audit to pass in a child and asks no audit to
fail.

In the family audit a check taken out of the entry function passed every
step as well, each of its seven checks in turn, since that audit keeps
no list its proofs are judged through.

Broken one point at a time on 2026-12-26 with the change, where each
audit's entry reports and ends a run, 81 breaks in the five Python
audits. Fifty-four fail a selftest. At d172349 six of the docs audit's
twenty-one did, and none of the family audit's, the treasury audit's or
the design audit's, and the host's entry had not been measured. Of the
27 that still pass, five end a clean run with a failing status, which
the audit's own step in the gate catches. Twelve sit in advice, seven in
the words printed over a sound tree, and three drop the line that heads
the checks not run. The client's entry, its failing status made a
passing one, fails its selftest.

## Options considered

- Asking the status of a run some proof already makes, inside that
  proof. Refused, because each such proof has a subject of its own, and
  a line asked in passing leaves with the proof it sits in.
- A tree built to hold one planted defect. Refused, because a folder
  that holds nothing but the audit already holds several, every audit
  names them and stops on no error of its own, and such a folder needs
  nothing a seat's tree might lack.
- Proving the selftest's own status too, that a selftest which finds a
  rule not firing ends with a failing status. Left out. It takes a copy
  of the audit with one check broken, which is a planted break of the
  audit itself, and it reopens with a tool that plants such breaks.

## Decision

Each audit's selftest gains one proof. A copy of the audit is placed
alone in a folder of the proof's own making and run there, and it must
name what the folder lacks, print its closing line of problems and end
with status one, and a run that stops on an error of its own fails the
proof. The treasury audit's finding there is its missing index, which no
plant held before. The family audit's folder also holds one record of
the style an arrow inherits from and one workflow that names an action
by a tag, so each of its seven checks has something to find, and the
proof asks for a finding of each.

## Consequences

A change that lets an audit's entry end clean on a finding now fails
that audit's selftest, and so does a check taken out of the family
audit's entry. Each selftest starts one more interpreter. The status of
a selftest that finds a rule not firing is still held by review alone,
and so are the words an audit prints over a sound tree.
