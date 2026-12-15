# 0009. Write tools down and report a missing one as not run

Status: Accepted
Date: 2026-12-15

## Context

The fifth rule says tools are written down with their versions, and a
check whose tool is missing reports not run, never a pass. A design's
numbers come out of programs the project did not write. A worker without
the simulator must still be able to run what the machine can run, and
must never be shown a green that the simulator did not earn. And a
number accepted with one version of a tool is no evidence about another.

## Evidence

Read on 2026-12-14. The conda-forge channel serves version 41 of the
circuit simulator as its newest build for both 64-bit Linux and 64-bit
Windows. On Windows that build ships two programs. `ngspice.exe` opens a
window and does not return when it is run in batch mode, and
`ngspice_con.exe` is the console build that does. The CAD library
installs from the package index with wheels for Python 3.14 on both
systems, with its kernel as a separate distribution.

Read on 2026-12-15. The hosted runner the workflow names as the latest
Linux is image 20261129.15.1 of Ubuntu 26.04, and its software list
names no conda and leaves `CONDA` empty, while image 20261129.29.1 of
Ubuntu 24.04 still ships Miniconda 26.9.4. The first branch run of this
seat called the runner's conda, installed the CAD library and its kernel
at the ledger's versions, and failed at `/bin/conda`, since the variable
was empty. Miniforge's release 26.9.4-2 publishes its Linux installer,
128,272,241 bytes, with the SHA-256 digest
`bbaf16b3897da24c4be50315934ba74848f617b4495982841d6a0a60e0edbbdf`, and
GitHub's own record of the asset gives the same digest.

## Options considered

- A version floor for each tool, as a package manifest gives. Refused,
  because the question is which version produced the accepted measures,
  and a floor answers a different one.
- Run a check with whatever version is installed and warn. Refused,
  because the warning is read once and the green is read every day.
- Skip a check whose tool is missing and say nothing more. Refused,
  because a suite that skips its way to green on a machine with no tools
  is the failure the rule exists for. The gate needs a way to demand
  every tool.
- Let each adapter search for its program. Refused, because the choice
  of a tool would then stand in the adapter and in the ledger, two
  copies of one fact.
- The conda a runner image ships. Refused, because the image the
  workflow names moved to one that ships none, and the first branch run
  failed on it.
- A setup action from another repository that installs a conda.
  Refused on the owner's choice of Miniforge, conda-forge's own
  installer, which adds no action to the workflow.

## Decision

`tools.toml` names every program and library a design check runs, each
with what it does, its version, and how this machine is asked for that
version. For a program that is the commands to look for in order, the
arguments that make it state its version and the pattern that reads it.
For a library it is the distribution whose installed version is read. A
requirement lists the tools its test runs.

Before a design check runs, the harness finds its tools. A tool that is
not installed, that is another version than the one written, or that the
ledger does not name leaves the check not run, reported by name and
never as a pass. With `--every-tool`, which is how the guide's test
command and the workflow run, a check that was not run fails. The
default adapter is handed its program by the builder, which reads the
same ledger, so the choice of a tool stands in one file.

The workflow installs each tool at the version the ledger writes, the
libraries through a constraint it reads from the ledger and the
simulator from the channel that serves one build to every system. It
takes the simulator through Miniforge, which it downloads at one release
and installs only once the download matches the digest that release
publishes. The form is a check that gates.

## Consequences

A machine with no tools runs the bench's own suites and says plainly
which design checks it could not run. A tool changes version by a change
to its line, and each measure the new version moved is accepted again
with that reason, so an upgrade is a reviewed change and never an
accident of an install. The price is exactness. A new release of a tool
turns every check that uses it to not run until the ledger is moved.
Miniforge moves the same way, by a change to the release and the digest
the workflow names, and the workflow no longer depends on what a runner
image carries. Whether a tool is fit for the question put to it stays
review's.
