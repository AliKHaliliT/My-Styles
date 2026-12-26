# 0161. Run a long suite as shares side by side

Status: Accepted
Date: 2026-12-26

## Context

The workflow ran the suite as a step of its one job, behind the
selftest, the audit, the lint and the type check, so a run lasted as
long as all of them one after another. Here the suite takes seconds. A
project built from this style, kept inside a project of the server
style, runs about 4,800 cases in 353 files. It lands five changes to a
push under
[record 0154, Carry up to five commits in one branch, code among them](0154-carry-up-to-five-commits-in-one-branch-code-among-them.md),
and its owner asked why a push still waits a quarter of an hour on the
host.

## Evidence

Read on 2026-12-26 from the logs of four hosted runs of that project, by
their line timestamps. The runs took 9.6, 12.4, 16.1 and 12.1 minutes.
This side's suite took 357 to 637 seconds over 318 to 353 files. What
the job did beside the suite took 3.0 to 5.0 minutes, and it spent 11 to
14 seconds up to the end of its install.

Replayed on 2026-12-26 from those timestamps, with the server side's
suite replayed beside it. Each file's time went to the share its path
falls in, and each share's job was charged the install. With three
shares a suite the four runs come to 4.2, 5.4, 5.5 and 5.3 minutes, and
more shares change nothing, because the check job then sets the run's
length. This is a replay and no run.

The runner's shares, read on 2026-12-26 in the source of the version the
lock holds, 4.1.12. It sorts the test files by the sha1 of each path
under the project's root and cuts the list into equal parts, the first
ones a file longer. Handed 353 files named as that project's are, it ran
each in exactly one of four shares, the shares the replay had used. This
seat's suite, 62 cases in 13 files, ran as 45 and 17 cases in two
shares.

Measured on 2026-12-25 on a copy of this seat's suite grown to 318 files
and held to two processors. Two workers inside the one job took 158
seconds where the runner's default took 302 on two separate processors,
and 208 where it took 280 on two threads of one.

## Options considered

- More workers inside the one job. Refused, because two workers on the
  hosted machine's two processors take a quarter to two fifths off the
  suite, by the measurement above, and a share is a machine of its own.
- A step that writes the list of shares from one number. Refused,
  because the run already tells a job which entry it is and how many the
  list holds.
- Stopping the other shares when one fails. Refused, because a second
  failure would then wait for the next run to show.
- The selftest in a job of its own as well. Left out. It would take the
  replayed runs to 3.4 to 4.5 minutes for one more job a project, and it
  reopens when a project's selftest outlasts its slowest share.

## Decision

The workflow runs the suite in a job of its own beside the check job,
one job for each entry of a list of shares, through the runner's own
option, `npm test -- --shard=2/3` for the second of three. The run tells
each job which entry it is and how many the list holds, so only the
number of entries counts and no share can go unrun, and every share runs
to its end. The list holds one entry here. A project adds an entry while
its slowest test job still outlasts its check job, and no further. It
reads the times from its own runs and states them in the record of that
change. The guide names the command and the map carries the rule.

## Consequences

A run here gains a job and waits no longer, since the suite's job ends
before the check job does. A project with a long suite sets its list and
waits for its slowest share or for its check job, whichever is longer.
The cut is the runner's own, so no case of this seat holds it, and a
release of the runner that cut otherwise would still run every file once
in a run whose jobs share one lock. Nothing in the gate reads a run's
times, so the count of shares is held by review.
