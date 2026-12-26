# 0170. Run a long suite as shares side by side

Status: Accepted
Date: 2026-12-26

## Context

The workflow ran the suite as the last step of its one job, behind the
selftest, the audit, the lint and the type check, so a run lasted as
long as all of them one after another. Here the suite takes seconds. A
project built from this style, with a project of the client style kept
inside it, runs about 21,000 cases on its server side. It lands five
changes to a push under
[record 0162, Carry up to five commits in one branch, code among them](0162-carry-up-to-five-commits-in-one-branch-code-among-them.md),
and its owner asked why a push still waits a quarter of an hour on the
host.

## Evidence

Read on 2026-12-26 from the logs of four hosted runs of that project, by
their line timestamps. The runs took 9.6, 12.4, 16.1 and 12.1 minutes.
The server suite took 285 to 417 seconds over 755 to 810 files, 18 to 27
of those seconds before its first file, and the client suite 357 to 637
seconds over 318 to 353 files. What each job did beside its suite took
3.0 to 5.0 minutes, the selftest 1.9 to 3.3 of them, and a job spent 25
to 31 seconds on the server side and 11 to 14 on the client side up to
the end of its install.

Replayed on 2026-12-26 from those timestamps. Each file's time went to
the share its path falls in, the suite's start was charged whole to
every share, and each share's job was charged the install. With two
shares a suite the four runs come to 4.2, 5.4, 6.4 and 5.3 minutes, and
with three to 4.2, 5.4, 5.5 and 5.3. Four shares and six change nothing,
because the check job then sets the run's length. The slowest of three
server shares ran 36 to 49 seconds over their mean. The jobs' minutes,
each job rounded up as the host bills it, rise from 20 to 25 a run to 28
to 32 with three shares. This is a replay and no run.

Tried on 2026-12-26 at d172349, at the desk. The option cut this seat's
suite, then 72 cases in 15 files, into two, three and four shares. Every
share passed, and the shares together ran each case once.

Broken one point at a time on 2026-12-26, forty breaks of the option's
three functions. Thirty-three failed the option's suite and three failed
the linter. Four change nothing a run shows, the two arguments of a
minimum swapped, and the option's default, its placeholder and its help
words each dropped.

## Options considered

- Running the suite's files at once inside the one job. Refused, because
  the hosted machine of a private repository has two processors, pytest
  runs one process without a plugin this style does not carry, and a
  share is a machine of its own.
- Cutting the shares by each file's measured time. Refused, because the
  times would be a second record to keep true beside the runs, and equal
  counts by the hash of a path already left the slowest share under the
  check job's length.
- A step that writes the list of shares from one number. Refused,
  because the run already tells a job which entry it is and how many the
  list holds.
- Stopping the other shares when one fails. Refused, because a second
  failure would then wait for the next run to show.
- The selftest in a job of its own as well. Left out. It would take the
  replayed runs to 3.4 to 4.5 minutes for one more job a project, and it
  reopens when a project's selftest outlasts its slowest share.
- The same in the package and design seats. Left out, because no project
  of either has measured a long suite.

## Decision

The test setup carries one option, `pytest --share 2/3`, the second of
three shares. The files a run collected are sorted by the hash of each
file's path, so one folder's files spread over the shares, and the list
is divided into equal parts, the first ones a file longer. Every job of
a run collects the same files, so the shares together hold each file
once whatever order a job shuffles its cases into. A share that is no
index within its count is refused as a usage error, and a share that
holds no file fails the run. The suite gains ten cases over a scratch
project that carries a copy of the setup.

The workflow runs the suite in a job of its own beside the check job,
one job for each entry of a list of shares. The run tells each job which
entry it is and how many the list holds, so only the number of entries
counts and no share can go unrun, and every share runs to its end. The
list holds one entry here. A project adds an entry while its slowest
test job still outlasts its check job, and no further. It reads the
times from its own runs and states them in the record of that change.
The guide names the command, the map carries the rule, and the ledger
holds the claim.

## Consequences

A run here gains a job and waits no longer, since the suite's job ends
before the check job does. A project with a long suite sets its list and
waits for its slowest share or for its check job, whichever is longer. A
case that passes only because a case of another file ran before it in
the same process fails once the two fall in different shares, which is
the fault the shuffled order is there to show. Nothing in the gate reads
a run's times, so the count of shares is held by review. The suite here
makes fourteen runs of a scratch project and takes about five seconds
longer at the desk.
