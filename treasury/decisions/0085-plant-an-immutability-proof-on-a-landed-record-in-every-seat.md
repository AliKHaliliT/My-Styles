# 0085. Plant an immutability proof on a landed record, in every seat

Status: Accepted
Date: 2026-12-18

## Context

Every seat's selftest proves that an accepted record is never edited by
editing one and reading what the audit says, and the audit reads such
an edit as a change against the last commit. The three proofs that
choose a record to edit took one from the folder or from what git
tracks, so a record written and not yet committed could be chosen. The
audit then saw a new file and no change, and the selftest named a
working rule as broken. The family's gate met it on 2026-12-15 over a
landing that was staged and not yet committed, in the design seat,
whose records were all new, and in the host seat, whose new record was
the first of its own to carry a relative link. Run again on 2026-12-18
over the same state, each of the two selftests named two rules as not
working.

## Decision

- Every seat's selftest plants its three immutability proofs on a
  record the last commit holds, and says a proof was skipped where that
  commit holds no fitting record. The package seat's 0150, mirrored
  into the arrow's inherited folder, the server seat's 0161, the client
  seat's 0153, the host seat's 0146 and the design seat's 0013.
- One proof in each of the three tools holds the choice against two
  planted records that sort before every real one, the first untracked
  and the second entered in the index alone. Fifteen breaks, five in
  each tool and each one point, each failed its proof.
- The audits themselves stand as they were. A record staged and not
  committed is still its author's to change.

## Options considered

- Committing before the selftest runs. Refused as the answer, because a
  project writes its first record before its first commit, and a proof
  whose verdict depends on the order of two commands at the desk says
  something false about a rule.
- Refusing an edit to a record that is staged and not committed.
  Refused, because a record is immutable from the commit that lands it.
- A repository of each proof's own making that holds a committed
  record. Refused, because the real tree's records prove the rule
  wherever one has landed, and a tree with none has no record to
  protect yet. A style that must prove the rule before its first commit
  reopens it.

## Consequences

A project re-aligning to this commit receives selftests whose verdict
on the immutability rule is the same before a commit and after it. A
project whose records are all new is told that the three proofs were
skipped, and the rule stands unproven there until a record lands.
