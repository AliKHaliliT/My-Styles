# Repository Baseline

This file is the living rulebook for the repository's always-present files: which files must exist, which must never be tracked, and how each may be modified. Unlike [CONVENTIONS.md](CONVENTIONS.md), this document is not frozen. The baseline evolves with tooling, and changes that reshape it are recorded as decision records (its adoption is the style's record 0002).

## Always present

| File | Role | Modification rule |
| --- | --- | --- |
| `README.md` | Human-facing overview. | Living document; its structure and inheritance rules are fixed by the README schema below. |
| `.gitignore` | What git must never track. | Every rule must correspond to the actual stack: add into the matching labeled section (project rules under `Project specific`), and remove a rule when the tool or framework it serves leaves the project, including when instantiating this template for a different stack. Never remove a rule that still matches something real without an owner decision. The same stack-matching curation applies to `.dockerignore`. |
| `.gitattributes` | Line-ending and binary policy, so repository bytes never depend on a contributor's local git configuration. | Near-frozen; changes are owner decisions, because they silently rewrite every contributor's checkout. |
| `.editorconfig` | Vendor-neutral editor baseline (charset, indentation, final newline). | Near-frozen; same reasoning as `.gitattributes`. |
| `brief.toml` | The design's requirements, each with its numbers, its test, its tools, its planted break and what a pass does not show. | Living, in the form [DESIGN.md](DESIGN.md) fixes; a limit changes by a decision record, never to make a failing design pass. |
| `measures.toml` | The ledger of accepted measures, the value every measured number is held to and the reason it was accepted. | Grows only by appending, through a run that accepts with a reason; no entry is edited and none is removed. |
| `tools.toml` | The ledger of tools, each program and library a design check runs with its version, and the commands the release tool runs. | Living; a tool changes version by a change to its line, and the measures the new version moved are accepted again. |
| `design/` | The design itself, every file of it tracked text in the language its tools read. | Living; text alone, and nothing a tool derives from it. |

The documentation spine (`AGENTS.md`, `STATE.md`, `docs/`) is also always present; it is governed by [CONVENTIONS.md](CONVENTIONS.md), not by this file.

## The README schema

The README's sections appear in this order, each with a content contract. Heading stems are fixed; the prose voice inside a section is the project's own.

1. **Title and badges.** Badges are required in public repositories and optional in private ones. Their content is the project's choice, but every badge must state something true about this repository; the template's own badges are never inherited, since they point at the template's repository. Badges are written in plain Markdown image syntax on a single line. When a showcase image follows the badges (a logo or a screenshot, either is fine, stored under `util_resources/readme/<image>` and sitting between the badges and the pitch), the badges and the image are wrapped together in a `<div align="center">` block with blank lines around the Markdown inside it; Markdown alone cannot center, `align` is the one attribute GitHub's sanitizer honors, and inline `style` is stripped. Without such an image, the badges stay as left-aligned plain Markdown with no HTML.
2. **One-line pitch**, then a short expansion. In a project instantiated from this template, the expansion carries the attribution, one sentence linking the template by name, `Built from [<Template>](<url>), the <kind> template of the My-Styles family`, extended only where the project's provenance needs more, as an arrow's does. It is required because the inherited conventions and decision records are unintelligible without their provenance. The commit the project is aligned to is not written here; it stands on the first line of `UPSTREAM.md`, where a re-alignment starts from it and moves it. The template itself has no upstream, so this applies to derived projects.
3. **The Philosophy: Why Does This Exist?** The problem the project exists to solve. In the template that problem is the drift its architecture defends against, because the architecture is the template's product; in a project built from it, the problem is the one its users have, for whom, and the stance the project takes against the alternatives, while the architecture's own why stays in the map and the records.
4. **The Domain.** What about this domain is harder than it looks, the requirements that live in the corners. The template heads it `The Domain Example: Why ...?` because its domain is a demo chosen to exercise the architecture; a derived project heads it `The Domain: ...` because its domain is real, and it justifies no architecture there.
5. **Core Architectural Pillars.** Numbered, bold-named, and the project's own: adapted to the system, never copied from the template when untrue of it. In a project built from this template the section is short, a few load-bearing decisions each in a sentence with a link into the map, because contributors read the map and users do not.
6. **Project Structure.** A condensed annotated tree; the full map stays in `docs/ARCHITECTURE.md`.
7. **Key Features.** Bulleted, each led by a bold name. A feature states what is, never what changed since a release; a figure may stand once, with the record that measured it, and the comparison belongs in the changelog.
8. **Getting Started.** Copy-paste commands grouped by scenario.
9. **Conventions.** Two canonical paragraphs inherited verbatim from the template: one pointing at the rulebook, where the documentation system, the code-level convention, and the prose law live, and one on style-level ownership and the upstream file. The README carries no law of its own; project-specific conventions may be appended as new sentences, and the canonical text is never rewritten, since paraphrase is drift.
10. **License.** Present in public repositories only, accompanying the `LICENSE` file. Its body is always exactly one line: `This work is under an [someLicense](url) License.`, with the license name and its URL filled in (for example `[MIT](https://choosealicense.com/licenses/mit/)`).

