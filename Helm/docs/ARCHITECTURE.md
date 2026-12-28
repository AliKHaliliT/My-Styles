# Architecture

This project is a client-side single-page application built as one-way sliced layers, with a hexagonal wire boundary and a strict split between the server cache and client state. The layer discipline is derived from [Feature-Sliced Design](https://feature-sliced.design/); the reasoning behind the shape is recorded in [decision 0003, Build the client as one-way sliced layers](decisions/0003-build-the-client-as-one-way-sliced-layers.md).

## The layers and their one rule

Imports point downward, never up or sideways:

```text
app  ->  pages  ->  features  ->  entities  ->  shared
```

- **app** is the composition root: bootstrap, providers, the route table, the chrome, and the design tokens. It is the only layer allowed to know everything, and all cross-layer wiring (the token provider, the 401 sign-out) is tied here.
- **pages** compose a route's content from features, entities, and shared parts. Ephemeral UI state (a filter, a search box) lives here; logic does not.
- **features** are user interactions with logic of their own: auth, the schedule-arrival form, the departure action. A bare mutation button stays in a page; an interaction earns a feature slice when it carries validation, orchestration, or cross-entity effects.
- **entities** are the domain nouns. Each slice owns its model and pure logic, its wire schemas, its translators, and its query hooks. Raw DTOs never leave the slice.
- **shared** is the base: the HTTP client, typed env access, the UI kit, small libraries, and test helpers. It knows nothing about the layers above.

A slice is entered only through its `index.ts` public API; deep imports are reserved for the slice itself and for tests. Same-layer slices do not import each other; a concern spanning two slices moves up a layer, which is why the departure action is a feature. `src/mocks` stands outside the stack the way a real backend would, and only the bootstrap and the tests may import it.

```text
helm/
├── AGENTS.md                   # Agent entry point and the single documentation index
├── README.md                   # Project documentation and setup guide
├── STATE.md                    # Living project state (Now / Next / Deferred / Blocked)
├── index.html                  # The single page; mounts src/app/main.tsx
├── package.json                # Manifest: scripts, dependencies, msw worker directory
├── vite.config.ts              # Build, the @ -> src alias, and Vitest configuration
├── eslint.config.js            # Flat ESLint configuration
├── tsconfig.json               # Solution file referencing the app and node configs
├── tsconfig.app.json           # Compiler options for the browser bundle under src/
├── tsconfig.node.json          # Compiler options for the build tooling (vite.config.ts)
│
├── docs/                       # Technical documentation (indexed in AGENTS.md)
│   ├── ARCHITECTURE.md         # This file; the annotated map of the template
│   ├── BASELINE.md             # The repository baseline (always-present files and their rules)
│   ├── CONVENTIONS.md          # The documentation rulebook (frozen; do not edit)
│   ├── LIVING.md               # The rulebook's rules for living documents (frozen; do not edit)
│   ├── RECORDS.md              # The rulebook's rules for records (frozen; do not edit)
│   ├── PROSE.md                # The prose law (frozen; do not edit)
│   ├── INVARIANTS.md           # What must stay true about the product, each claim with its holder and rung
│   └── decisions/              # Immutable decision records; the project's "why" log
│
├── edition/                    # What the project's editions need of their own (docs/EDITIONS.md)
│   └── overlay/                # Files the public receives in another form, the plain workflow first
│
├── public/                     # Static assets served as-is; holds the untracked msw worker after install
│
├── scripts/                    # Tracked repository tooling
│   ├── audit-docs.mjs          # The docs audit; the gate's Docs command
│   ├── cut-edition.mjs         # The edition tool; cuts the tree a public repository receives
│   └── save-work.mjs           # The save tool; keeps unfinished work where it outlives the machine
│
├── src/
│   ├── app/                    # Composition root (bootstrap, providers, router)
│   │   ├── layout/             # AppLayout, TopBar, and the theme store
│   │   └── styles/             # Tailwind entry and the design tokens
│   ├── pages/                  # One slice per route; pages compose, they do not own logic
│   ├── features/               # Interactions with logic of their own (auth, forms, departure)
│   ├── entities/               # Domain nouns (vessel, berth): model, wire, translators, queries
│   ├── shared/                 # The base: api, config, lib, ui, testing
│   └── mocks/                  # The pretend backend (MSW); outside the layer stack
│
└── tests/                      # Vitest suites mirroring the src structure
    └── src/
```

## The wire boundary

All HTTP goes through `shared/api`'s `request`. A refusal's readable reason is read from `detail`, then `message`, then `title`, so the client understands the family's own server envelope and a plainer backend without a switch. Before anything else sees a response, the request path does four things:

1. It attaches the bearer token.
2. It normalizes failures into `ApiError`.
3. It validates every response body against a zod schema, an answer with no body being checked as nothing.
4. It turns a payload that does not match, or a body that is not JSON, into a `WireContractError`, instead of a mystery crash three components later.

A failed query is asked again only when its failure carried no answer. A refusal under 500 and a broken contract are answers, so `shouldRetry` in `shared/api` never retries them, while a lost connection or the server's own error is asked again three times, the cache's default. The app's query client takes the rule for every query, so a refusal reaches its page and a 401 its sign-out on the first reply, and the test client turns retries off so a suite meets every failure at once.

Each entity keeps the boundary in three segments, and outbound requests run the same path in reverse through the translators.

| Segment | Holds |
| --- | --- |
| `dto.ts` | What the backend actually sends, snake_case and ISO strings |
| `translate.ts` | The reshaping into the domain model, camelCase and real `Date` objects |
| `api.ts` | The composition of the two, so callers only ever meet domain types |

## Server cache versus client state

Server data lives in the TanStack Query cache and nowhere else; each entity defines its keys and hooks in `queries.ts`, and invalidation happens through those keys. Client state is only what the client owns (the session, the theme, form drafts, filters) and lives in small Zustand stores or component state. Copying query data into a store is against the rules; the reasoning is recorded in [decision 0004, Segregate the server cache from client state](decisions/0004-segregate-the-server-cache-from-client-state.md). Every consumer renders the cache's lifecycle through `QueryState`, so pending, error, empty, and success are handled once, not per page.

## The demo backend

In mock mode (the default) an MSW service worker answers the same HTTP the client would send anywhere else, with realistic latency, auth checks, and refusals in the family's server envelope; the handlers speak wire shapes only and share nothing with the client's domain types. Tests run the identical handlers through MSW's node server, where the library's own wait is five milliseconds, so no suite waits on the demo's latency. Setting `VITE_API_MODE=live` skips the worker entirely and points the client at `VITE_API_BASE_URL`. The trade-offs are recorded in [decision 0005, Run the demo against an in-browser mock backend](decisions/0005-run-the-demo-against-an-in-browser-mock-backend.md).

## Theming

`src/app/styles/tokens.css` owns every color as a CSS variable, keyed on the root `data-theme` attribute and mapped into Tailwind utilities through the `@theme` block. The theme store applies the attribute, and `initTheme` runs at bootstrap so the first paint is already correct. Components use only the token utilities, and raw palette classes are off limits. The utilities are:

- `bg-surface`
- `text-ink`
- `border-line`
- `border-edge`, the border of a control
- `text-signal` and the status tones

## Testing

Six rules hold however broad the suite is. Suites live in `tests/`, mirroring the source tree, one suite named after the unit it covers. A collaborator is replaced only at an architectural seam, by the MSW handlers answering at the wire boundary or a hand-written fake satisfying the contract it stands in for, never by mocking a module's internals, since a test bound to an implementation voids the substitutability the layering exists to provide. And no coverage threshold is imposed, because a percentage gate buys assertions that assert nothing, so breadth stays a judgment call while placement and substitution do not. And where an optional dependency sits behind a port with a fallback implementation, the suite executes both paths and holds them to a tolerance a decision record states with the measurement that set it, over a fixture on which the two can disagree, because a fallback that only the machines without the dependency ever run is dead code that reviews well. And a test is proved by the failure it catches, named before it is written, watched failing against a mutation after, and watched failing again when the fix it guards is reverted, because a test that has never failed has proved only that it runs. And no request leaves the loopback, through fetch or through the Node HTTP module's functions imported by name, the setup refusing one and a test that must reach a host naming it in the open, because an adapter that resolves its credentials from the environment is a working adapter on a machine that has them.

The suites are characterization tests pinning the seams: the translators (pure), the query hooks (against the mock backend), the HTTP client's failure modes (a refusal in each envelope it reads, a broken wire contract, a body that is not JSON), the auth store, the schedule-arrival form end to end and once in flight (its answer held on a promise the case resolves, never on a clock), and the vessel detail page mounted at an address, so it reads its id the way the app's router hands it over. `tests/setup.ts` starts the node mock server, resets the pretend database between cases, and clears the token provider and storage so no test inherits another's session. It gives a wait ten seconds and `vite.config.ts` gives a case a minute, because a wait ends as soon as what it waits for holds, so a long limit costs a passing suite nothing and a short one fails a sound suite on a busy machine. A suite waits through the testing library, by `waitFor` or a `findBy` query, because the runner's own `vi.waitFor` gives up after one second whatever the setup says.

The workflow runs the suite as one job a share, beside the check job, through the test runner's own `--shard`, and its list holds one share here. A project adds a share while its slowest test job still outlasts its check job, and no further, because past that point the check job sets the run's length and another share buys only its own setup; the times are read from the project's own runs, and the record of the change states them.

## Exemplars

The map says where things live; these files say how they read. An artifact of a kind listed here is cut from its exemplar and rewritten, never written fresh from the rule, because the rule names what must exist and only these bytes carry the dialect. The demo's named incompleteness bounds what the exemplars cover, not how closely they are followed.

- An entity slice, model, wire schema, translators, api, and queries: `src/entities/vessel/`.
- A feature slice with a store and a guarded route: `src/features/auth/`.
- The wire boundary: `src/shared/api/client.ts`.
- A translator suite: `tests/src/entities/vessel/translate.test.ts`, and a boundary suite: `tests/src/shared/api/client.test.ts`.
- A page suite mounted at an address: `tests/src/pages/vessel-detail/VesselDetailPage.test.tsx`.
- A case that reads a state in flight, its answer held on a promise the case resolves: `tests/src/features/schedule-arrival/ScheduleArrivalForm.test.tsx`.
- A decision record: `docs/decisions/0008-check-the-layer-rule-instead-of-reviewing-it.md`.
