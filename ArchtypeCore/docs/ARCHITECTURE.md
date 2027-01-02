# Architecture

This project follows a strict Clean Architecture and Domain-Driven Design (DDD) pattern. The core business logic (`domain` and `services`) is completely isolated from the web framework (`api`) and the database (`repositories`). Business logic that is meant to outlive the framework lives in `engines/` as self-contained, framework-free cores that the app depends on and never the reverse, so a change of framework or language replaces `app/` while the engines survive untouched.

```text
my_project/
├── AGENTS.md                   # Agent entry point and the single documentation index
├── alembic.ini                 # Configuration file for Alembic database migrations
├── app/                        # Main application code
│   ├── api/                    # Web presentation layer (FastAPI specific)
│   │   └── v1/                 # Versioned API
│   │       ├── dependencies/   # FastAPI Depends() injections (auth, db, services)
│   │       ├── routers/        # APIRouter definitions tying endpoint routes together
│   │       ├── routes/         # Actual endpoint logic and path operations
│   │       ├── schemas/        # Pydantic models for API request/response validation
│   │       └── translators/    # Adapters bridging API schemas <-> Domain schemas
│   │
│   ├── core/                   # Application-wide infrastructure and configurations
│   │   ├── config/             # Settings (Pydantic BaseSettings) and env var mapping
│   │   ├── exception_handlers/ # Global FastAPI exception interceptors/formatters
│   │   ├── exceptions/         # Custom HTTP exception definitions
│   │   ├── logging/            # Centralized logging, colored formatters, and request contexts
│   │   ├── middlewares/        # ASGI middlewares (CORS, caching, isolation, security)
│   │   └── security/           # Cryptography, JWT generation, and password hashing
│   │
│   ├── docs/                   # OpenAPI / Swagger UI documentation generation logic
│   │   ├── fragments/          # Markdown fragments injected into docs
│   │   ├── logic/              # Example generators and standardized error payloads
│   │   └── v1/                 # Versioned router documentation responses
│   │
│   ├── domain/                 # Absolute source of truth: Core Business Logic (No frameworks allowed)
│   │   ├── exceptions/         # Pure Python domain-level exceptions
│   │   ├── interfaces/         # Protocols defining contracts (IUnitOfWork, IVPNProvider, etc.)
│   │   └── schemas/            # Pydantic domain models (internal state representations)
│   │
│   ├── i18n/                   # Internationalization and localization files (e.g., .po, .mo)
│   │
│   ├── models/                 # Database mapping layer (SQLAlchemy Declarative Base models)
│   │
│   ├── repositories/           # Database access layer (Implements domain/interfaces)
│   │   ├── sqlalchemy/         # Concrete SQLAlchemy CRUD and Unit of Work implementations
│   │   └── translators/        # Adapters bridging Domain schemas <-> Database models
│   │
│   ├── services/               # Business logic orchestration (Coordinates UoW, Repos, external APIs)
│   │   ├── access/             # Auth, User, and Device management workflows
│   │   └── vpn/                # Concrete VPN protocol implementations (e.g., WireGuardProvider)
│   │
│   ├── static/                 # Files the server serves itself; the home of a co-hosted Helm dashboard's build
│   │
│   └── utils/                  # General-purpose utility functions and decorators (e.g., field reordering)
│
├── backup/                     # Database or file backup storage directory
│
├── db/                         # Database setup and connection management
│   ├── migrations/             # Alembic migration scripts and env setup
│   ├── base.py                 # SQLAlchemy DeclarativeBase initialization
│   ├── mixins.py               # Reusable DB model mixins (e.g., TimestampMixin)
│   ├── session.py              # Async engine and session factory setup
│   └── types.py                # Column types the models share (UTCDateTime hands a stamp back in UTC)
│
├── docker-compose.yml          # Docker composition for app and auxiliary services
├── Dockerfile                  # Instructions to build the application container
├── entrypoint.sh               # Startup script for the Docker container (runs migrations, starts uvicorn)
│
├── docs/                       # Technical documentation for maintainers and agents (indexed in AGENTS.md)
│   ├── ARCHITECTURE.md         # This file; the annotated map of the template
│   ├── BASELINE.md             # The repository baseline (always-present files and their rules)
│   ├── CONVENTIONS.md          # The documentation rulebook (frozen; do not edit)
│   ├── LIVING.md               # The rulebook's rules for living documents (frozen; do not edit)
│   ├── RECORDS.md              # The rulebook's rules for records (frozen; do not edit)
│   ├── PROSE.md                # The prose law (frozen; do not edit)
│   ├── INVARIANTS.md           # What must stay true about the product, each claim with its holder and rung
│   └── decisions/              # Immutable decision records; the project's "why" log
│
├── engines/                    # Self-contained, framework-free business engines (portable Clean Architecture cores)
│   └── your_engine/            # One engine per folder; app depends on it only through its facade
│       ├── domain/             # Pure business logic and port definitions (no framework)
│       ├── services/           # Orchestration of the engine's own workflow
│       ├── adapters/           # Concrete implementations of the engine's ports
│       ├── facade/             # The engine's public surface (the only part app imports)
│       └── tests/              # The engine's own tests, so it travels as one unit
│
├── edition/                    # What the project's editions need of their own (docs/EDITIONS.md)
│   └── overlay/                # Files the public receives in another form, the plain workflow first
│
├── local_util_resources/       # Internal development and repository management scripts
│
├── main.py                     # Entrypoint for the FastAPI application (hooks up routers and middlewares)
├── README.md                   # Project documentation and setup guide
├── requirements.txt            # Python package dependencies
│
├── scripts/                    # Background jobs, CLI commands, and operational scripts
│   ├── audit_docs.py           # The docs audit; the gate's Docs command
│   ├── cut_edition.py          # The edition tool; cuts the tree a public repository receives
│   ├── save_work.py            # The save tool; keeps unfinished work where it outlives the machine
│   ├── backup.sh               # Shell script for automated backups
│   ├── create_admin.py         # CLI tool to securely bootstrap an admin user
│   ├── peer_sync.py            # Cron job to sync VPN interface peers with the DB
│   ├── quota_monitor.py        # Cron job to calculate usage and enforce VPN data quotas
│   └── wg_smoke.py             # Drives every WireGuard subprocess path against a live interface
│
├── STATE.md                    # Living project state (Now / Next / Deferred / Blocked)
│
├── tests/                      # Automated test suite (mirrors the source tree)
│   ├── conftest.py             # Supplies the required settings values before any app import
│   ├── test_main.py            # Boots the application and crosses one validation error
│   ├── app/
│   │   ├── api/                # The API's schemas, a stamp held to its offset from the database to the wire
│   │   ├── core/
│   │   │   └── middlewares/    # Each observability middleware driven as a plain ASGI callable
│   │   └── services/           # Business logic, with fakes at the domain interfaces
│   └── db/                     # The models' tables and column types, held to what a migration and a database hand back
│
└── util_resources/             # Tracked repository assets
    └── readme/                 # Every image the repository embeds (logo, screenshots, figures)
```

