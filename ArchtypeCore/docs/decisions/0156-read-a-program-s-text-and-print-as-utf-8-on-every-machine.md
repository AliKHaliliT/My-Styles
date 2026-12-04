# 0156. Read a program's text and print as UTF-8 on every machine

Status: Accepted
Date: 2026-12-04

## Context

The docs audit runs git and the spell checker and read each answer as
text with no encoding named, so the interpreter decoded it by the
machine's own. The edition tool named UTF-8 for the answers it reads and
nothing for a byte outside it, and every tool printed in the machine's
encoding. On a machine whose encoding is not UTF-8, a Windows desk with
the interpreter's UTF-8 mode off, a character the encoding lacks stopped
the audit with a trace where it reads the patches of docs/ from git, and
a finding that quoted such a character stopped it again at the print. A
project built from the host style met it first. Its audit stopped from
the commit that brought a hyphen outside cp1252 into its bibliography,
and nothing but the trace said so. The family never saw it, because its
desk gate and its workflow both run in UTF-8. A check that stops with a
trace is soon a check nobody runs, and the tree it guarded then drifts
with nothing red.

## Evidence

Run on 2026-12-03 at a295e72, on a Windows machine whose own encoding is
cp1252, with the interpreter's UTF-8 mode off. The host seat's audit
stopped on the family's own tree with a decode error, at a byte of a
UTF-8 character that cp1252 does not define, in the git call that reads
the patches of docs/. Printing U+2010 through a pipe stopped the
interpreter with an encode error. In a repository of three files, a copy
of the package seat's audit, which this style carries byte for byte, one
record and an upstream file, with the record's change and the entry's
title each holding U+2010, the audit stopped with a trace and printed
nothing, there and on Linux in the C locale with UTF-8 mode off, and
named both in UTF-8 mode. With the change it names both under each. The
linter's rule for an unnamed encoding, run over a probe, flagged a file
opened and passed a program run.

## Options considered

- Asking for the interpreter's UTF-8 mode in the commands the guide
  lists. Refused, because a flag on a command binds only the hand that
  types it, and the run that failed was the command as documented.
- Stopping on a byte that is no UTF-8 at all, where a tool now replaces
  it. Refused, because git's answer carries the bytes of every tracked
  file, and one file in another encoding would then stop every check
  that asks git anything.
- Printing in the machine's encoding with an escape for what it lacks.
  Refused, because the readers of this output are an agent's shell and
  the workflow's log, which read UTF-8, and the client seat's runtime
  already prints UTF-8 on every machine.
- Leaving the rule to the linter. Not open, because its rule for an
  unnamed encoding sees a file opened and not a program run.
- A proof of what each tool prints, tool by tool. Refused, because the
  family audit holds every tool's function to one text, and the two
  audits prove that text end to end.

## Decision

Every call that runs a program and reads its text says that it reads
UTF-8 and replaces a byte outside it, and every tool makes its own
output UTF-8 before it prints, by one function each tool carries. Two
things hold it. The family audit reads each tool's syntax tree and
refuses a call in text mode that does not say both, a function that
differs from its own statement for statement, and an entry that does not
call it first. The docs audit's selftest runs a copy of the audit in a
repository of its own making, in the C locale with the interpreter's
UTF-8 mode off, where git's answer holds the hyphen and a byte that is
no UTF-8, and requires both the record's change and the entry's title in
what the copy prints. The form is a check that decides its own question
and gates, the strongest one here, since the linter has no rule for a
program's answer. Fifty-nine breaks of the tools' own lines across the
family, nineteen of the family audit's rule and four of this proof, each
one point, each failed its check.

## Consequences

A run on a machine whose encoding is not UTF-8 reads and prints what a
run on any other does. Output sent to a file on such a machine is now
UTF-8 where it was the machine's encoding. A tracked file that is no
UTF-8 at all still stops the audit where a check reads the file itself,
which this change leaves as it was. A tool the family gains joins the
family audit's list, since nothing finds it otherwise. A project
re-aligning to this commit receives the tools as they stand and changes
nothing of its own.
