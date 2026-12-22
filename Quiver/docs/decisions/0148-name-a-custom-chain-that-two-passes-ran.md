# 0148. Name a custom chain that two passes ran

Status: Accepted
Date: 2026-12-22

## Context

The custom type lets a pass chain any blocks the rulebook names where
no type fits its purpose, and the guide of a pass says that a custom
chain that keeps being needed is a type the rulebook lacks. Nothing
noticed when one was. A second custom pass with the blocks of the first
read like any other record, and the type the two had found stayed
unnamed.

## Evidence

The advisory was broken at eleven points, its wiring, the type it reads,
the states that make a block part of a chain, the twin it needs, the
landing that silences it, the tree it reads and the words of its
advice, and its proof caught each.

## Options considered

- A failure on the second custom pass. Refused, because two purposes
  can need the same blocks, and whether they are one purpose is a
  judgment no check decides.
- An advisory on every run for as long as two such passes stand.
  Refused, because a landed record is not edited, so the advice could
  never be answered and would be dismissed in every commit after it.
- Comparing chains by the order of their lines. Refused, because a type
  is its core, a set of blocks, and the same blocks in another order
  are the same candidate.

## Decision

The audit advises when a custom pass main does not hold yet runs the
blocks another custom pass ran, the blocks that ran or were handed to
the owner, with skipped ones left out, and it names both passes. It
gates nothing, and it falls silent once the pass has landed. The writer
answers it in the change that brings the pass, by reporting the chain
upstream as a type or by saying why the two purposes differ.

## Consequences

A project learns that it has found a type at the moment it can still
say so, and the template learns of it through the project's upstream
file. Two custom passes that land in one change are both named. The
advisory reads the type a record names and never whether a named type
would have fitted, which stays with review.
