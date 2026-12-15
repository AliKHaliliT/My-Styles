# 0011. Hold the treasury's chains as suggestions

Status: Accepted
Date: 2026-12-15

## Context

Treasury study 0007 holds, for each of 61 fields, the field's own steps
and checks in the order the work runs, each with who does it and each
check with what a clean result does not show. A project starting a
design wants that list. The owner ruled that it is used as a reference
and a suggestion and never as a concrete thing, so that the person doing
the work customizes it even where the template says something else.

## Options considered

- A check that a project's plan covers its field's chain. Refused by the
  ruling, and because a chain is a first pass through work that loops
  and a real project drops steps for good reasons.
- A link from the project to the study and no copy. Refused, because a
  plan the project cannot edit is no plan, and the study is a record
  that never changes to suit one project.
- The chains shipped inside the template. Refused in the seat's record
  on its six rules, for their size.
- The list of fields in the template, and a tool in the family's
  repository that copies the chains a project names into the project's
  own plan. Accepted.

## Decision

The template carries `docs/FIELDS.md`, every field the study holds a
chain for with the file it stands in, frozen and held to the study's own
headings by the family audit. The start tool, `scripts/take_chain.py` in
the family's repository, copies the chains of the fields a project names
into the project's `docs/CHAIN.md`, one table for each field, stamped
with the commit the study was read at. It copies a field's section whole
or refuses, and it writes over an existing plan only when told to.

From that line on the file is the project's own living document. Each
row ends with a cell the project fills, where the step lives in its
tree, the record that decided it, or why it is left out. No check ever
compares the file with the study. The rules of design say where each
kind of work lives. A program's step is a design check, a judgment is a
decision record, a signoff is a release record, and a number measured on
the built thing is evidence a research host's claim holds.

## Consequences

A design starts from its field's own steps and from what each check will
and will not show, and owes the study nothing after the copy. A field
the study never read starts from the five steps every field shares and
the eight shared practices. The demo's own plan answers 100 rows from
three fields and leaves 75 of them out by name, which is the honest
measure of how small the demo is. Whether a row's answer is true stays
review's, since the plan is prose in a table and no audit reads its last
cell.
