# 0012. Demonstrate on a filter and its printed case

Status: Accepted
Date: 2026-12-15

## Context

A template's demo is its exemplar, and every artifact a project needs is
cut from a file the demo already holds. The demo had to exercise all six
rules, run on open programs with no screen, on Windows and Linux alike,
and stay small enough to read in an afternoon. The owner agreed to a
demo of two fields tied by one check, since most of a design's trouble
sits where two disciplines meet.

## Evidence

Measured on 2026-12-14 with version 41 of the circuit simulator, version
0.14.0 of the CAD library and version 8.0.1.1.0 of its kernel, on the
design as drawn.

| Requirement | Measure | Measured | Limits |
| --- | --- | --- | --- |
| R1 | cutoff_hz | 1020.63 Hz | 950 to 1050 |
| R2 | passband_gain_db | -0.0000026 dB | -0.1 to 0.1 |
| R3 | peaking_db | 0.037 dB | at most 0.5 |
| R4 | corner_shift_hz | 64.48 Hz | at most 100 |
| R5 | textbook_gap_pct | 0.014 percent | at most 1 |
| R6 | board_clearance_mm | 1.0 mm | at least 0.5 |
| R7 | thinnest_wall_mm | 2.0 mm | at least 1.2 |
| R8 | overhang_mm2 | 0.0 mm2 | at most 1 |
| R9 | mass_g | 16.94 g | at most 25 |
| R10 | post_offset_mm | 0.0 mm | at most 0.2 |

The filter's drawn circuit and its sixteen tolerance corners are
simulated in one run of the program. Timed five times each on one
machine, a run of one circuit took 0.021 seconds at the median and a run
of all seventeen took 0.054, where seventeen runs of one circuit come to
0.36.

The wall is measured by driving a probe into the solid under every
triangle of its surface. The first build cut each triangle in four until
no edge was longer than 4 mm, which made 73,792 probes and took 31.7
seconds to drive them. Cutting a triangle in two across its longest
edge, and letting a curved face turn 0.3 radians across one triangle,
gave these, each survey reading the same thinnest wall of 2.0 mm.

| Longest edge | Probes | Seconds |
| --- | --- | --- |
| uncut | 1,372 | 0.8 |
| 8 mm | 4,660 | 2.1 |
| 6 mm | 6,816 | 3.0 |
| 4 mm | 14,000 | 6.4 |
| 2 mm | 46,022 | 21.0 |

## Options considered

- One field, the circuit alone. Refused, because a single tool behind a
  single port shows nothing of the seam between two halves of a design,
  and nothing of a check that ties them.
- A board with its layout. Left out, because layout needs a program
  driven through its own project files, and the demo would grow around
  one tool. It waits for a real project.
- A strength analysis of the case. Left out for the same reason, with
  the mesh and the solver it would bring.
- A bought amplifier's own model in the simulation. Refused, because a
  maker's model comes under a license that forbids copying it into a
  public tree. The amplifier is a model of one pole written for the
  demo, and the brief says what a pass on it does not show.
- Random draws for the spread of the parts. Refused, because a draw
  needs a seed and a generator that agree across systems, and every
  corner of four tolerances is sixteen circuits that need neither.
- The wall's thickness taken from the case's own parameter. Refused,
  because a check that reads back what it was given can never disagree
  with the design file.

## Decision

The demo is a second-order low-pass filter at unity gain and the printed
tray that holds its board. The circuit has five requirements, its
cutoff, its passband gain, its peaking, the shift of the cutoff across
the tolerance corners, and its agreement with the textbook formula. The
case has four, the clearance around the board, the thinnest wall, the
area that would need support, and the mass. One requirement ties the
two. Every mounting hole of the board, read from the board's file, sits
over a post axis found on the built solid.

The simulator is ngspice, run in batch mode on a deck the adapter
writes. The modeler is build123d on its kernel. Every number is measured
on what the tool built, the wall by probes spaced 8 mm apart by default,
which the table above prices at about two seconds a survey. The suites
hold the modeler to numbers worked by hand from the dimensions.

Left out, and named in the guide, are the board's layout, a strength
analysis, the case's lid and every bought part's model.

## Consequences

A reader sees every rule at work on ten requirements and two tools, and
a project cuts each of its own artifacts from the demo's. The probe
spacing trades time against what a survey can miss, and the requirement
on the wall says so in its own entry. The demo's numbers show that its
checks run and that its breaks are refused. They are no evidence that a
built filter or a printed case meets anything, and nothing in the tree
says otherwise.
