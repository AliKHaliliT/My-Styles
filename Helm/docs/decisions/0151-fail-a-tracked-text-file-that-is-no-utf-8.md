# 0151. Fail a tracked text file that is no UTF-8

Status: Accepted
Date: 2026-12-07

## Context

The docs audit reads every file's text as UTF-8, and this seat's runtime
replaces a byte outside it as it reads, so the audit never stopped on a
tracked file saved in another encoding. It passed one in silence
instead, the replaced byte reaching each check as a mark no writer wrote
and no check naming the file. The editor's configuration asks for UTF-8
and binds only an editor that reads it.

## Evidence

Run on 2026-12-04 at 4cf0d0b. A line holding the byte 0xE9 was appended
to a tracked file, or added as a new one, and the seat's audit run,
eight cases over the three audits. The package seat's audit stopped on
the interpreter's error for the state file, the map and a source file,
and for a new file no check reads itself it ran to its end and named no
byte. The host's stopped the same way for the state file and the
questions file. The client's ran to its end in its two cases, named no
byte, and for the map exited clean. After the change all eight ran to
their ends and named the file and the line.

## Options considered

- Leaving this audit as it was, since it never stopped. Refused, because
  the rule is the family's, a tracked text file is UTF-8 in every seat,
  and the audit that read past the byte was the one that said nothing
  about it.
- Reading git's text attribute for what is text. Refused, because the
  sibling rules judge a file by the absence of a zero byte and by the
  generated declaration, and a second notion of text in one audit would
  let the two populations part.
- Asking the runtime to stop on such a byte where a check reads a file.
  Refused, because a stop hides every other finding of the run, the
  defect the Python audits had.

## Decision

The docs audit fails a tracked text file that holds a byte outside
UTF-8, by the file and the line the byte stands on. The rule judges the
files its sibling on characters a reader cannot see judges, every
tracked file of the project's own that holds no zero byte, the inherited
folder and a file declared generated apart, and a file kept as a machine
wrote it is answered as that sibling's is, by the declaration. The
audit's readers stay as they were, since the runtime replaces such a
byte wherever a file's text is read. The prose law gains the sentence
and the invariants ledger the row. The form is a check that decides its
own question and gates, the strongest one here, since nothing can keep
an editor from saving another encoding. One proof holds it, a document
with the byte on its fourth line beside five files the rule leaves
alone, one that is no text, a declared one, an inherited one, one in a
project kept inside this one and one the tree no longer holds, in one
run that must also raise the document's other finding. Twelve breaks,
each one point, each failed it.

## Consequences

A file the audit passed is now named, and the rest of the tree is judged
as before. A project re-aligning to this commit whose tree holds one is
red at its next audit, by file and line, and saves the file as UTF-8 or
declares it generated. A byte replaced in what a check reads can raise a
second finding from that check, which leaves with the first.
