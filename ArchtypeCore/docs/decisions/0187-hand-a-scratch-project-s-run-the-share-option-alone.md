# 0187. Hand a scratch project's run the share option alone

Status: Accepted
Date: 2027-01-01

## Context

The share option's suite asks scratch projects what each share would
collect, and since
[record 0182, Collect a scratch project in the process already running](0182-collect-a-scratch-project-in-the-process-already-running.md)
it makes the runs that only collect in the process the suite runs in.
Such a run was handed the whole test setup as this process had loaded
it, and pytest calls every hook of a setup it is handed. A setup may end
in a hook what it holds for the whole suite, a folder or a database. The
first of these runs then ended it, and every suite that came after went
without. This seat's own setup has no such hook. A project built from
this style had one, and which of its suites failed changed with the
shuffled order.

## Evidence

Run on 2027-01-01 at 21f4087, at the desk, without the shuffle. Four
setups were planted, each holding something for the whole suite, with a
case behind the share option's suite that needs it.

| What the setup held | Where it ended it | As it stood | With the change |
| --- | --- | --- | --- |
| A folder made as it loaded | `pytest_unconfigure` | that case fails, and six of the suite's own | all pass |
| A folder made as it loaded | `pytest_sessionfinish` | that case fails, and six of the suite's own | all pass |
| A folder made in `pytest_configure`, on a list | `pytest_unconfigure` | all pass | all pass |
| State in a helper module under `tests` | `pytest_unconfigure` | that case fails, and two of the suite's own | all pass |

The suite's own six failed because every later run ended the folder
again. The two are the cases that had a process each, where the scratch
project's folder of suites hid the helper the setup imports.

Twelve breaks of the option, each one point, were asked of both forms.
The same ten failed each, and the same two passed both, each dropping
one of the two places where the files are sorted while the other stands
in for it. A fixture that the setup applies to every case reached the
scratch project's cases before the change and does not after it. The
suite takes 0.9 seconds in place of 2.4, since no run starts a process.

## Options considered

- A comment that says a setup ends nothing in a hook of a run, as the
  reporting project proposed. Refused, because ending there is what the
  hooks are for, and the fault was the run's.
- Loading the setup afresh for each run, so that it ends only what it
  made itself. Refused, because a module the setup imports is still one
  module in the process, and what it holds would end all the same.
- A process for every run again. Refused, because a setup that loads a
  heavy library is then paid for at each run.

## Decision

Every run of a scratch project is made in the process already running
and is handed the share option's two hooks, taken from the setup by
name, and nothing else of the setup. The scratch project carries no copy
of the setup. This stands in place of record 0182 and of
[record 0178, Let the share option's suite find the code the setup imports](0178-let-the-share-option-s-suite-find-the-code-the-setup-imports.md).
The path that record put into the scratch project goes, and so does its
case, because the setup now loads where it stands. What it decided of a
refused share stays, that the case reads the refusal's own words.

## Consequences

A project's setup may hold, import and end what it likes, and the share
option's suite touches none of it. A project that moved an ending out of
a hook for this suite's sake may put it back. An option that one day
needs a third hook has it added to the two the suite names, and until
then its cases fail.