## Testing

Six rules hold however broad the suite is. Suites live in `tests/`, mirroring the source tree, one suite named after the unit it covers. A collaborator is replaced only at an architectural seam, by a hand-written fake satisfying the interface in `app/domain/interfaces` that it stands in for, never by patching a module's internals, since a test bound to an implementation voids the substitutability the Dependency Rule exists to provide. And no coverage threshold is imposed, because a percentage gate buys assertions that assert nothing, so breadth stays a judgment call while placement and substitution do not. And where an optional dependency sits behind a port with a fallback implementation, the suite executes both paths and holds them to a tolerance a decision record states with the measurement that set it, over a fixture on which the two can disagree, because a fallback that only the machines without the dependency ever run is dead code that reviews well. And a test is proved by the failure it catches, named before it is written, watched failing against a mutation after, and watched failing again when the fix it guards is reverted, because a test that has never failed has proved only that it runs. And no request leaves the loopback, the setup refusing one and a test that must reach a host naming it in the open, because an adapter that resolves its credentials from the environment is a working adapter on a machine that has them.

`tests/app/services/test_user_service.py` is the worked example. It drives `UserService.create_user_with_device` with hand-written fakes for the unit of work, its three repositories, and the VPN provider, so the real orchestration runs while nothing reaches a database or a network interface. The assertions follow the credentials from the provider into both the stored device and the provisioning call, and one case proves the duplicate-username guard runs before any external effect happens. Each fake is declared against the interface it satisfies rather than against its own class, which is what lets the type checker confirm the substitution is legitimate.

