# 0084. Keep unnamed experimental lint rules out of the tooling job

Status: Accepted
Date: 2026-12-18

## Context

The workflow job that lints the family's own tooling installs the newest
ruff and ran it with preview on and no limit, so every experimental rule
a release added judged the tooling from the day it shipped. On
2026-11-09 the experimental context-manager-iterator refused a return
annotation the desk's older linter had passed. On 2026-12-18 the
experimental noqa-comments, new in ruff 0.17.8, refused five suppression
comments in the host's copy of the edition tool, on a branch that
changed one README, and main's bytes failed the same way at the desk.
Each of the five names its rule's code and carries its reason on the
line above, which is the form every artifact seat's settings ask of a
reviewed call.

Preview was on in the job for one reason, the nesting-depth rule, which
still sits in ruff's preview set. The seats' settings turn preview on
for that rule and say that no other experimental rule joins the
selection, and under 0.17.8 every seat's lint passed. The job's command
never said it.

## Decision

- The tooling job's ruff command sets explicit-preview-rules, as the
  seats' settings do. Preview stays on, the nesting-depth rule the
  command names is the one experimental rule it takes, and the exemption
  for the edition tool's suppressions stands.
- Nothing else moves. The five comments stay as written in all five
  copies of the edition tool, and the job still installs the newest
  ruff.

Measured under ruff 0.17.8, the setting takes 52 experimental rules out
of the job's selection, 524 to 472. The command then passes on the
family's tree, still refuses a block nested six deep, and still reads
the edition tool's suppressions as unused once the exemption is taken
away. On the bytes of 2026-11-09 it no longer raises
context-manager-iterator.

## Options considered

- Exempting the edition tool from the one rule. Refused, because it
  answers the rule that arrived and leaves the job open to the next, and
  it would be the second exemption the job carries for one file.
- Rewriting the five comments in the form the rule asks for. Refused
  while the rule is experimental. The edition tool is one text in five
  folders, the seats' settings name the form the comments have, and a
  rule ruff has not settled can still change. The question returns the
  day the rule leaves preview and a selection of the family's takes it.
- Holding the job's linter to one version. Refused, because every seat
  installs the newest ruff too and takes its stable rules as they come,
  and a pin on the one job would leave it judging by another linter than
  the seats and the desk. A stable rule that reddens the job on lines no
  landing touched reopens it.

## Consequences

A release's experimental rules no longer reach the family's tooling.
Unspecified-encoding is among the 52 that leave, and the family audit
holds the tools to UTF-8 by their syntax trees since treasury 0079 and
treasury 0081. A stable rule a release adds to ruff's default selection
still reaches the job the day it ships, as it reaches the seats.
Datetime-timezone-utc, which reddened the job on 2026-10-09, is of that
kind, raised by 0.17.8 on that day's bytes with preview off. The desk
sees what the job sees only while its ruff is as new as the runner's.
