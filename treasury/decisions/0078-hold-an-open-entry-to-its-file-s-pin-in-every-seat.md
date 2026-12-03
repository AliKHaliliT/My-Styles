# 0078. Hold an open entry to its file's pin in every seat

Status: Accepted
Date: 2026-12-03

## Context

The style's owner met a project built from a style that had re-aligned
and still held upstream entries its template had resolved, and its
agent, asked why they stood, answered that it had forgotten them. The
upstream file names the commit the project is aligned to and, on each
entry, the commit the entry was written against, and no seat's audit
compared the two, so the adoption gate's item on resolving entries was
held by the hand alone. The histories of eleven upstream files in six
projects built from the styles showed the same state nine times, an open
entry pinned elsewhere than its file, one of them through six states of
its file.

## Decision

- An open entry is pinned at the commit its file is aligned to. It is
  written against that commit, and one that stays through a re-alignment
  is re-verified against the new pin and its pin moved to it. The
  reporting document and the adoption document say so, as shared law in
  every seat.
- One check in every seat refuses an open entry whose pin and its file's
  cannot name one commit, the shorter abbreviation being the start of
  the longer, and leaves an arrow aligned at its host's own commit
  alone. The package seat's 0145, mirrored into the arrow's inherited
  folder, the server seat's 0155, the client seat's 0149 and the host
  seat's 0140.

## Options considered

- A second line for the commit an entry was last verified against, a
  reading from history, and a rule that a pin be no older than its
  file's. Each is refused in the seat records, the last because a
  project does not hold its template's history and cannot order two
  commits.

## Consequences

A project re-aligning to this commit finds every entry it left untouched
in red, and moves the pin of each entry it keeps. An entry pinned at the
template's head by a project aligned behind it is refused too, so the
project re-aligns first or pins the entry where it stands. Whether a
moved pin stands for a real verification stays review's.
