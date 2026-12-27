# 0100. Break the root audits one point at a time and judge what passes

Status: Accepted
Date: 2026-12-26

## Context

A proof shows that a rule fires. Whether the proofs would notice the
rule going wrong is a second question, and a landing has answered it by
hand, breaking its own change against the test rule's closed list and
watching a proof fail for each break. The measurement set out in
[treasury 0096, Prove the failing status of an audit that finds a problem](0096-prove-the-failing-status-of-an-audit-that-finds-a-problem.md)
showed where the hand does not reach, which is code no landing is
working on. The owner ruled on 2026-12-26 that the tool the measurement
was made with is to be built and landed in the shape its verdict gave, a
tool with a written ledger and no blind gate.
[treasury 0099, Plant the gaps a run of breaks showed in the two root audits](0099-plant-the-gaps-a-run-of-breaks-showed-in-the-two-root-audits.md)
planted what its first runs found in the family audit and the treasury
audit, and this change lands the tool over those two.

## Evidence

Run on 2026-12-26 at a Windows desk, over this change's own tree. Of the
535 breaks of the family audit's check code its proofs catch 413 and
pass 122, and its ledger accepts those in 29 lines. Three of the lines
cover the rows and files dropped from its three tables, which is most of
what passes. Of the 214 breaks of the treasury audit its proofs catch
149 and pass 65, and its ledger accepts those in 12 lines, eight of them
for the advice on a colon splice, which decides nothing. A run over both
took about four minutes with eight copies. In a copy checked out on
Linux the same ledgers hold, and a run takes under four minutes with
four copies. The tool's list of breaks is the measurement's own, break
for break, on the five audits written in Python.

The tool's selftest plants a tree of its own with a checker, a proof and
a ledger. Of that checker's 27 breaks the proof must catch 22 and pass
five. Nine of the 22 leave the tree unfit for the next break, with a
file or a folder left behind, a tracked file changed, or one removed
with the two folders above it, and the next break is judged rightly only
where the copy was put back. Five are caught only by the words a step
must print, three that keep the proof from running and two that keep a
run from giving its verdict, and one only by the status a step ends
with. A copy of the tool run over that tree ends clean with the ledger
whole. It names what is wrong and ends with a failing status with a line
of the ledger gone, with the ledger missing or unreadable, and with the
tree unfit.

Broken one point at a time on 2026-12-26 against that selftest, the
tool's own code for the ledger, the copies, the verdict and the entry.
The selftest caught 206 of 314 breaks as first written and catches 262
of 317 as landed. The 55 that pass are options of a call that the family
audit's rule for tools holds or that change nothing, limits of time and
counts of copies, statements that only save work, and four things no
proof shows. Those four are a step that outlasts its limit, the
environment a step runs in, a function that is asynchronous or declares
a global in the reading of what an entry reaches, and a link inside a
copy. The lister was not broken this way. It was compared with the
measurement's lister, break for break, over five audits.

## Decision

The family keeps a tool of its own, `scripts/break_points.py`. It takes
one of the family's checks, changes it at one point, runs the check's
own proofs over a copy of the tree, and sees whether they still pass.

- What is changed is the check's own code, everything its entry reaches
  without passing through its selftest or a proof. The breaks are the
  test rule's closed list, nine kinds, each one replacement of one span
  of the file.
- Nothing is written to the working tree. A break is made in a copy of
  the tracked files and of the repository's own folder under the
  system's temporary folder, a copy is put back after each break, and
  the copies are removed at the end.
- A step of a proof is a command and the words it must print, so a
  selftest that ends clean without having run is no pass.
- A break the proofs let pass is a gap, which gets a plant, or a change
  that alters nothing a run can show, which a person judges and enters
  on the target's ledger with the reason. A ledger names a break by its
  scope, its kind and its words and never by its line, and a star covers
  a table's rows or a scope that only advises.
- The command passes when every break that passes stands on the ledger
  and every line of the ledger still names a break that passes.

The family audit and the treasury audit are its first two targets, with
their ledgers under `scripts/breaks/`. The root workflow runs the tool's
selftest, which it reads by its closing words, and the tool, as a job of
its own. The job gates, since both ledgers are whole. The tool stands on
the family audit's list of tools and under the root's lint and type
check.

## What is refused, and what would reopen it

- The tool in a seat's gate or in a child's. Not ruled here. The seats'
  records on the test rule refused it for the template, and they stand.
  The audits the seats carry come under this tool one landing at a time,
  each with its run, its plants and its ledger, and none of that puts
  the tool into a seat's tree.
- A line on a ledger for a gap. Refused. A gap gets a plant, and a
  ledger holds only what a person judged to change nothing, to decide
  nothing or to be the family's one word.
- Asking the linter and the type checker of each break. Left out,
  because their verdicts move with their versions, which the workflow
  does not pin, so a ledger could pass at the desk and fail on the host.
  It reopens with their versions pinned.
- Breaking the proofs, and a ledger for this tool's own breaks. Left
  out. A proof is judged by the breaks it catches. The tool's own breaks
  were run by hand for this change, as the evidence says, and a ledger
  for them reopens with the four proofs the evidence names as missing.
- A run cut into shares across jobs. Left out until a target's run
  outlasts the workflow's other jobs, which the docs audit's will.
