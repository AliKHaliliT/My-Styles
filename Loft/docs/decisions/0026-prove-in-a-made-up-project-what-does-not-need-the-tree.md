# 0026. Prove in a made-up project what does not need the tree

Status: Accepted
Date: 2026-12-27

## Context

The docs audit proves a rule in one of three ways. It plants a defect in
the tree and runs its checks over the tree. It runs a copy of itself
over a project of the proof's own making. Or it hands a rule a text of
the proof's own. The first is the oldest, and every run it makes reads
the whole tree, so what it costs grows with the project. In a project of
some size the selftest is most of what a landing waits for.

The owner asked on 2026-12-27 that the proofs which plant in the tree be
gone through once more, and that each one which does not need the tree
move to a made-up project, quality before speed. A proof that needs the
tree to be a proper proof stays in it.

## Evidence

Counted and timed on 2026-12-27. The selftest made 132 runs of its
checks over the package seat's tree, nine of them of the whole audit. On
Linux, with nothing running beside it, it took 7.5 seconds in that tree
and 33.5 in a copy of the tree grown to 2,348 files and 861 records, so
most of a large project's wait was the tree's size.

- Eight of the nine runs of the whole audit belonged to six proofs of
  what every check must leave alone or read past. These were a project
  kept inside, a guide the editions lay over a cut, a file declared
  generated, a path the ignore file holds, a record's number beside the
  same number with its owner, and a byte outside UTF-8 in the files the
  byte rule spares. Each read a few words of what the run said.
- Three tables planted one row to a run, thirteen rows, five and eight,
  and the state file's three plants took a run each.
- The speller was run over the whole tree three times, for a misspelling
  in the readme, one in a file git does not track and one the project's
  own list of terms names.
- A flat document that the list of living documents does not name took a
  run of five checks.

What needs the tree is one thing, that each check, as the audit's own
list runs it, fires on this tree's own files. One plant for each check
shows it. A further point of a rule, and what every check must leave
alone, turn on the audit's own text and on nothing the tree holds.

## Options considered

- Keeping the runs of the whole audit in the tree, because a plant every
  check must leave alone is judged by the whole audit. Refused. A copy
  of the audit run over a made-up project is the whole audit, each check
  in the list's order, and there every line it prints is read, where the
  runs in the tree looked for a few words.
- Moving every plant out of the tree. Refused, because then nothing
  would show that a check fires on this tree's own files, and a project
  whose own settings silenced a rule would still pass. Each check keeps
  a plant in the tree. Two that lost theirs with the six proofs gain one
  each, and the one check that never had one is proved in a repository
  of the proof's own making as it was.
- Planting a table's rows one to a run, so each finding is seen alone.
  Refused for one run with every row standing. Each finding names its
  own file, and a rule that stopped at its first finding would pass row
  by row and fails with the rows together.
- Moving the proof of the speller's reach. Left in the tree. It hands
  the pass a limit of the proof's own to cut the paths at, which a copy
  run as a command cannot be handed.

## Decision

The six proofs of what the audit leaves alone, the three of the speller
and the one of the unlisted document are plants in the two made-up
projects the selftest already ran a copy of the audit over, the one that
is wrong at each point and the one every check passes. No run is added.
The first of the two is now read whole, every finding and every advice
by the words it opens with, so a finding it was not due fails the proof
as a finding it lacks does.

The three tables and the state file's plants each stand whole for one
run. Two rows of the untracked plants moved to paths of their own, since
each had shared its path with another row.

Every check that fired on a plant in the tree still does. The check of
projects kept inside gains a row among the tracked plants, and the byte
rule is named by the proof of the tracked edges, which already planted a
file with such a byte.

## Consequences

The selftest makes 98 runs of its checks over the package seat's tree
where it made 132, one of them of the whole audit where nine were. On
Linux, with nothing running beside it, it takes 5.0 seconds in that tree
where it took 7.5, and 9.9 where it took 33.5 in the copy grown to 2,348
files. At a Windows desk it takes 22.8 seconds where it took 30.5. The
audit is 5,206 lines where it was 5,409.

The selftest no longer writes to the tree's attributes file or to its
list of terms, and it plants in the index in four proofs where it did in
nine.

The tool that breaks this audit one point at a time catches what it
caught and passes what it passed, 1,832 and 153 of 1,985 breaks, so its
ledger stands as it was.
