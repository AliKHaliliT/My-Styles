# 0155. Let the mock backend wait by its library's own clock

Status: Accepted
Date: 2026-12-23

## Context

The mock backend's handlers each waited 300 milliseconds before they
answered, a number written beside them when
[record 0005, Run the demo against an in-browser mock backend](0005-run-the-demo-against-an-in-browser-mock-backend.md)
had them inject latency so the demo shows its pending states. The suites
run the same handlers through the node server, so every case that asks
the backend anything waited that long for each answer. Here that is six
cases. A project built from this style runs thousands on a metered
runner, and its owner asked where the minutes of a run went.

## Evidence

Read on 2026-12-23 from the log of one hosted run of that project, by
its line timestamps. The suite ran 318 files and 4,225 cases in 1,416
seconds. The cases themselves took 1,041 of them, and 1,331 cases held
1,022, their times stacked just above 300, 600 and 900 milliseconds.
The parts the runner reports summed to its wall clock, so one file ran
at a time, the test runner's default on a machine of two processors.

Run on 2026-12-23 at e7be5d1, the suite five times each way at the
desk. The six cases that ask the backend took 316, 338, 407, 425, 523
and 805 milliseconds at the median with the number, and 20, 97, 99,
114, 168 and 433 with the library's wait, and all 53 cases, the new one
among them, passed in every run. The mock library's `delay` with no
argument waits between 100 and 400 milliseconds in a browser and 5
under Node, read in the source of the version the lock holds, 2.15.0.

## Options considered

- Keeping the number and setting it to nothing where the build is a
  test. Refused, because the library already tells a browser from Node,
  and a switch of the template's own would be a second answer to the
  same question.
- Keeping the number and running more files at once than the runner has
  processors, since a wait takes none. Refused, because every case
  still waits, and workers that share a processor slow each other
  toward the time limits the cases run under.
- Advancing a fake clock in the suites. Refused, because the wait
  crosses the mock library and the query cache, and a suite that drives
  both by hand is bound to how each schedules its work.
- Refusing a number in a handler through the linter, in this change.
  Left out, because it changes the gate, and a change to the gate
  travels alone.

## Decision

Each handler waits by `delay()` with no argument, and the number leaves
the file. A browser gets the library's realistic wait, which varies
from answer to answer, and Node gets five milliseconds, so the demo
keeps its pending states and no suite waits on them. A case that reads
a state in flight holds the answer itself, on a promise it resolves and
never on a clock, through a handler placed ahead of the backend's own
that answers nothing and so hands the request on. The schedule-arrival
suite gains such a case, that the form takes no second submission while
the first is on its way. Six breaks, four of the form and two of the
case's own hold, each one point, each failed it. The map names the case
among the exemplars and the ledger holds its claim.

## Consequences

A project built from this style that makes the same change in its own
handlers stops paying for the wait, and a case there that leaned on it
shows itself by failing and is cut again from the new exemplar. The
demo's wait is no longer one number, so two recordings of it differ. A
number written back into a handler passes every check, since nothing in
the gate reads a handler's wait.
