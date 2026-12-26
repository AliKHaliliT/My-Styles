# 0097. Prove every rule of the family audit on a plant of its own

Status: Accepted
Date: 2026-12-26

## Context

The family audit holds seven rules. Its selftest proved four of them,
the pins of the root's workflow, the landing page, the family's tools
and the list of fields. It proved nothing of the three the audit was
first written for, that every copy of a shared block is one text, that a
block an arrow carries matches its original, and that an inherited
folder is the original folder whole. Those three read the repository's
own tables and its own tree, so nothing could be planted for them short
of breaking the family's files. The measurement set out in
[treasury 0096, Prove the failing status of an audit that finds a problem](0096-prove-the-failing-status-of-an-audit-that-finds-a-problem.md)
found it, and this is the second of its repairs.

## Evidence

Measured on 2026-12-25 at d172349. Of 45 breaks, each one point, in the
three checks and the function that cuts a block from its file, 15 passed
every step of the gate. Thirteen were real, a finding silenced or a
comparison changed. The audit's own run over the sound tree was the one
step that made those checks, and a sound tree gives a finding nothing to
fire on.

Broken again on 2026-12-26 with the change. Of the same 45 breaks, 35
fail the selftest and 8 fail the audit's own run, which holds its own
readers to UTF-8. Two change nothing. Each swaps the two arguments of
the call that makes line endings one, on text whose line endings the
read has already made one.

## Decision

The three checks take the tree and the table they are held to, as the
four later checks take their tree, and the entry hands them the
repository's own. The selftest gains a proof for each, over folders of
its own making.

For shared blocks it plants copies that agree inside their anchors and
differ outside them and in their line endings, which must raise nothing.
It plants a copy that differs inside the anchors, a copy that is missing
and a copy without its opening anchor or without its closing one, and
each must raise its one finding and no other. A sound plant and a
differing one then go over the other three shapes a row of the table can
take, a block that opens its file, a block that closes it and a block
that is its whole file. For carried blocks it plants the same with
either file missing and either without its anchor, and for the carried
folder a record the copy lacks, a record it holds changed and a record
of its own.

The tables now say what a row is, so the type checker holds a planted
row to the shape of a real one. The audit's opening words said a block
passes when every copy is identical byte for byte, and they now say what
the checks do, which is to read past line endings.

## What is refused, and what would reopen it

- A plant for each row of the three tables. Left out. A row dropped from
  a table passes every step, because a table is the family's one word on
  what is shared. It reopens with a second source for that list.
- Taking the call that makes line endings one out of the three checks.
  Left as it is. It changes nothing a run shows, and it says at the
  comparison what the comparison reads past.
