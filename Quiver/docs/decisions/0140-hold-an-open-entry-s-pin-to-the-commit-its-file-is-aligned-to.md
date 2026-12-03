# 0140. Hold an open entry's pin to the commit its file is aligned to

Status: Accepted
Date: 2026-12-03

## Context

A project built from this template keeps one living file of what it has
for its style, and the file names two commits. Its first line names the
template commit the project is aligned to, and each open entry names the
commit it was written against. Re-alignment moves the first and resolves
every entry against it, deleting what the template now carries or
refuses and keeping what the template is silent on. Nothing compared the
two commits. The style's owner met a project built from a style that had
re-aligned and still held entries its template had resolved, and its
agent, asked why they stood, answered that it had forgotten them. The
adoption gate named the step and left it to the hand, and the ninety-day
horizon was the only check that would ever have named such an entry, a
season late and with the wrong advice.

## Evidence

Read on 2026-12-03, the histories of eleven upstream files in six
projects built from the styles held 89 states of the file. In nine
states an open entry was pinned at a commit other than its file's. In
seven of them the entry's pin was the older commit, an entry carried
through a re-alignment as it was written, and one entry sat through six
states of its file that way. In two the entry's pin was the newer
commit, the template's head, written by a project aligned behind it. Run
on the same day at 4b133e0, an upstream file aligned at one commit and
holding an open entry pinned at another passed the inquiry audit with no
finding.

## Options considered

- A second line on an entry that stays through a re-alignment, naming
  the commit it was last verified against, with its pin left as written.
  Refused, because the file would name three commits where two decide
  the question, and a line only a survivor carries is a line a hurried
  re-alignment forgets as it forgot the entry.
- Reading it from history, an entry older than the commit that last
  moved the aligned line and unchanged since. Refused, because a check
  that reads history binds only from its own arrival and walks the log
  on every run, while the file alone already holds both commits.
- Asking only that an entry's pin be no older than its file's, so an
  entry written against the template's head could stand. Refused,
  because a project does not hold its template's history, so its audit
  cannot tell an older commit from a newer one, and equality is the one
  comparison the file alone decides.
- Leaving it to the ninety-day horizon. Refused, because the horizon
  names a resolved entry a season late and advises re-verifying it, when
  the re-alignment that should have deleted it is the moment that knows.

## Decision

An open entry is pinned at the commit its file is aligned to. An entry
is written against that commit, and an entry that stays through a
re-alignment is re-verified against the new pin and its `Pin:` line
moved to it, which is the mark that the re-alignment looked at it. The
audit refuses an open entry whose pin and its file's cannot name one
commit, reading two abbreviations as one commit where the shorter is the
start of the longer, and the finding names both commits and what to do
with the entry. An arrow aligned at its host's own commit names no
commit, and its entries are not compared. The reporting document and the
adoption document carry the rule, and the adoption gate's list of what
the audit holds gains it. The form is a check that decides its own
question and gates, the strongest one here, since the file is prose and
no type or import can refuse a stale pin. Eight plants hold it, three
that must fail on the pin, four that must pass, and one for an entry
with no pin, which the selftest had not planted before, and twelve
breaks, each one point, each failed a proof.

## Consequences

A re-alignment that leaves an entry untouched is red on its own final
tree, and the finding names the two commits. An entry can no longer be
pinned at the template's head by a project aligned behind it, so such a
project re-aligns first or pins the entry where it stands. Whether a
moved pin stands for a real verification stays review's, as the honesty
of a re-dated stamp does. A project re-aligning to this commit moves the
pin of every entry it keeps in that same re-alignment.
