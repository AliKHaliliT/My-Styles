# 0162. Carry up to five commits in one branch, code among them

Status: Accepted
Date: 2026-12-23

## Context

A change that touched code landed alone, one branch, one gate, one push
and one hosted run for each, because
[record 0118, Carry up to five prose-only rules in one branch](0118-carry-up-to-five-prose-only-rules-in-one-branch.md)
let only prose share a branch. Its reason was that a red run over ten
changes names none of them. That rule was written where hosted minutes
cost nothing, and it weighed the waiting and never the price.

## Evidence

A project built from one of the family's seats, in a private repository
where hosted minutes are metered, landed 84 changes in 23 days, 72 of
them in two. Counted from each job's start and end as the host reports
them, every job rounded up to a whole minute, a landing's run on its
branch billed about 25 minutes and main's own run one, about 2,300 in
all, nine tenths of it in those two days. Every job ran on Linux. Of 89
runs on a branch five failed, three of them over one fault in the type
check on one night and two over tests.

## Options considered

- Keep one hosted run for each change to code. Refused, because the
  gate at the desk already reads each change's tree whole, and in those
  23 days five of 89 hosted runs failed, over three faults.
- Let a branch carry any number of commits. Refused again, because the
  search for a culprit grows with the branch, and five keeps it short.
- Let a change to the gate ride with others. Refused, because a broken
  gate passes whatever rides with it, and no later run says so.
- Run the gate's proofs less often to spare minutes. Refused, as the
  family refused to skip a check whose inputs did not change, since
  which inputs changed is the judgment that goes stale.

## Decision

A branch carries up to five commits, is gated whole and is pushed once.
A commit among them that changes code or its tests passed the gate at
the desk, on the tree as it stood at that commit, before the next was
made, so a red run over the branch is traced at the desk, commit by
commit, to the one that caused it. A change travels alone where it
touches the gate itself, a check, a setting a check reads, the workflow
or a tool, or a manifest or a lock that decides what is installed. Each
rule stays one commit with its own record, and one branch at a time
stands as it did. This record supersedes
the one named above.

## Consequences

A stage of work lands in a fifth of the hosted runs it took, history
and the records stay one to one, and a red run over a branch is settled
at the desk among five commits at most. A commit that main gains inside
such a branch was read whole by the gate at the desk and by no hosted
run of its own.
