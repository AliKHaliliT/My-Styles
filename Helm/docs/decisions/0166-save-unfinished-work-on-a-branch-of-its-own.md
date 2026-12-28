# 0166. Save unfinished work on a branch of its own

Status: Accepted
Date: 2026-12-28

## Context

The machine a session works on can vanish between two messages. A hosted
sandbox pauses once it has stood idle for a few minutes, a paused one
may be reclaimed, and the session then goes on in a machine set up anew
from the repository. The conversation comes back and the files do not.
The landing rules push nothing before the gate has passed, so work in
hand stood nowhere else, and a worker that came back spoke of files that
were gone.

A commit of unfinished work on the session's own branch would keep it
and would spoil the landing. The docs audit holds a record to the words
its first commit gave it, so a draft of a record that is committed and
then reworded leaves the audit red on that branch for good. Several
people's sessions may also work in one repository at once, on one task,
so whatever is pushed must not meet what another hand has pushed.

## Evidence

Tried on 2026-12-27 in copies of the package seat. Two commits of
unfinished work, the second rewording a draft record the first had
brought, left the docs audit naming that record on every run after. A
save of the same tree left the audit as it was, and the branch, the
index and every file byte for byte. The machine's folder was then
deleted and the repository cloned anew, and the save brought back every
file that had been changed, added or deleted, on the branch and the
commit they had stood on. What the ignore file covers stayed behind. A
second hand's push to the save's branch was refused and moved nothing.

Each tool was broken one point at a time and its selftest asked of each
break. Of 408 breaks of the tool the Python seats carry the proofs catch
399, and of 583 of the client seat's they catch 561. Those that pass
were read one by one and judged harmless, as a size limit moved by one
byte is. The run brought a fault to light. No proof would have noticed a
save skipped because its note was the last one's, though the files were
other ones, and the proof written for it found that a commit standing on
the remote in another branch's save alone was taken for safe, though
that save is dropped with the work it was made for. Both stand repaired.

Over this family's whole repository, 1,649 files, a save takes half a
second at a Windows desk and bringing it back two thirds of one. The
selftest takes a second and a half on Linux and six at that desk. The
tool has run on both, against remotes on disk, and not yet on a hosted
platform's own machine.

## Options considered

- Commits of unfinished work on the session's branch, squashed before
  the landing. Refused, because the checks read that branch's history
  while the work is under way, and a squash rewrites commits that a
  record or a claim may name.
- One save branch for a task, moved by force. Refused, because two
  sessions on one task would write over each other. A save follows the
  last one, so a plain push is enough, and a name that ends in six
  characters drawn by lot never meets another's.
- Git's stash. Refused, because it stays on the machine that is lost.
- Trusting the platform to keep the files. Refused, because what it
  promises to bring back is the conversation.
- A word in the save's message that tells the workflow to skip it.
  Refused, because a squash can carry the word into the commit that
  lands, and nothing would then judge the landing. The workflow leaves
  the branches out by their name. A name was refused once as a ground
  for passing a landed branch, since it says nothing of where a branch
  stands. Here the tool gives the name, and gives it only to what never
  lands.
- A hook of the agent's program that saves when a turn ends. Refused,
  because a hook belongs to one program, these documents serve every
  agent, and no hook can say what comes next.
- Asking the owner before each save. Refused, because a save is wanted
  at the moment nobody is there to ask, and the owner gave a standing
  word for saves instead.

## Decision

The style carries a save tool beside its edition tool. A save is a
commit made through a copy of the index. It holds every file git tracks
or would track, follows the last save and the commit the work stands on,
and goes by a plain push to a branch under `save/`, named for the work's
own branch. The tool leaves out and names an untracked file that bears
the name of a key or a private note, one past fifty megabytes, a
repository inside the tree, a merge under way, the stash, and commits of
other branches that no remote holds. Where another hand has moved the
save's branch, that branch is left as it stands and the save goes to a
new one. A save also names each workflow of the project it would set
running, since a project adapts its own workflow and may miss the line
that leaves the saves out.

Asked with no words, the tool says how the tree stands against its last
save. It brings a save back onto the branch the work was on, as changes
no commit holds, or onto a new branch beside it where that one has come
to hold something else. It lists the saves the remote holds and takes a
tree's own off it.

The landing rules say when a save is made, whose it is, that it needs no
word from the owner and never lands, and what a session that comes back
does first. The guide lists the two commands. The adoption document
carries the tool, the editions document withholds it, the docs audit
holds it to the bytes the style gave, and the invariants ledger takes
three rows. The workflow runs the tool's selftest, runs nothing for a
save, and lists the saves still standing.

## Consequences

A machine that is lost costs what was done since the last save, and what
the ignore file covers, an environment among it. A save is as public as
the repository is. Where the remote refuses a deletion a save outlives
its session, and the owner deletes what the list still shows.