Link and image referencing follows the repository boundary. Internal document links are always relative, because they never leave the repository that resolves them, and relative paths survive forks and renames. Images are referenced relatively too, until the README itself leaves the repository. When the project is published to a package index, every image switches to the absolute raw form, `https://github.com/<owner>/<repo>/blob/<branch>/util_resources/readme/<file>?raw=true`, since the index page has no repository to resolve a relative path against. Pin the branch to `main` by default; pin to the release tag instead when a version's index page must stay historically accurate, at the cost of updating the URL when tagging.

## Present when the trigger exists

Triggers are bidirectional. The file appears when its trigger appears and is removed when its trigger disappears. A conditional file whose trigger is gone is clutter, not caution.

| File | Trigger |
| --- | --- |
| `LICENSE` | The repository is public. The license text (American spelling: LICENSE), owner-only and effectively immutable; agents never touch it. A private repository or codebase omits it, and should, because with no license granted, default all-rights-reserved copyright applies, which is exactly the posture private code wants. |
| `.env.example` | Anything reads a `.env`. Tracked and secret-free, it mirrors every variable the project consumes; the real `.env` stays ignored. |
| `.codespellignore` | The spelling advisory names a real term of this project's domain. One word per line, the project's own list from adoption on and never recopied at re-alignment; the docs audit passes it to codespell when it exists. |
| `.dockerignore` | A `Dockerfile` exists. |
| `requirements.txt` / `pyproject.toml` | The project's dependency manifest, per project type. A deployed application declares its runtime dependencies in `requirements.txt`; an installable package declares everything in `pyproject.toml`, including its development dependency group. A project that runs tooling also needs a `pyproject.toml` to configure it, since ruff and mypy read their settings from nowhere else, and that file carries `[tool.*]` sections with no `[project]` table when the project is not a package. |
| `CHANGELOG.md` | The project is a versioned package that consumers upgrade through (see CONVENTIONS.md). |
| `.github/workflows/` | The project runs its checks on a hosted runner. `ci.yml` runs the commands AGENTS.md documents, on push and on pull request and never for a branch under `save/`. GitHub reads workflows only from a repository root, so a copy of this project nested inside another repository carries the file inertly until it becomes a root of its own. |
| `util_resources/` | The repository carries tracked assets. `readme/` holds every image the repository embeds (a logo, screenshots, README figures), and nothing references an image from anywhere else. Further purpose-named subfolders may be added as new asset kinds arise, each under the same trigger logic: it exists only while something uses it. |
| `edition/` | The project publishes editions and has something of its own for them, a path to withhold listed in `withheld.txt` or a file the public receives in another form under `overlay/`. The editions document governs both. |

## Never tracked

- Editor and IDE directories (`.vscode/`, `.idea/`). A setting that matters to everyone is expressed vendor-neutrally in `.editorconfig` or in tool configuration (`pyproject.toml`); a setting that does not is personal and stays on the machine that likes it. This is the assistant-shim doctrine from CONVENTIONS.md applied to editors.
- Secrets and local environments: `.env`, virtualenvs.
- `LOCAL.md`, the private local ledger, created at the repository root the first time something sensitive needs recording. Every tracked byte and every commit message is written for a public audience, even while the repository is private, because visibility can flip with one settings change and git history keeps every byte ever tracked. So confidential facts, private repository names, deployment details, and the description of what was withheld and why go here instead of into STATE.md, a decision record, or a commit body; the tracked entry carries only the public-safe version, with at most a neutral pointer such as "details local". Screenshots get the same review before being embedded, since a tracked image is as permanent as tracked text. When it is unclear whether a fact is sensitive, surface it to the owner rather than recording it (adopted in the style's decision 0002). A worker whose working tree does not outlive its session, as in a hosted sandbox rebuilt from the repository, keeps no such file, since nothing untracked survives there. It puts the fact to the owner, who keeps it outside the repository, and the tracked entry's pointer says the owner holds it.
- Anything regenerable: caches (`__pycache__/`, `.mypy_cache/`, `.ruff_cache/`, `.pytest_cache/`), build artifacts (`build/`, `dist/`, `*.egg-info/`), coverage output.
- Anything built from the design. A solid, a mesh, a simulation's output or a drawing is written under `build/` where it is kept at all, and the maker's package is cut into a folder outside the repository, so that the design's text stays the one source and a stale export can never be mistaken for it. The design audit holds the tree to this.
- The directory a second working tree occupies, `.worktrees/` by the family's convention and `.claude/worktrees/` where that harness creates one. The branch protocol gives every session its own working tree, and one created inside the repository is a nested checkout that a careless `git add` records as an embedded repository, so the directory is ignored before the tree is created and the docs audit holds `.gitignore` to the entry.
- Operating system junk: `.DS_Store`, `Thumbs.db`, `Desktop.ini`.

## Temporary development files

Files created only to support a task in progress (scratch scripts, debug outputs, one-off harnesses, refactoring aids) are not repository content. Prefer creating them outside the repository tree in the first place. When one does live inside the tree, it is purged in the same change that ends its usefulness; it is safe to purge once its task is complete and nothing tracked references it. A development utility worth keeping across tasks belongs in `local_util_resources/`, which is already untracked. If it is unclear whether a file is still needed, surface it to the owner rather than deleting it or silently leaving it behind.

## Line endings

`.gitattributes` is the single authority: text files are stored normalized (`* text=auto`), shell scripts always check out LF (they run inside Linux containers, where a CRLF shebang breaks them), and Windows script formats (`.bat`, `.cmd`, `.ps1`) always check out CRLF. Local `core.autocrlf` settings must never be load-bearing.
