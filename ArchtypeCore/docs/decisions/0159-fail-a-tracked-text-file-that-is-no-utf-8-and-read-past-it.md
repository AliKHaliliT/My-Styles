# 0159. Fail a tracked text file that is no UTF-8 and read past it

Status: Accepted
Date: 2026-12-07

## Context

Every check of the docs audit reads a file's text as UTF-8, and most of
them stopped on a byte outside it. A tracked file saved in another
encoding ended the run on an error of the interpreter's, with no file
named and no other finding printed, and the change that made every tool
read a program's text as UTF-8 left that as it was and said so in its
record. Where no check read the file itself, the audit passed it in
silence. The editor's configuration asks for UTF-8 and binds only an
editor that reads it.

## Evidence

Run on 2026-12-04 at 4cf0d0b. A line holding the byte 0xE9 was appended
to a tracked file, or added as a new one, and the seat's audit run,
eight cases over the three audits. The package seat's audit stopped on
the interpreter's error for the state file, the map and a source file,
and for a new file no check reads itself it ran to its end and named no
byte. The host's stopped the same way for the state file and the
questions file. The client's ran to its end in its two cases, named no
byte, and for the map exited clean. After the change all eight ran to
their ends and named the file and the line. The family's tools read a
file's text at 103 places, and 98 of them stopped on such a byte.

## Options considered

- Catching the interpreter's error at the top of the run and printing a
  line in its place. Refused, because the error carries no path, the
  rest of the tree goes unjudged all the same, and a file no check reads
  itself would still pass in silence.
- Judging every file's bytes first and stopping there when one fails.
  Refused, because a stop hides every other finding of the run, which is
  the defect in a quieter form.
- Reading git's text attribute for what is text. Refused, because the
  sibling rules judge a file by the absence of a zero byte and by the
  generated declaration, and a second notion of text in one audit would
  let the two populations part.
- Holding every reader by a plant of its own in the selftest. Refused,
  because this audit reads a file's text at thirty-four places and a
  plant apiece would cost a run each. The family audit reads each tool's
  syntax tree instead, and a project built from this seat carries the
  audit as the seat ships it.
- Holding every way a tool can open a file. Refused, because read_text
  is the one call the tools use and the linter already asks an opened
  file for its encoding, so a wider rule would be proven on plants
  alone.

## Decision

The docs audit fails a tracked text file that holds a byte outside
UTF-8, by the file and the line the byte stands on, and reads on. The
rule judges the files its sibling on characters a reader cannot see
judges, every tracked file of the project's own that holds no zero byte,
the inherited folder and a file declared generated apart, and a file
kept as a machine wrote it is answered as that sibling's is, by the
declaration. Every read of a file's text in the audit now says UTF-8 and
that a byte outside it is replaced, so no check stops on such a file and
the one rule names it. The family audit holds those readers in every
tool by its syntax tree, where a seat's selftest would need a plant for
each. The prose law gains the sentence and the invariants ledger the
row. The form is a check that decides its own question and gates, the
strongest one here, since nothing can keep an editor from saving another
encoding. One proof holds it in the package seat's audit, which this
style carries byte for byte, a document with the byte on its fourth line
beside five files the rule leaves alone, one that is no text, a declared
one, an inherited one, one in a project kept inside this one and one the
tree no longer holds, in one run that must also raise the document's
other finding. Thirteen breaks, each one point, each failed it.

## Consequences

A run that stopped on such a file, or passed it, now names it and judges
the rest of the tree. A project re-aligning to this commit whose tree
holds one is red at its next audit, by file and line, and saves the file
as UTF-8 or declares it generated. A byte replaced in what a check reads
can raise a second finding from that check, which leaves with the first.
The family audit's rule reads read_text alone, so a tool that opens a
file another way is review's to hold to the same two words.
