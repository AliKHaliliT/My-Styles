# 0109. Bring the host's audit and the client's under the tool

Status: Accepted
Date: 2026-12-27

## Context

Two audits were left outside the tool that breaks a check one point at a
time. Their proofs have been moved out of the tree and their gaps
planted, the host's by
[treasury 0106, Prove a rule's points without the tree, one plant a check](0106-prove-a-rule-s-points-without-the-tree-one-plant-a-check.md)
and the client's by its seat's 0164.
[treasury 0107, Stop a selftest at the first proof that fails, where asked](0107-stop-a-selftest-at-the-first-proof-that-fails-where-asked.md)
gave both selftests the word that makes a run over so many breaks short,
and
[treasury 0108, Prove in each audit the points its siblings prove](0108-prove-in-each-audit-the-points-its-siblings-prove.md)
carried over the points they lacked.

The host's audit asks nothing new of the tool. The client's is written
in another language than the tool reads.

## Evidence

Run on 2026-12-27 with the tool itself, on Linux, the copy standing as a
hosted checkout of a landing's branch does, 16 breaks asked side by
side. Of the host's 3,095 breaks the proofs catch 2,961 and pass 134, in
1,140 seconds. Of the client's 2,035 they catch 1,931 and pass 104, in
949. Each break that passes stands on a line of its audit's ledger, and
each line's reason was read against the code it speaks of.

One break of the host's audit had been judged harmless and was not. It
took the silence from a rule that is asked of another folder, and it
passed only while the tree held no record of its own yet to land, so its
line would have been right on one branch and wrong on the next. A proof
that makes the case itself catches it.

The lister was broken as well, one point at a time by its own listing.
While its selftest held one sample module it caught 386 of 989 breaks.
It catches 899 of 917 now that small patterns, modules and returned
expressions stand in it beside what each break makes of them, and what
decided nothing is out of the lister. Of the 18 that pass, 17 change no
answer, and one lets a second word pass beside --selftest, which the
selftest could show only by starting itself.

Reading those points by hand showed four faults no proof had. A group
with flags of its own was read from the wrong place, a construction that
stands as a statement was passed over, a sign before a name was taken
for an act, and an arrow that gives back an object was broken into a
block that gives back nothing. None of the four stands in the client's
audit, so its breaks are the same with them repaired.

## Options considered

- A parser of the client's language in this tool. Refused, because the
  seat's own compiler is installed wherever its audit runs and reads the
  language as the seat does.
- A second tool for the client's language, with its own runs and its own
  ledger. Refused, because only the listing of breaks turns on the
  language. What is asked of a break, and what a ledger says, does not.
- Cutting a scope that holds many breaks across shares. Refused, because
  a ledger's line may speak of a whole scope, and no share would then
  see all it speaks of. The client's largest scope holds 309 breaks
  where an even share would hold 254, so one share asks a fifth more.

## Decision

A target may name a lister, a command that is handed the file's path and
prints the file's breaks, each with its kind, its line, its scope, the
span of bytes it replaces, what takes the span's place and the words a
ledger knows it by. The tool holds each span to the file before it makes
any break, and refuses to judge where the lister fails or prints
anything else, with the reason named.

The client's lister stands beside the tool and reads the file with the
compiler the client seat installs. It names the same nine kinds of break
the tool finds in its own language, in the code the audit reaches when
it runs. It proves itself on texts of its own, and the target needs that
proof to end clean before a break is asked. It stands at the root, where
no seat's lint reads, so the client seat's job in the workflow holds it
to that seat's lint, the limit on a function's paths among its rules.

The host's audit is a target of ten shares and the client's of eight.
Each is proved by its own selftest, asked for the first failure, and by
its own run, with the family audit's run after them. The host's ledger
holds 134 lines and the client's 104. On two of the host's and 14 of the
client's the reason names a tree of another shape, or another system,
where the break would show, and leaves the line to review. The workflow
installs the client's packages for the client's shares alone.

All six audits of the family now stand under the tool.

## What is refused, and what would reopen it

- A line for a break whose verdict turns on what a branch brings.
  Refused, since the ledger would go red on a change that did nothing to
  the audit. Such a break is caught by a proof that makes the case
  itself.
- The client's lister in the client seat. Refused, because a project
  built from the seat carries what the seat holds, and the tool stays
  with the family.
