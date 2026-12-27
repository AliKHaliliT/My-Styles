# 0102. Bring the design audit under the tool, each target a job

Status: Accepted
Date: 2026-12-27

## Context

[treasury 0100, Break the root audits one point at a time and judge what passes](0100-break-the-root-audits-one-point-at-a-time-and-judge-what-passes.md)
landed the tool over the two root audits, and
[treasury 0101, Plant the gaps a run of breaks showed in the design audit](0101-plant-the-gaps-a-run-of-breaks-showed-in-the-design-audit.md)
planted what a run showed in the design audit. This change brings that
audit under the tool. With a third target the tool's one job would
outlast every other job of the hosted run, so the run is cut by target.

## Evidence

Run on 2026-12-26 on Linux over this change's own tree. Of the 560
breaks of the design audit's check code its selftest, its own run and
the family audit's run catch 540 and pass 20, and the ledger accepts
those in 20 lines. A run over it takes two minutes there with twelve
copies. At a Windows desk the audit's selftest takes thirty seconds a
try where it takes about one on Linux, which is what a break costs.

In the hosted run of the tool's own landing, 52052771444, the tool took
4 minutes 24 seconds over the two root audits in one job of four
processors, the longest job of that run.

## Decision

The design audit is a target of the tool, with its ledger at
`scripts/breaks/design.txt`. Its proof is its selftest, its own run and
the family audit's run, since it is one of the family's tools.

The tool names its own targets when asked, and the root workflow asks it
and runs one job for each target, side by side, every one to its end. A
target the tool gains is run without a second list to keep, and a run in
which the tool names no target goes red on a name that is none.

## What is refused, and what would reopen it

- A list of the targets written in the workflow. Refused, because a
  target added to the tool and not to that list would be run nowhere,
  and nothing would say so.
- One target cut into shares across jobs. Still left out. It reopens
  with the docs audit, whose run outlasts any one job.
