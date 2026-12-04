# Project State

## Now

- Nothing in flight.

## Next

- Nothing queued.

## Deferred

- Nothing deferred.

## Blocked

- Lifting the hold on `opentelemetry-api` in `requirements.txt` waits on a release of FastAPI or of that library under which `pytest` passes in a fresh environment installed without the line. Until then such an environment answers every request with 500. Re-verify by that test, and delete this entry only together with the line and its comment (2026-12-04)
