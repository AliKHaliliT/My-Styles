# 0152. Let a plant build the folder it is written into

Status: Accepted
Date: 2026-12-23

## Context

The selftest proves most rules by one planted file and one run of the
audit. It builds the three record folders a young inquiry lacks before
it plants, since
[record 0034, Let arrow and review folders arrive with their first entry](0034-let-arrow-and-review-folders-arrive-with-their-first-entry.md)
let those folders arrive with their first entry. A single plant in any
other folder was written as if the folder stood, and one of them is a
workflow under the editions' overlay, a folder the baseline has a
project carry only while it has something of its own for its editions. A
project built from this style reported that its selftest stopped there.

## Evidence

Run on 2026-12-23 at 02a0df8, in a child of this template shaped as
adoption shapes one and stripped of its edition folder. The audit
passed, and the selftest ended in the system's error for a file whose
folder does not exist, at the overlay's planted workflow, as the report
said. With this change the selftest passes in that child, in a child
that keeps its edition folder and in this tree. The server seat's and
the client seat's selftests were run the same way, in children without
an edition folder, and both passed, since their plants already build the
folders they need.

Five breaks of the new helper, each one point, each failed its proof. A
sixth, the single plants written with no folder built again, passes in
this tree, where every folder stands, and fails in the child.

## Options considered

- Building the overlay's folder with the three record folders before the
  proofs and removing it after. Refused, because the folder would stand
  through every proof, and the editions document names the withheld
  list, which such a project does not hold, so a plant that must raise
  nothing would raise that.
- Skipping the overlay's plant where the tree has no edition folder.
  Refused, because the rule holds a workflow the overlay may gain later,
  and a skip proves nothing of it.
- Leaving the folder to the project that runs the selftest. Refused,
  because the selftest's own word is that a plant builds whatever it
  names.

## Decision

A single plant builds the folders the tree lacks, as far up as they are
missing, and takes them away with its file, innermost first, and a
folder that stood before the plant stands after it. One proof joins the
selftest, of a plant under a folder the tree lacks and of one under a
folder that stood. The three record folders are still built once before
the proofs, because many proofs write into them.

## Consequences

The selftest passes in a project that carries no edition folder, and a
plant written later into a folder a young project lacks needs nothing
built for it.
