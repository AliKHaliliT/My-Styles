# 0157. Keep an ignore file's blank line from hiding a missing folder

Status: Accepted
Date: 2026-12-23

## Context

An audit holds a living document to the paths it names. A path the
ignore file covers is by declaration outside the tree, so the audit asks
git whether a missing path is covered before it reports it. A folder was
asked about as the document names it, with its trailing slash, so that a
pattern written for a folder matches one that is not on this machine.
Git reads a blank line of an ignore file that ends its lines with
carriage returns as an empty pattern, and a path asked with its slash
has nothing after the slash, which is what an empty pattern matches. In
a checkout with carriage returns, then, every folder named with its
slash that git tracks nothing under was answered as covered, and a
document could name a folder the tree lacks and pass.

## Evidence

Run on 2026-12-23 at f912587. In a repository made for the test, with an
ignore file of 21 lines, four of them blank, git was asked about 17
folders, by git 2.56 at a Windows desk and by git 2.53 on Linux, and the
two gave the same answers throughout. With bare line feeds the old
question gave the answers the patterns mean. With carriage returns it
called five folders covered that the patterns leave out, three that no
line names, one that a later line takes back and one that an anchored
pattern does not reach, and when asked which line covered them, git
named a blank one. A file in the folder got the meant answer for all 17
under both line endings. A blank line with a carriage return in the
exclude file a machine keeps for itself misled the old question the same
way, in a repository whose tracked ignore file had bare line feeds.

A host-style child before its first conjecture, with the rulebook and
the record rules as 62378e8 held them, names a claim folder it lacks in
two places. Checked out with bare line feeds, its audit raised both.
Checked out with carriage returns, it raised neither before this change
and raises both with it.

In a whole run on a fresh clone of the family's own trees, the docs
audit and the client's audit ask git about no path, and the host's audit
asks about 79, none of them a folder named with its slash. The change
therefore moves no answer the family's own gate gets, and the defect
could not show there. Fifteen breaks of the change, each one point, four
in the docs audit, seven in the host's and four in the client's, each
failed the new proof.

## Options considered

- Asking about the folder without its slash. Refused, because git cannot
  tell that a path absent from the disk is a folder, and a pattern
  written for a folder then does not match it, so a covered folder
  absent from a machine would be reported as missing.
- Asking git which line matched and discounting a blank one. Refused,
  because git names only the last line that matches. Where a blank line
  comes after a pattern that covers everything in a folder, git names
  the blank line and not the pattern, so discounting it would report a
  covered folder as missing.
- Holding the ignore file to bare line feeds through the attributes
  file. Refused, because it reaches only a checkout made after it and
  only an ignore file the repository tracks, and a blank line in a
  machine's own exclude file misleads the question the same way.
- Reading the ignore file in the audit. Refused, because git's reading
  of its own patterns decides what a tree holds, and a second reading
  drifts from it.

## Decision

For a folder named with its slash, an audit asks git about a file in
that folder, under a name no tree holds and with no dot in it, so that
no pattern for an extension covers it. A path named without a slash is
asked as it was. The host's audit asks the same way in the one call it
makes for many paths. One proof joins each selftest. The proof rewrites
the ignore file with carriage returns and a blank line, holds that a
folder the tree lacks is reported where a living document names it and
that a folder and a file the ignore file covers are left alone, and puts
the ignore file back. The host's proof holds the same for a folder a
claim records and for the one call. The change stands in the docs audit
that the package, server and design seats and the arrow carry, in the
host's audit and in the client's. The design seat's design audit already
asked about a file in its build folder and stands as it is.

## Consequences

An audit gives one verdict on a tree whatever line endings its checkout
carries, so a finding the hosted runner would raise is raised at a
Windows desk first. A project whose documents name a folder it lacks,
and whose desk had hidden that, meets the finding when it re-aligns to
this commit, and the finding is a true one.
