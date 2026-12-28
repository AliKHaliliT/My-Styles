# 0110. Save unfinished work on a branch of its own

Status: Accepted
Date: 2026-12-28

## Context

The landing law was written for a working tree that stays. Since then
the family has been used from hosted sessions, whose machine pauses when
it stands idle and may be reclaimed before anybody returns.
[treasury 0065, Dispose of four entries from a server-style project at 05807a1](0065-dispose-of-four-entries-from-a-server-style-project-at-05807a1.md)
took up two things such a worker meets, a remote that refuses deletions
and a private ledger that does not persist. The work itself was left
out. Nothing is pushed before the gate has passed, so whatever a session
had in hand was lost with its machine.

The owner asked for a way to keep it, a branch of work in progress
perhaps, that would hold where several people's agents work in one
repository at once.

## Evidence

The seats' records of this day hold the trials, a tree saved, its
machine deleted and the work brought back whole, and the breaks asked of
each tool. In the family's own terms two facts decided the shape.

A commit of unfinished work on the branch is not harmless here. The
checks read history, so a draft record committed twice reddens its
branch for good, and
[treasury 0086, Let a branch carry up to five commits, code among them](0086-let-a-branch-carry-up-to-five-commits-code-among-them.md)
lets a branch hold only commits that passed the gate.

The workflow runs on every push, and a run of this repository is some
fifty jobs. A save after every message would start one each time.

## Options considered

The seats' records weigh the ways of saving. For the family the question
was where the tool lives.

- A rule alone, with the git commands written out. Refused, because the
  safe form is a dozen commands with an index of its own, and a worker
  about to stop would shorten them.
- The tool in this repository alone. Refused, because the work that is
  lost is a project's, and a project carries what its seat holds.
- The tool in the seats that see hosted use. Refused, because any seat
  may be worked on from a hosted machine, and a law that differs by seat
  is one a worker has to look up.

## Decision

Every seat carries the tool, in Python where the seat's tools are Python
and in JavaScript in the client seat, the two alike in what they do and
say. The four Python copies are one text and the arrow's is the package
seat's, which the family audit holds, as it holds the tool to the
family's way of reading and printing UTF-8. The two new rules of landing
are one text in all six documents, and the guide of each seat gives the
commands in its own form.

The workflows of the seats and of this repository leave every branch
under `save/` out by its name, and name the tags beside it, since a list
of branches alone would stop the runs a tag starts. Their landing job
lists the saves the remote still holds, the oldest first, and decides
nothing by it.

## What is refused, and what would reopen it

- Deleting saves by age, from a workflow or a tool. Refused, because a
  save that has stood long may be the one copy of a person's work, and
  only that person can say it is not.
- A run of the gate over a save. Refused, because unfinished work is
  expected to fail it.
- A tool that commits or lands what it brings back. Refused, because the
  gate judges a landing, and a green from another machine judged another
  tree.
