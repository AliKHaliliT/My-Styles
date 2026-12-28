# 0107. Stop a selftest at the first proof that fails, where asked

Status: Accepted
Date: 2026-12-27

## Context

[treasury 0104, Bring the docs audit under the tool, its run cut into shares](0104-bring-the-docs-audit-under-the-tool-its-run-cut-into-shares.md)
cut the docs audit's run into 20 shares, because each of its breaks was
asked of a whole selftest. The host's audit and the client's are to come
under the tool as well, with half as many breaks again as the docs
audit's and about the same number, and each would have brought as many
jobs or more to every hosted run of a branch.

## Evidence

The seats' records set it out. One proof that fails has answered for a
break, and most breaks are noticed by a proof that costs little. The
tool takes 128 seconds over 199 of the docs audit's breaks where it took
244, and its whole run catches and passes the same breaks as before.

## Decision

The selftest of the audit each seat carries takes the word --first,
which stops it after the first proof that fails, and lists its proofs
from the cheapest up. The package seat's 0163, mirrored into the arrow's
inherited folder, the server seat's 0175, the design seat's 0027, the
host seat's 0161 and the client seat's 0165.

The tool's docs target asks its selftest with the word, and its run is
cut into 12 shares where it was cut into 20.

## What is refused, and what would reopen it

- The word in the selftests of the two root audits and of the design
  audit. Left out. Their targets run in a few minutes as one job each.
  It reopens for any of them whose run grows long.
- The word in a gate or in a seat's own workflow. Refused, because there
  every rule that does not fire is wanted by name.
