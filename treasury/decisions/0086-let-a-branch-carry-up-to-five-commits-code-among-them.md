# 0086. Let a branch carry up to five commits, code among them

Status: Accepted
Date: 2026-12-23

## Context

The family's landing rules let a branch carry up to five commits only
when every one changed prose alone, and a change that touched code went
up alone, one push and one hosted run for each. The reason given on
2026-10-17 was that a red run over ten changes names none of them. The
rule was written in a repository whose hosted minutes cost nothing, and
it weighed the waiting and never the price.

## Evidence

A project built from one of the family's seats, in a private repository
where hosted minutes are metered, landed 84 changes in 23 days, 72 of
them in two. Counted from each job's start and end as the host reports
them, every job rounded up to a whole minute, a landing's run on its
branch billed about 25 minutes and main's own run one, about 2,300 in
all, nine tenths of it in those two days. Every job ran on Linux. Of 89
runs on a branch five failed, three of them over one fault in the type
check on one night and two over tests.

## Decision

A branch carries up to five commits, is gated whole and is pushed once.
A commit among them that changes code or its tests passed the gate at
the desk, on the tree as it stood at that commit, before the next was
made, so a red run over the branch is traced at the desk, commit by
commit, to the one that caused it. A change travels alone where it
touches the gate itself, a check, a setting a check reads, the workflow
or a tool, or a manifest or a lock that decides what is installed. This
ruling supersedes
[0051](0051-let-a-branch-carry-up-to-five-prose-only-rules.md), whose
refusal of commits of any kind in one branch it lifts for code. The
package seat's 0151, mirrored into the arrow's inherited folder, the
server seat's 0162, the client seat's 0154, the host seat's 0150 and
the design seat's 0014.

Keeping one hosted run for each change to code was refused, because the
gate at the desk already reads each change's tree whole. A branch of
any length was refused again, a change to the gate riding with others
was refused, and so was running the gate's proofs less often to spare
minutes, as the family refused to skip a check whose inputs did not
change.

## Consequences

A stage of work lands in a fifth of the hosted runs it took, and a
project that re-aligns to this commit may batch its code from that
landing on. A commit that main gains inside such a branch was read
whole by the gate at the desk and by no hosted run of its own.
