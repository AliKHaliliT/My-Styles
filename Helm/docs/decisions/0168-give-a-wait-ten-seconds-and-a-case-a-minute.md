# 0168. Give a wait ten seconds and a case a minute

Status: Accepted
Date: 2026-12-28

## Context

A suite that mounts a page waits while the page loads, fetches and
draws. The testing library gives up on such a wait after one second and
the runner ends a case after five, and this seat left both at those
defaults, which say nothing of the code.
[Record 0155, Let the mock backend wait by its library's own clock](0155-let-the-mock-backend-wait-by-its-library-s-own-clock.md)
measured one case of the demo at 433 milliseconds on an idle desk. In a
project built from this style a case of the router's suite waited its
second for a page's heading and failed, on a machine of four cores with
other work beside it. The page was still fetching, and the same tree had
passed the run before.

## Evidence

Run on 2026-12-28 at 3cd65a1, at a desk of sixteen processors. With
eight of the runner's workers held on one processor, two of six runs of
the suite failed, each on a case of the schedule-arrival form that the
runner ended at five seconds. Held on two processors, three runs passed.
With a wait at ten seconds and a case at thirty or sixty, twelve runs
held on one processor passed, and in six of them a case took longer than
five seconds, 6.3 at the most. The library's one second ran out in none
of these runs, so what is known of that limit is the project's failure
and the 433 milliseconds.

The runner's own `vi.waitFor` keeps a clock of its own. Asked for
something ready after two seconds, with the library's limit at ten, it
gave up after 1,015 milliseconds, and the library's `waitFor` had it
after 2,037. One suite here waited through the runner.

The linter's suite had set itself a limit of thirty seconds, because its
first case loads the whole lint configuration. On an idle machine that
had not read the files for a while, that case took 21.7 seconds, and 1.1
to 1.2 in the three runs after it.

A suite that passes takes as long as before, three runs at 2.75 to 2.79
seconds without the change and three at 2.76 to 2.89 with it.

## Options considered

- Longer limits in the suites that failed and nowhere else. Refused,
  because every suite that mounts a page waits in the same way, and the
  next one written would start from the default again.
- A second try for a case that failed. Refused, because it hides a case
  that fails now and then for a reason in the code.
- Fewer workers. Refused, because what crowds the machine is work the
  runner cannot see.
- A limit of its own for the linter's suite, as before. Refused, because
  thirty seconds was close to what its first case took, and at a minute
  one limit serves every suite.
- A lint rule against the runner's own wait. Left out, because a rule of
  the linter is a change to the gate, and one suite had used that wait.
  It reopens when another does.

## Decision

The setup gives a wait ten seconds and the runner's configuration gives
a case a minute. A wait lies well under the case it stands in, so one
that runs out fails by its own message, which says what never came. The
linter's suite drops the limit it set for itself, and the suite that
waited through the runner waits through the library. The map gives both
limits and says which wait a suite uses.

## Consequences

A sound suite no longer fails because its machine is busy, short of a
wait that outlasts ten seconds. A wait for something that never comes
takes those ten seconds to say so, and a case that hangs takes a minute,
on a run that is red either way. Nothing in the gate reads the two
limits, so keeping them is review's.
