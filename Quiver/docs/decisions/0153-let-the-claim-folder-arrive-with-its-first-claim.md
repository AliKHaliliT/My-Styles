# 0153. Let the claim folder arrive with its first claim

Status: Accepted
Date: 2026-12-23

## Context

The review folder and the arrow folder join the spine with their first
entry since
[record 0034, Let arrow and review folders arrive with their first entry](0034-let-arrow-and-review-folders-arrive-with-their-first-entry.md),
written when a fresh inquiry still began with one conjecture, so that
its claim folder always held a file. Since
[record 0073, Put an aim over numbered questions and bind the ledger to them](0073-put-an-aim-over-numbered-questions-and-bind-the-ledger-to-them.md)
a question may stand as not yet conjectured, so an inquiry can be born
with questions alone, and git holds no claim folder for it. The
rulebook's spine table still named the claim folder as a path every
project carries, and the record rules named it the same way, both in
files a project carries frozen. A project built from this style reported
that a fresh checkout of such an inquiry failed its audit until an empty
folder was made by hand.

## Evidence

Run on 2026-12-23 at 02a0df8, in a child of this template shaped as
adoption shapes one, with its conjecture, its claim folder, and the
guide's row and the README's link to that folder taken out, checked out
with bare line feeds. The audit named the claim folder as a path that
does not exist at line 54 of the rulebook and at line 11 of the record
rules, and named nothing else. Its own checks already take the folder's
absence and name the pin check as not run. The rehearsal built its child
with one conjecture and with carriage returns, so it met neither half.
In a checkout with carriage returns the two findings do not show,
because git, at version 2.56 here, reads a blank line of such an ignore
file as a pattern that covers any path named with a trailing slash, and
the audit reads a path the ignore file covers as withheld.

With this change the audit passes in that child and its selftest fires
every rule, and the whole rehearsal passes with the child built in it.

## Options considered

- Tracking a placeholder in the claim folder. Refused as the record
  named first refused it, because a file that says nothing is a tracked
  byte the family forbids.
- Exempting the claim folder from the path check. Refused as that record
  refused it, because the check is right that a path a document names
  exists, and it was the rulebook that named a path it should not have.
- Leaving the empty folder to each project's setup. Refused, because a
  fresh checkout is the tree, and a step every checkout must remember is
  a rule nothing holds.

## Decision

The claim folder joins the spine with its first claim, the fourth folder
to do so. The rulebook says so in place of its spine row, the record
rules name the folder as a folder under docs, and its row enters the
guide's index when the folder appears, as the other three do. The
rehearsal builds this seat's child a second time, as an inquiry stands
before its first conjecture, questions alone, with no claim folder and
no edition folder, checked out with bare line feeds, and holds its audit
and its selftest to pass there.

## Consequences

An inquiry can be born with questions alone and pass in any checkout. A
project that has no claim yet keeps the guide's row and its README's
link out until its first claim, and one left in is named by the audit in
a file the project may edit. The next sentence that names a folder a
young inquiry lacks fails in the rehearsal before it fails in a project.
