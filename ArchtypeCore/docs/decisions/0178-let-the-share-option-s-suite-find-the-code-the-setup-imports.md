# 0178. Let the share option's suite find the code the setup imports

Status: Superseded by [0187](0187-hand-a-scratch-project-s-run-the-share-option-alone.md)
Date: 2026-12-28

## Context

The share option lives in the test setup, and
[record 0170, Run a long suite as shares side by side](0170-run-a-long-suite-as-shares-side-by-side.md)
gave it a suite that asks a scratch project what each share would
collect. The scratch project carries a copy of the setup and of the
configuration, and none of the project's code. This seat's own setup
imports none of that code, so nothing showed what happens when one does.
A project built from this style builds a session in its setup, for the
suites that write, and imports the engine's maker at the top. Every run
of its scratch project ended as the setup loaded.

## Evidence

Run on 2026-12-28 at 3cd65a1, at the desk, with this seat's setup
importing `async_session` from `db.session`. Five of the suite's ten
cases failed. The other five expect a share to be refused, and they
passed. They passed as well once the refusal itself was taken out of the
option, because pytest ends a run whose setup cannot load with the
status of a usage error, and the status was all they read.

With the change the suite's eleven cases pass whether or not the setup
carries that import. With the path taken out the new case fails alone,
and all eleven fail where the setup carries the import, the five
refusals among them. With the refusal taken out of the option those five
fail and the other six pass.

## Options considered

- Copying the modules the setup imports into the scratch project, as the
  reporting project did. Refused, because the copies are a second list
  of the setup's imports, kept true by hand, and each module brings the
  ones it imports itself.
- Handing the path to each run through the environment. Refused, because
  the docs audit bans the patching tool that would do it in every suite,
  and a setup of one line does the same.
- Asking the project's own tree in place of a scratch project. Refused,
  because the cases count what a share holds, and a project's own count
  changes with every case it gains.
- A rule that a setup imports nothing of the project's. Refused, because
  a setup is where the fixtures the suites share are built, and they are
  built from the project's code.

## Decision

The scratch project gets a second setup, at its root, that puts this
project's root first on the import path, which is where the
configuration puts it for a run of the suite itself. The copy of this
seat's setup stays as it is. A new case adds an import of the project's
code to the scratch project's setup and requires that the run still
collects every case. A case that expects a share to be refused reads the
refusal's own words beside the status, so a run that ends for another
reason fails it.

## Consequences

A project whose setup imports its own code keeps the suite as the style
gives it, and one that copied modules into the scratch project takes the
copies out at its next re-alignment. A module that does work as it is
imported does that work in the scratch project's runs too, as it does in
the suite's own.
