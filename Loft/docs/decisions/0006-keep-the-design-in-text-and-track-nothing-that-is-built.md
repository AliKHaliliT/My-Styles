# 0006. Keep the design in text and track nothing that is built

Status: Accepted
Date: 2026-12-15

## Context

The second rule says the design lives in text and everything else is
rebuilt. The study found the description of the design in all 53 product
fields and found it written in as many languages as there are tools, so
the rule could name no language. It had to say what a tool can decide
about a folder of files in any of them.

The demo forced a second question. Its case is a solid, and a solid's
shape can be written as a script in the kernel's own language or as a
table of dimensions that an adapter builds from.

## Options considered

- The case as a script in the kernel's language under `design/`.
  Refused for the demo, because the script would import the kernel, and
  the same case could then not be built by another modeler without being
  written again. A design too particular for a table is written that
  way, and its script is then both the design and the adapter.
- The design as values inside the package's code. Refused, because a
  designer who changes a capacitor should not be editing a module, and a
  planted break would be a patch to code.
- The design as tables of parameters under `design/`, read by an adapter
  into the domain, with the shape's construction in the modeler's
  adapter. Accepted for the demo.

## Decision

The design is the files under `design/`, in whatever text language its
tools read, each of them tracked. The demo's are three tables, the
filter's parts, the board's outline and holes, and the case's
dimensions. An adapter reads them into the domain, and nothing in the
package holds a second copy of a number in them. A design check is given
the folder to read, which is what lets the same check run on a copy with
a break planted in it.

The design audit decides three things. The folder holds tracked text and
nothing else. Git ignores `build/` and tracks nothing under it. No
tracked file outside the folder of embedded images is anything but text.
The form is a check that gates. A file is judged to be text by its
bytes, UTF-8 with no zero byte, which a derived file saved as text also
is, so whether a tracked text file is a source or an export stays
review's.

## Consequences

A change to the design is a diff a person can read, and a clone holds
nothing that can disagree with the text. The demo's case can be built by
another modeler with no change to its design file. A project whose
design is a script in one tool's language gives that up, knowingly, and
the rules of design say how such a design is brought in.