`tests/conftest.py` assigns the four settings values that carry no default, because the settings module builds its instance at import time. They are deliberately fake and assigned rather than defaulted, so a real environment on the machine running the suite cannot leak into a run. `tests/test_main.py` boots the whole application through the in-process test client, entered so its lifespan runs, and sends one malformed request, so every module under `app` imports under the warnings gate, startup and shutdown execute, and the validation handler is seen answering in the standard error shape. The suites under `tests/app/core/middlewares/` drive each observability middleware as the plain ASGI callable it is, with an http scope and a websocket scope built by hand, which is how the websocket branch is proven without a socket. Route suites that speak HTTP would sit beside the schemas' suite in an api folder under `tests/app`; the breadth of the suite is deliberately narrow here, since this repository is a blueprint rather than a deployment. `tests/db/test_base.py` reads every table the models declare and refuses a constraint held inside a column, because a migration generated from the models passes over one there and carries one that stands on the table. The WireGuard provider's subprocess paths are proven live by `scripts/wg_smoke.py` inside a NET_ADMIN container; routing under real client traffic is deliberately left to each deployment's own validation, because a template can prove its commands, not a network.

`tests/db/test_types.py` holds the column type that hands a stamp back aware and in UTC, and the renderer that keeps a generated revision free of the application's code. `tests/db/migrations/test_env.py` generates a revision from the models through a copy of the migration environment and applies it, because the renderer holds only where the environment hands it to Alembic. `tests/app/test_schemas.py` reads every schema of the domain and of the API and holds each moment it finds to its offset, so a field added later needs no line there. The suite under `tests/app/api` writes a stamp to SQLite and reads it back to the bytes the API sends, because SQLite keeps no offset and a browser reads a stamp without one as its own local time.

`tests/test_shares.py` holds the share option the setup carries, `pytest --share 2/3`, on a scratch project whose runs are handed the option's two hooks and nothing else of the setup, so what the setup holds for the whole suite outlives them: the shares together hold every test file once and whole, so each case runs in exactly one share, a share holds the same files in whatever order a run shuffles its cases, and a share that is no index within its count is refused. The workflow runs the suite as one job a share, beside the check job, and its list holds one share here. A project adds a share while its slowest test job still outlasts its check job, and no further, because past that point the check job sets the run's length and another share buys only its own setup; the times are read from the project's own runs, and the record of the change states them.

## Exemplars

The map says where things live; these files say how they read. An artifact of a kind listed here is cut from its exemplar and rewritten, never written fresh from the rule, because the rule names what must exist and only these bytes carry the dialect. The demo's named incompleteness bounds what the exemplars cover, not how closely they are followed.

- A service with full docstrings: `app/services/access/user_service.py`.
- An API translator pair: `app/api/v1/translators/users/api_to_domain.py` and `app/api/v1/translators/users/domain_to_api.py`.
- A repository translator pair: `app/repositories/translators/users/db_to_domain.py` and `app/repositories/translators/users/domain_to_db.py`.
- A middleware class carrying a `Notes` section: `app/core/middlewares/security/content_security_policy_middleware.py`.
- A suite with fakes at the domain interfaces: `tests/app/services/test_user_service.py`.
- A suite driving a middleware as an ASGI callable: `tests/app/core/middlewares/observability/test_request_id_middleware.py`.
- A decision record: `docs/decisions/0023-let-a-check-imply-no-more-than-it-decides.md`.
