# 0099. Plant the gaps a run of breaks showed in the two root audits

Status: Accepted
Date: 2026-12-26

## Context

The measurement set out in
[treasury 0096, Prove the failing status of an audit that finds a problem](0096-prove-the-failing-status-of-an-audit-that-finds-a-problem.md)
left the tool it was made with to the owner, and the owner ruled on
2026-12-26 that it is to be built and landed. The tool breaks an audit's
own code one point at a time and asks the audit's proofs of each break.
Before it can hold an audit to a ledger, every break that audit's proofs
let pass is either caught by a new plant or judged to change nothing.
The family audit and the treasury audit are the first it is run over,
since a run over both costs minutes. This change plants their gaps, and
the tool and the two ledgers follow as a landing of their own.

## Evidence

Run on 2026-12-26 over the tree at e2b29cf, in copies under the system's
temporary folder. Of the 534 breaks of the family audit's check code,
its selftest and its own run caught 389 and passed 145. Ninety-five drop
a row or a file from one of its three tables. Twenty-one were gaps, a
rule that could go wrong with every proof still passing.

- A tag on a uses line that stands under a step's name, with no dash of
  its own, a reference one character longer than a pin, and a tag in a
  workflow named .yaml.
- A local action, a container image, a file in the workflows folder that
  is no workflow, a folder named like one and a tree with no workflows
  folder, each of which the rule must leave alone and no proof showed it
  leaving alone.
- A version comment with no space after its sign, and one with no letter
  before its number.
- A heading a level below a field's, which the list of fields owes no
  row.
- A tool with no entry, an entry that holds its docstring alone, and an
  entry that opens with a condition, a bare name or another object's
  call. A reader whose words are no constants. A call of the subprocess
  module that runs no program, and a runner some other object carries.

Of the 214 breaks of the treasury audit, its selftest and its own run
caught 125 and passed 89. Five were gaps. The whole check of the index
could be taken out of a run, since the proofs called the check and never
the run. A research record's bold names could count as findings. A wrap
that opens behind a whole name on its line, the line a finding names,
and prose under the table were read by no proof.

With the change the family audit's proofs catch 410 of its 534 breaks
and the treasury audit's 130 of its 214.

## Decision

The proof of the pins is written again over folders of its own making, a
row for each shape above, and it no longer writes into the tree's own
workflows folder. Each sound shape must raise nothing and each defect
its one finding. The proof of the tools gains eight plants and the proof
of the fields a heading below a field's. The treasury audit gains a
proof that runs it whole over a treasury of two studies, with the index
bare, with a stale row and sound, and its reader's sample gains a whole
name ahead of the wrap.

## What is refused, and what would reopen it

- A proof inside a selftest that the selftest itself runs and that its
  count reaches the status. Tried and taken out. A selftest that never
  runs makes none of its proofs, this one included, so only a reader
  outside it can tell. The tool reads the closing words of each step for
  that.
- The same gaps in the pin rule the docs audit, the host's audit and the
  client's audit each carry. Left for the landing that brings each of
  those audits under the tool, where its own run names them.
