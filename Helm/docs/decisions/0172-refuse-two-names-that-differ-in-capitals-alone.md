# 0172. Refuse two names that differ in capitals alone

Status: Accepted
Date: 2027-01-01

## Context

Linux keeps `Rules.ts` and `rules.ts` apart, and Windows and macOS as
they are commonly set up take the two for one file. A tree that holds
both checks out there with one of them missing. The workflow runs on
Linux, so nothing in a run says so. The client style meets it in a
second form, because it names a component's file with a capital and a
file of plain functions without one, and an import leaves the ending
off. A project built from it held `Rules.tsx` beside `rules.ts`, passed
everything on Linux, and could be built on neither of the other two.

## Evidence

Run on 2027-01-01 at e7199c1 with the client style's compiler and
settings, over a folder that holds `Rules.tsx`, `rules.ts` and a module
that imports both. On Linux the compiler passed it. On Windows it
reported that the first has no such export, having read the second in
its place. The compiler's own option for the case, on by default,
compares an import with the name on the disk, and on Linux the two
agree.

No two tracked names of the family's seats meet in this way, and no two
modules of the client seat do.

Every break of the check's own code, one point at a time, was asked of
its proofs on Linux in each of the three audits that carry it. Each was
caught, except that the host's audit would pass over the rule's silence
about another root, since no names of its own tree meet, and its ledger
judges that one.

## Options considered

- A suite in the client style, as the reporting project has. Refused,
  because whole names can meet in any style, and the docs audit already
  reads what git tracks.
- Refusing two modules that differ in their endings alone, as `same.ts`
  beside `same.tsx`. Left out, because an import of such a pair goes
  wrong on Linux too, where a run shows it.
- A workflow job on Windows. Refused, because it would double what a run
  costs for what the names alone decide.

## Decision

The docs audit refuses a tracked file or folder whose name meets another
once capitals are put aside, and names the one it meets. Below such a
folder nothing more is named. In the client style it also refuses two
modules of one folder that meet once their endings are put aside as
well, a folder counting as a module where it holds an index, and leaves
suites out, since nothing imports one. A project kept inside another is
left to its own audit. The ledger holds the claim.

## Consequences

A name that breaks the tree on Windows or macOS is refused on Linux,
before anybody checks it out there. The check knows capitals and nothing
else, so two spellings of one accented letter pass it and are left to
review. A project that holds such a pair renames one file at its next
re-alignment.
