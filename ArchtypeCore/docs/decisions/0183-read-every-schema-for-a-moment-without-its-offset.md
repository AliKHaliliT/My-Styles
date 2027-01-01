# 0183. Read every schema for a moment without its offset

Status: Accepted
Date: 2027-01-01

## Context

A moment without its offset is refused before it reaches the wire, and
the suites held that for the two fields of the timestamp mixin, each by
a case that names it.
[Record 0141, Hold each part of the timestamp fix by a case of its own](0141-hold-each-part-of-the-timestamp-fix-by-a-case-of-its-own.md)
said that a field added to a schema is held once the case's list names
it. A project built from this style keeps most of its moments outside
the mixin, and no list named them.

## Evidence

Run on 2027-01-01 at e7199c1. A schema with a field typed as a plain
datetime was added beside the user schemas, and the 72 cases of the
suite, the share option's left out, passed. A suite that reads every
schema named the field and passed on the twenty fields that hold a
moment as the tree stands.

The suite was broken one point at a time, seventeen breaks over the four
fields of the two mixins, the types it knows and the way it reads a
schema, and each failed it.

## Options considered

- Handing each schema a moment under the field's own name, as the
  reporting project's suite does. Refused, because a field that holds a
  list of moments is then refused for not being a list, and a sound
  schema fails.
- A lint rule against a plain datetime in a schema. Refused, because the
  linter reads one file at a time and cannot follow an alias or a type
  imported from elsewhere.
- Keeping the mixin's own refusals beside the new suite. Refused,
  because it asks the same two fields the same question.

## Decision

One suite reads every schema of the domain and of the API from their
packages. It takes each type of a moment wherever a field holds it,
alone, in a list, in a mapping, beside None or under an alias, and
requires that the type refuses a moment without its offset and takes one
with it. The suite names the mixin's two fields in each package, so a
reading that finds nothing fails, and a second case holds the reading
itself to two schemas of its own, one sound and one not. The two cases
that named the mixin's fields leave, and the case that carries a stamp
from the database to the wire stays. The ledger holds the claim.

## Consequences

A moment added to any schema is held from the day it is written, with no
line added to a suite. A schema outside the two packages is not read,
and an engine's own schemas are its own suites' to hold.
