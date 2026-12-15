# 0010. Cut the maker's package by a tool and sign it by a person

Status: Accepted
Date: 2026-12-15

## Context

The sixth rule says the maker's package is built by a tool and signed
off by a named person. The study found a package for the maker in 51 of
53 product fields, and it tags 94 of those fields' entries as the
signoff of a named authority, by law, by a standard or by contract. Its
guide is plain that no agent takes a signoff over and that the project
plans for the person. So the rule has two halves that must not blur. A
tool does everything a tool can do, and the approval is a person's.

## Options considered

- The package tracked in the repository beside the design. Refused by
  the baseline, since what is built is never tracked.
- A manifest that carries the time it was cut. Refused, because two cuts
  of one commit would then be two packages, and a reader could not check
  a signed package by cutting it again.
- One step that builds the package and writes the signed record.
  Refused, because the name would then be written before anyone had
  read what was built.
- The approval as a line in a commit message or a tag. Refused, because
  commit history speaks in the owner's voice alone and is searched by
  nobody looking for who approved a part.
- Two steps, a cut that builds and a signing that records, with the
  record a dated file under a record folder of its own. Accepted.

## Decision

`scripts/cut_release.py` cuts and signs. The cut refuses a tree with
uncommitted changes and a destination inside the repository or one that
holds anything. It runs the design's checks as the tools ledger's
release table gives them, with every tool demanded, and stops unless
each requirement held as drawn and was refused on its break and each
tool is the version written. It then runs the project's package command
and writes a manifest beside the files, which names the commit, each
file with its size and digest, the tools with their versions, and each
requirement with its measured value, its limits and what a pass does not
show. The manifest carries no clock, and the demo's exchange file is
stamped with one fixed moment, so one commit cut twice is one package,
and the digest of the manifest names it.

The signing reads the destination again and refuses a package that is
not the one its manifest describes, by any file changed, added or gone.
It writes a record under `docs/releases/`, named by its day, with four
lines a release is held to, the day, the commit, the package's digest
and `Approved by:` with a person's name, and three sections, what was
sent, what the checks showed and what they do not show. The design audit
decides the record's form and that its commit stands in this history,
and the shared docs audit holds it immutable like every record.

The name is the person's to give. An agent cuts, reports what the tool
printed and asks, and never writes a name on its own. The tool never
commits, never pushes and never sends the package anywhere.

The tool's selftest cuts one commit twice to one package, signs it,
hands the record to the design audit to read back, and sees 28 refusals
raised, each on one point. The tool holds 17 refusals in its code. Each
was taken out in turn, one at a time, and the selftest noticed every
one.

## Consequences

What a person approves is what was built, and anyone holding the commit
and the tools can cut the package again and compare its digest with the
record. The seat ships no release record, because its demo was approved
by nobody, and the first one a project signs registers the folder in its
guide's index. That the name is a person's and that the person agreed
stay review's, since a tool reads a name and cannot read consent.
