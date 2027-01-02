# 0182. Collect a scratch project in the process already running

Status: Superseded by [0187](0187-hand-a-scratch-project-s-run-the-share-option-alone.md)
Date: 2027-01-01

## Context

The share option's suite asks scratch projects what each share would
collect, as
[record 0170, Run a long suite as shares side by side](0170-run-a-long-suite-as-shares-side-by-side.md)
gave it, and every one of its fifteen runs started a process of its own.
A process loads the test setup anew. In a project built from this style
whose setup imports a heavy library that takes about five seconds, so
the share option's suite had come to take longer than all the others
together.

## Evidence

Run on 2027-01-01 at e7199c1, at the desk, one suite after the other.
The suite's eleven cases took 9.1 and 9.2 seconds as they stood, and 2.8
and 2.7 with the thirteen runs that only collect made in the process the
suite already runs in. The seat's whole suite went from 10.6 seconds to
4.3, and passed under six shuffled orders.

Twelve breaks of the option, each one point, were asked of both forms.
Ten failed each form, with the same number of cases, and two passed
both. Each of those two drops one of the two places where the files are
sorted, and the other place then stands in for it. With an import of the
project's code at the top of this seat's setup the cases pass, and with
the path to that code taken away two of them fail.

## Options considered

- Every run in the process already running. Refused, because a run there
  is handed the setup this process has loaded. The case that changes the
  scratch project's setup would read the unchanged one, and the one that
  runs the suites would run cases inside a case.
- A setup of its own for the option, without the project's imports.
  Refused, because the option would then be proved in a file no run
  uses.

## Decision

A run that only collects is made in the process already running, and the
setup it is handed is the very file the option lives in. The case that
changes the setup and the one that runs the scratch project's suites
keep a process each.

## Consequences

A project with a heavy setup pays for it twice in this suite and no
longer fifteen times. A case added here that changes the scratch
project's setup needs a process of its own, which the comment at the
head of the suite says.
