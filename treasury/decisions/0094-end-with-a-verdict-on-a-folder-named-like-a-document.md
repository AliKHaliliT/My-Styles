# 0094. End with a verdict on a folder named like a document

Status: Accepted
Date: 2026-12-24

## Context

An audit ends with a verdict, the tree agrees with its rules or it does
not, and a run that ends with a trace has judged nothing. The docs audit
and the host's audit find the markdown files under the docs folder by
their names, the flat documents and the records alike, and open each one
as a file. A folder whose name ends like a markdown file's, anywhere
under the docs folder, was found the same way and opened the same way,
and the run ended on the operating system's refusal, with a trace and no
verdict.

The defect showed while the proof of a widened check was written, in
[record 0092, Hold every flat document under docs to its paths and links](0092-hold-every-flat-document-under-docs-to-its-paths-and-links.md),
where the client's proof could plant such a folder and the docs audit's
could not.

## Evidence

Run on 2026-12-24 at 2e767e5 at a Windows desk. An empty folder named
like a markdown file was planted at one place at a time in the five
trees that carry these audits, the package, server and design seats, the
arrow and the host. It stood among the flat documents, among the
decision records and, where a tree has them, among the inherited
records, the claims, the review records and the arrow manifests,
fourteen plantings in all. Every one of the fourteen runs ended with a
trace. The same folder at the root of a tree left the verdict as it was,
a pass. The client's audit, which reads files alone where it walks the
docs folder, passed with the folder at each place. With this change each
of the fourteen runs names the folder and ends with a failing status. On
Linux, a copy of each audit in a tree that holds two such folders ended
with a trace before the change and names both after it.

Each of the two audits was broken at seven single points. Six of the
breaks failed the new proof. The seventh, taking the proof off its list,
was named by the selftest's own check that every proof runs. A folder
named like a Python source file, planted under the package, the tests
and the scripts of the package seat, ends the docs audit with a trace
the same way.

## Decision

The docs audit that the package, server and design seats and the arrow
carry, and the host's audit, look under the docs folder for a folder
whose name ends like a markdown file's before anything else, name each
one as a finding and end there with a failing status, the audit and its
selftest alike. One proof joins each of the two selftests. The package
seat's 0158, mirrored into the arrow's inherited folder, the server
seat's 0169, the host seat's 0157 and the design seat's 0021.

## What is refused, and what would reopen it

- Reading files alone wherever the audits find markdown files by name,
  so that the two audits pass over such a folder as the client's audit
  does. Refused, because the docs audit's code finds them so in fourteen
  places and the host's in thirty-two, each one to keep right, where one
  guard at the entry gives the tree its verdict.
- Catching the operating system's refusal at the entry and reporting a
  run that could not finish. Refused, because it names no cause, and the
  folder is the cause.
- Changing the client's audit. Left as it is, because it ends with a
  verdict already. It passes over such a folder where these two audits
  now name it. It reopens when the seats are asked to give one answer to
  such a folder.
- The same guard for a folder named like a Python source file. Left out,
  because it lies outside the docs folder and reads the code and not the
  documents, and it travels as a change of its own.

## Consequences

A run over such a tree says what is wrong and where, on either system.
The folder is named whether git tracks anything under it or not, since
the audit looks at the folders on disk and not at git's list. The
client's audit still passes over such a folder, so it and these two
audits give two answers to one mistake, until a rule for every seat says
which is right. A proof that one tool can plant and another cannot is
worth asking about before the plant is dropped.
