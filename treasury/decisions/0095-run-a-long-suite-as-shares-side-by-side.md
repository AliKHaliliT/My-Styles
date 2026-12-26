# 0095. Run a long suite as shares side by side

Status: Accepted
Date: 2026-12-26

## Context

A change lands by its branch's hosted run, and that run repeats what the
session ran at the desk. The owner of a project built from the server
style, with a client project kept inside it and its sessions working on
a hosted machine, asked two things. Why the run repeats the desk at all,
and whether the host could keep only what cannot be tested at the desk,
with a copy of the hosted machine doing the rest. The family had weighed
the run's cost in
[treasury 0086, Let a branch carry up to five commits, code among them](0086-let-a-branch-carry-up-to-five-commits-code-among-them.md),
and the owner now asked for the wait, the minutes being no trouble.

## Evidence

Read on 2026-12-26 from that project's hosted runs. Of 180 runs of its
session's branch, five ended red on pushes the session had sent to land,
over three causes. The type checker refused a file none of three pushes
had touched. A case leaned on how one build of SQLite leaves the bytes
of a deleted row. A case looked for a Python on the machine and found
one the session's machine lacks. Each was an ordinary case of the suite
or step of the gate, and none could have been named beforehand as one
the host alone can run. On one day the session moved main twice without
a green run, and main's own run was what showed it.

Read and replayed the same day from four of its runs, as the server
seat's record and the client seat's set out. A push of five changes
waited 9.6 to 16.1 minutes, most of it on two suites of 5 to 10 minutes
each that ran behind the other steps of their jobs. With each suite cut
into three shares that run side by side the four runs come to 4.2 to 5.5
minutes, at 28 to 32 billed minutes where they took 20 to 25. More
shares change nothing, because the other steps then set the run's
length.

## Decision

The hosted run stays whole. It is the one verdict on a commit that the
worker did not give, on a machine the worker did not prepare, and what
cannot be tested at the desk is that agreement, which covers the whole
gate and no list of cases.

A long suite runs as shares, one job a share and side by side. The
server seat's test setup cuts the shares and the client seat's runner
cuts its own, each by the hash of a file's path, and each seat's
workflow runs its suite in a job of its own beside the check job, one
job for each entry of a list. The list holds one entry in the template.
A project adds an entry while its slowest test job still outlasts its
check job, and no further. The owner took the price in billed minutes
for the shorter wait. The server seat's 0170 and the client seat's 0161.

This is the craft of two seats and no law of every seat, under
[treasury 0060, Scope the every-seat rule to the law every seat mirrors](0060-scope-the-every-seat-rule-to-the-law-every-seat-mirrors.md),
since the gate makes nothing faster without a measurement that demanded
it and the two suites measured are a server's and a client's.

## What is refused, and what would reopen it

- Keeping on the host only what cannot be tested at the desk. Refused,
  for the reason the decision gives. It reopens with a way to name,
  before a run, the cases a second machine would fail.
- A copy of the hosted machine at the desk as the run of record.
  Refused, because a run the worker starts and reads is the worker's
  word. A session may rehearse on such a copy before it pushes, and a
  red run grows rarer for it.
- A machine of the owner's own registered with the host. Left to a
  project's owner. The host still starts the run and keeps its record,
  so the family rules nothing on whose machine runs it.
- The selftest in a job of its own, and shares in the package and design
  seats. Left out, as the seats' records say, each until a measurement
  asks for it.
