# 0079. Hold the family's tools to UTF-8 on every machine

Status: Accepted
Date: 2026-12-04

## Context

An inspection of a project built from the host style, which the style's
owner asked for, found its audit stopping with a decode error on a
Windows desk outside the interpreter's UTF-8 mode, from the commit that
brought a hyphen outside cp1252 into its bibliography. Tested at the
family's a295e72, the finding was real and reached further. The host
seat's audit stopped the same way on the family's own tree, the package
seat's audit did in a repository of three files, every tool printed in
the machine's encoding and stopped on a character it lacks, and the
treasury audit and the rehearsal read git's answers and their children's
the same way. The family's desk gate and its workflow run in UTF-8,
which is why no run of its own ever showed it.

## Decision

- Every tool of the family that runs a program and reads its text says
  that it reads UTF-8 and replaces a byte outside it, and every tool
  makes its output UTF-8 before it prints, by one function each carries.
  The package seat's 0146, mirrored into the arrow's inherited folder,
  the server seat's 0156 and the host seat's 0141.
- The family audit gains a fourth duty. It reads the syntax tree of each
  of the six tools, the treasury audit and the rehearsal among them,
  which no seat records, and refuses a call in text mode that does not
  say both, a function that is not its own, and an entry that does not
  call it first.
- The client seat's tools stand as they were. Their runtime reads and
  prints UTF-8 on every machine, and the client's audit, run over the
  same plant under the same locale, read the record's change and printed
  the entry's title whole.

## Options considered

- Asking for the interpreter's UTF-8 mode in the commands the guides
  list. Refused, because a flag binds only the hand that types it, and
  the run that failed was the command as documented.
- A workflow job on Windows. Refused, because the C locale with UTF-8
  mode off stops the unchanged audits on Linux the same way, where the
  selftests already run, so the proof needs no second runner.

## Consequences

A project re-aligning to this commit receives tools that run on a desk
of any encoding. A tool the family gains joins the family audit's list
or stands unguarded. A tracked file that is no UTF-8 at all still stops
an audit where a check reads the file itself.
