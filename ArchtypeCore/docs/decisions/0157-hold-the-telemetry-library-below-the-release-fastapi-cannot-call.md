# 0157. Hold the telemetry library below the release FastAPI cannot call

Status: Accepted
Date: 2026-12-04

## Context

This seat names its runtime dependencies without versions, so an install
takes the newest release of each and of whatever they bring in. FastAPI
brings in the telemetry library, opentelemetry-api, and its request path
calls that library's logger function by position. The library's 1.46.0,
released on 2026-12-04, takes those arguments by keyword alone and
retires the module FastAPI imports the function from. No line of the
application or its suite had changed when a hosted run went red in this
seat's suite.

## Evidence

Read and run on 2026-12-04. The index showed 1.46.0 uploaded at 17:20
UTC and FastAPI 0.165.1 on the day before. A hosted run that began at
17:52 UTC installed the two together, and the suite stopped at
collection on the deprecation warning the retired module raises, which
this seat's warning gate turns into an error by design. A fresh
environment at the desk stopped the same way. With that one warning let
through, the suite's one request failed on a TypeError inside FastAPI's
telemetry, and outside the suite three requests through the application,
the schema route, a route that does not exist and a malformed login,
each answered 500. With the library at 1.45.3 beside the same FastAPI
the three answered 200, 404 and 422 and the suite passed, 72 of 72.
FastAPI 0.165.0 makes the same call. Neither project's tracker showed a
report of the break, and the release stood on the index.

## Options considered

- Waiting for FastAPI or the library to ship a fix and changing nothing.
  Refused, because until that day a fresh install of this seat answers
  every request with 500 and the seat's hosted job is red on every
  branch, whatever the branch changes, so nothing can land, and nobody
  knows the day.
- Ignoring the deprecation by name in the warning gate, the form the
  gate keeps for a warning that is a library's own to fix. Refused,
  because the warning is the lesser half. Behind it the request path
  fails, so the ignore would trade a collection error for a failed test
  and leave the application answering 500.
- Holding FastAPI at an older release. Refused, because the release
  before it makes the same call, and FastAPI is the dependency this seat
  is built on, the last one to hold back.
- Pinning every dependency to an exact version. Refused here, because
  that changes how the seat declares what it installs, for every project
  built from it, and one upstream defect does not decide that question.

## Decision

The runtime manifest holds opentelemetry-api below 1.46, with the reason
beside the line, so a fresh install and a fresh image take 1.45.3 and
FastAPI's call lands as FastAPI wrote it. The hold is temporary. Lifting
it is work that waits on a release of FastAPI or of the library, so
STATE.md carries it under Blocked with its date and with the test that
decides it, the suite in a fresh environment installed without the line.
The docs audit fails that entry past its horizon, and the worker who
meets it runs the test, then re-dates the entry if the test fails or
lifts the line with it if the test passes, which makes the reminder the
gate's and not a reader's memory. The form is a bound in the manifest,
the strongest one here, since the installer holds it on every install
and nothing in this tree can change what an upstream release accepts. A
fresh environment installed from the manifest as it stood took 1.46.0
and failed at collection as the hosted run did, and one installed from
the manifest with the line took 1.45.3 beside FastAPI 0.165.1, passed
the suite and answered the three requests as designed, at the desk and
on Linux.

## Consequences

A fresh install of this seat serves requests again, and its hosted job
passes. A project built from this seat reads this record when it
re-aligns and takes the line and its comment into its own manifest and
the entry into its own state file, dated the day it checks it, and one
that installs before it re-aligns meets the failed requests and can add
the line on its own. The line, its comment and the entry go in one
change once the suite passes in a fresh environment installed without
the line, which a FastAPI that calls the logger function by keyword
would bring, or a release of the library that accepts the call by
position again. While the line stands the seat takes no fix that only a
later release of the library carries. The dependency audit names an
advisory against the held release when one is published, and whoever
meets it answers it in writing, as the guide asks of every advisory,
with the hold in view.
