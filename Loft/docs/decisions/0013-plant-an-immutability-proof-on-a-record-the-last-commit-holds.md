# 0013. Plant an immutability proof on a record the last commit holds

Status: Accepted
Date: 2026-12-18

## Context

The selftest proves that an accepted record is never edited by editing
one and reading what the audit says. The audit reads such an edit as a
change against the last commit, so the record a proof edits has to be
one that commit holds. Three proofs choose a record, for a body edit, a
list-line edit and a link repair. The first two took the
lowest-numbered accepted record in the folder, and the third took the
first record git tracks that carries a relative link. A record written
and not yet committed, staged or not, could be the one chosen. The
audit then saw a new file and no change, and the proof reported that
the rule does not fire. The family's gate met it on 2026-12-15 in the
design seat and the host seat, run over a landing that was staged and
not yet committed. A check may never imply more than it decides, and a
line that names a rule as broken is a claim about that rule.

## Evidence

Run on 2026-12-18 over the tree of bf4bf28 staged on its parent, which
is the state the gate met, with the audits as 8c30ab7 has them. The
design seat's selftest named two rules as not working, both on that
seat's first record, which no commit held yet, and the host seat's
named two on a record of its own that was new in that landing. With the
change, the same run names no rule. The host seat's link repair lands
on a record the last commit holds, and the design seat's three proofs
each say they were skipped and why, since the last commit held no
record of that seat's at all.

## Options considered

- Committing before the selftest runs. Refused as the answer, because a
  project writes its first record before its first commit and may run
  the selftest there, and a proof whose verdict depends on the order of
  two commands at the desk says something false about a rule.
- Refusing an edit to a record that is staged and not committed.
  Refused, because a record is immutable from the commit that lands it,
  and until then its author is still writing it.
- A repository of the proof's own making that holds a committed record,
  as the alignment proof builds one. Refused, because the choice costs
  one question to git, and the real tree's records already prove the
  rule wherever one has landed. A second copy of the audit run in a
  second repository would prove it only for a tree with no landed
  record, which has no record to protect yet.

## Decision

Each of the three proofs chooses among the records the last commit
holds, through one function that asks git for them. Where that commit
holds no fitting record, the proof says it was skipped and why, as it
did in a tree with no accepted record. One proof holds the choice in the
package seat's audit, which this style carries byte for byte. It plants
two records that sort before every real one, the first untracked and
the second entered in the index alone, each accepted and carrying a
list line and a relative link, and none of the three choices may take
either. It joins the proofs that plant in the index, so an index git
cannot write stops it in git's words. Five breaks, each one point, each
failed the proof.

## Consequences

A selftest run over a staged tree judges the records it will judge
after the commit. A project whose records are all new is told that the
three proofs were skipped, and its immutability rule stands unproven
until a record lands. The three skip lines changed their words, so a
script that matched the old ones matches nothing.
