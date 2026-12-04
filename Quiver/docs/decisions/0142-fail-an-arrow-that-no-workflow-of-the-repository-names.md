# 0142. Fail an arrow that no workflow of the repository names

Status: Accepted
Date: 2026-12-04

## Context

An arrow is a whole project kept under this one, with its style's own
gate and its style's own workflow, and a hosted runner reads workflows
at a repository's root and nowhere else, so an arrow's own workflow runs
nowhere. The baseline says the workflow runs the commands the guide
documents, the guide sends a worker to the arrow's own commands, and no
sentence asked the workflow to reach every arrow. An inspection of a
project built from the host style, which the style's owner asked for,
found two projects kept inside it and a workflow that ran the gate of
one. The second project's tests, lint and types had run nowhere since
the commit that brought it in, with every audit green.

## Evidence

Read on 2026-12-03, the workflow of that project held a job for the
inquiry and a job for one kept project, and named the folder of the
second nowhere. Read on 2026-12-04 at 00258db, the family's own workflow
runs its demo arrow by steps that change into the arrow's folder inside
the host's job, with no job and no working directory of the arrow's own.

## Options considered

- Asking for a job of the kept project's own, with its folder as the
  job's working directory. Refused, because the family's own workflow
  runs its demo arrow by steps inside the host's job, which runs the
  arrow's gate as well, and a check that refused the family's own form
  would be answered by reshaping a workflow that works.
- Reading the workflow as its format defines it and resolving the folder
  each step runs in. Refused, because the audit carries no reader of
  that format, a second reader would disagree with the runner at its
  edges, and a name is all a tool needs to tell a gate that runs
  nowhere.
- Counting a name inside a comment. Refused, because a comment is where
  a job is promised and never where one runs.
- Comparing the steps with the commands the kept project's guide lists.
  Refused, because a guide states its commands in prose, so the
  comparison would be a guess, and a check that cannot decide its
  question does not gate.
- Reading the project's own workflow folder where the project is itself
  kept in a folder of a repository. Refused, because that workflow runs
  nowhere either.

## Decision

The inquiry audit fails an arrow the repository tracks whose folder no
workflow at the repository's root names by its whole path outside a
comment. A folder is named where its path stands whole in a workflow
file, as a working directory, after a change of directory, under a
longer path or before a file below it, and never as a piece of a longer
name. The workflows are read at the repository's top, which git names,
whatever folder of the repository this project is kept in. The
rulebook's paragraph on arrows says so and says where the check stops,
since whether the steps naming an arrow run its gate stays review's. The
form is a check that decides its own question and gates, the strongest
one here, since nothing can make an unrun gate impossible. One proof
holds it, a copy of the audit run in a repository of the proof's own
making whose workflows name five arrows and brush past twelve, beside a
file in the arrows folder that is no arrow. Twenty breaks, each one
point, each failed it.

## Consequences

An inquiry that gains an arrow and runs its gate nowhere is red at its
next audit, by the arrow's folder. A workflow that reaches its arrows
only through a list of bare names is read as naming none, and is
answered by writing each folder's path whole. A project re-aligning to
this commit adds the missing steps or meets the finding.
