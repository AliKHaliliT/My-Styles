# Invariants

What must stay true about this product, one row per claim, each bound to the holder that refuses a violation and graded by what its green is worth. The rulebook's section on the invariants ledger defines the columns and the five rungs; the docs audit holds that every holder is in the tree and prints every claim held by review alone on every run, and whether a claim is true stays with review.

| Claim | Held by | Rung |
| --- | --- | --- |
| A word spelled in the other variety in living prose is named on every run where codespell is installed. | `scripts/audit-docs.mjs` "en-GB_to_en-US" | advised |
| No tracked text file carries an invisible character, a generated file apart. | `scripts/audit-docs.mjs` "checkInvisible" | impossible |
| No tracked text file holds a byte outside UTF-8, a generated file apart. | `scripts/audit-docs.mjs` "checkEncoding" | impossible |
| No two tracked names differ in capitals alone, and no two modules of a folder do once their endings are put aside, so the tree is the same on every system. | `scripts/audit-docs.mjs` "checkCapitals" | impossible |
| No comment in the tree defers work with a marker. | `eslint.config.js` "no-warning-comments" | impossible |
| Imports point downward only, from app through pages, features, and entities to shared, never back up. | `eslint.config.js` "Imports point downward only" | impossible |
| Slices of one layer never import each other through the alias. | `tests/eslint.config.test.ts` "another slice of its own layer" | listed cases |
| A payload that breaks the wire contract is refused before it reaches a component. | `tests/src/shared/api/client.test.ts` "refuses a payload that breaks the wire contract" | listed cases |
| A moment crosses the wire with its offset, or the payload is refused at the boundary. | `tests/src/entities/vessel/dto.test.ts` "refuses at the boundary a vessel whose arrival time carries no offset" | listed cases |
| A 401 on any query or mutation signs the session out. | `tests/src/app/providers.test.ts` "signs out when a query errors with 401" | listed cases |
| A query the backend refused is asked once, so its reason reaches the page on the first reply. | `tests/src/app/providers.test.ts` "asks a refused query once" | listed cases |
| A request goes through the door by any of GET, POST, PUT, PATCH and DELETE, so no caller needs fetch outside it. | `tests/src/shared/api/client.test.ts` "sends a PUT" | listed cases |
| An answer with no body is checked against the caller's schema as nothing, and a success whose body is not JSON is refused as a broken contract. | `tests/src/shared/api/client.test.ts` "reads an answer with no body as nothing" | listed cases |
| A request its caller aborts ends at the server and rejects with the AbortError. | `tests/src/shared/api/client.test.ts` "ends a request its caller aborts" | listed cases |
| The schedule-arrival form takes no second submission while the first is on its way, so the backend is asked once. | `tests/src/features/schedule-arrival/ScheduleArrivalForm.test.tsx` "takes no second submission while the first is on its way" | listed cases |
| A field showing its error keeps its label as its accessible name and carries the message as its description. | `tests/src/shared/ui/TextField.test.tsx` "keeps its label as the input's accessible name while a message shows" | listed cases |
| The mock backend is wired only when the build is not for production. | review | review |
| No handler of the mock backend waits by a number, a name or a mode written out, so no suite waits on the demo's latency. | `eslint.config.js` "A handler waits by delay() with no argument" | impossible |
| No request from a suite leaves the loopback, through fetch or through a Node HTTP function imported by name. | `tests/src/mocks/node.test.ts` "imported by name" | listed cases |
| No suite replaces a collaborator by patching a module's internals. | `scripts/audit-docs.mjs` "module mocking is banned" | impossible |
| An upstream entry carries no address, URL, email or absolute path, and no paragraph of one opens by saying what wrote it. | `scripts/audit-docs.mjs` "checkUpstream" | impossible |
| An aligned project keeps a record that names its commit, the files its style carries verbatim as the alignment left them, and its alignment within the horizon or postponed in writing by an entry that names the aligned commit. | `scripts/audit-docs.mjs` "checkAlignment" | impossible |
| A project whose last commit carries its style's records carries its upstream file. | `scripts/audit-docs.mjs` "checkUpstreamKept" | impossible |
| Every install script the manifest approves belongs to a package the lock installs, at the version the lock installs. | `scripts/audit-docs.mjs` "checkApprovedScripts" | impossible |
| Every theme's tokens clear the contrast floors, text at 4.5:1 and a control's edge at 3:1, against the surface and the card. | `tests/src/app/styles/tokens.test.ts` "clears the contrast floors" | listed cases |
| An edition below the snapshot holds no path the workshop withholds, and its silent version names nothing of the style. | `scripts/cut-edition.mjs` "proveSilent" | listed cases |
| A file stripped for an edition differs from its source in comments and docstrings alone. | `scripts/cut-edition.mjs` "proveStrips" | listed cases |
| A file that may be run and a symbolic link are still that in an edition committed as its cut says. | `scripts/cut-edition.mjs` "proveKinds" | listed cases |
| A save moves no branch and changes neither the index nor a file of the tree it saves. | `scripts/save-work.mjs` "proveUntouched" | listed cases |
| A save's branch that another hand has moved is never moved again by the session that made it. | `scripts/save-work.mjs` "proveOtherHands" | listed cases |
| Work brought back on another machine is the work that was saved. | `scripts/save-work.mjs` "proveBroughtBack" | listed cases |
