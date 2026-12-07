# 0081. Fail a tracked text file that is no UTF-8, in every seat

Status: Accepted
Date: 2026-12-07

## Context

Every audit reads a file's text as UTF-8. The two Python audits stopped
on a tracked file saved in another encoding, on an error of the
interpreter's that named no file and printed no other finding, and
treasury 0079 left that as it was and said so. The client's audit read
past such a file and named nothing. Run on 2026-12-04 at 4cf0d0b over
eight cases, five stopped, three ran to their ends, and none named the
byte. The editor's configuration asks for UTF-8 and binds only an editor
that reads it.

## Decision

- Every seat's audit fails a tracked text file that holds a byte outside
  UTF-8, by its file and line, a generated file apart, and reads on. The
  package seat's 0148, mirrored into the arrow's inherited folder, the
  server seat's 0159, the client seat's 0151 and the host seat's 0143.
- Every read of a file's text in the family's tools says UTF-8 and that
  a byte outside it is replaced, and the family audit refuses one that
  does not, by each tool's syntax tree. The treasury audit and the
  adoption rehearsal read so as well. Seven breaks of that rule and 206
  of the tools' own reads, each one point, each failed its check.
- The prose law gains the sentence in its five places, and each
  invariants ledger gains the row under its sibling on characters a
  reader cannot see.

## Options considered

- A catch at the top of a run, a stop at the first such file, git's text
  attribute for what is text, a plant for every reader, and a rule over
  every way to open a file. Each is refused in the seat records, the
  first two because either one still hides the rest of the tree.

## Consequences

A project re-aligning to this commit whose tree holds such a file is red
by file and line, and saves it as UTF-8 or declares it generated. A tool
the family gains has its file reads held from the day it joins the
family audit's list. A tool that opens a file by another call than
read_text is review's to hold to the same two words.
