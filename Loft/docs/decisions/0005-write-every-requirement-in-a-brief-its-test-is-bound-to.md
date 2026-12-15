# 0005. Write every requirement in a brief its test is bound to

Status: Accepted
Date: 2026-12-15

## Context

The first rule says a requirement is written with numbers, names its
test and says what a pass does not show. The study's guide asks the same
of every check it lists. It says to copy what a clean result does not
show into the project, beside the check's result, because a green
simulation is a statement about a model. The question was where the
three parts stand so that none can drift from the others.

## Options considered

- The limits in the test, as assertions. Refused, because the brief then
  repeats them or omits them. Repeated, the two copies drift. Omitted,
  the brief is prose again and the numbers are scattered through code.
- Tests generated from the brief, with no test file at all. Refused,
  because what is measured differs from field to field, and a generator
  that knows only a measure's name pushes the real work into a registry
  that is a test file by another name.
- A marker on each test naming its requirement. Refused, because the
  binding then lives in two places, the marker and the brief, and a test
  can name a requirement the brief has dropped.
- One entry in the brief for each requirement, naming one measure and
  one test, with the test handing over its one number and stating no
  limit. Accepted.

## Decision

`brief.toml` holds every requirement as one entry, with an id, the
demand as a sentence, the measure and its unit, a limit below, above or
both, how closely a rerun repeats, the test, the tools the test runs,
what a pass does not show, and one planted break. One requirement has
one measure and one test, and one test holds one requirement. A demand
that is no number is made one, such as a count of violations that must
be zero.

A design check lives under `tests/design`, reads the design from the
folder the harness gives it, and hands one number to the harness, which
finds the requirement that names the test and judges the number by that
requirement's limits. The design audit decides the form of every entry,
that the named function stands at the top of the named file, that no two
requirements share an id, a measure or a test, and that every test under
`tests/design` is named by a requirement. The form is a check that
decides its own question and gates. No stronger form exists, since
nothing can make a limit the right one.

The design audit's selftest plants 29 shapes against the brief in a
project of its own making, each one field or one binding broken, with
two legal shapes that look like a break among them, and every one is
judged rightly. Across all its rules the audit holds 57 findings. Each
was taken out in turn, one at a time, and the selftest noticed every one
of the 57.

## Consequences

A limit stands in the tree once, and changing a requirement is one edit
that a reviewer sees as a diff of numbers. A test cannot assert what the
brief does not say, and a requirement cannot stand without a test. The
price is that a check is one number wide, so a demand with two faces is
two requirements, and that the honesty of a sentence about what a pass
does not show is held by nothing but review.
